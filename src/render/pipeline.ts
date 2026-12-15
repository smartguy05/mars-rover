import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { GTAOPass } from 'three/examples/jsm/postprocessing/GTAOPass.js';
import type { Quality } from '../settings';

// The scene is rendered into a linear half-float target (multisampled on
// Medium/High), so lighting and fog stay in HDR; ambient occlusion and bloom
// run there, and a single final pass does the "camera": exposure, filmic tone
// curve, a colour grade toward how Mastcam-Z actually renders Jezero (less
// saturated, ochre rather than orange), vignette and a trace of sensor grain.

const EXPOSURE = 1.0;

/**
 * GLSL: scene-linear HDR -> display-referred linear (before the sRGB curve).
 * Needs three's tonemapping_pars_fragment included first. Shared with the
 * panorama fill baker so baked fills carry exactly the in-game look.
 */
export const MARS_GRADE_GLSL = /* glsl */ `
vec3 marsGrade( vec3 c ) {
  c = ACESFilmicToneMapping( c );
  // pull saturation back and lean the hue from orange toward ochre
  float l = dot( c, vec3( 0.2126, 0.7152, 0.0722 ) );
  c = mix( vec3( l ), c, 0.93 );
  c *= vec3( 0.985, 1.0, 1.035 );
  // gentle contrast around mid-grey
  return clamp( ( c - 0.5 ) * 1.02 + 0.5, 0.0, 1.0 );
}
`;

const FinalShader = {
  name: 'MarsFinalShader',
  uniforms: {
    tDiffuse: { value: null as THREE.Texture | null },
    toneMappingExposure: { value: EXPOSURE },
    time: { value: 0 },
    aspect: { value: 1 },
  },
  vertexShader: /* glsl */ `
    precision highp float;
    uniform mat4 modelViewMatrix;
    uniform mat4 projectionMatrix;
    attribute vec3 position;
    attribute vec2 uv;
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
    }`,
  fragmentShader: /* glsl */ `
    precision highp float;
    uniform sampler2D tDiffuse;
    uniform float time;
    uniform float aspect;
    #include <tonemapping_pars_fragment>
    #include <colorspace_pars_fragment>
    varying vec2 vUv;
    ${MARS_GRADE_GLSL}

    float hash( vec2 p ) {
      p = fract( p * vec2( 123.34, 456.21 ) );
      p += dot( p, p + 45.32 );
      return fract( p.x * p.y );
    }

    void main() {
      vec3 c = texture2D( tDiffuse, vUv ).rgb;

      // lens vignette, applied to scene light before the tone curve
      vec2 q = ( vUv - 0.5 ) * vec2( aspect, 1.0 );
      c *= mix( 1.0, 0.80, smoothstep( 0.40, 1.05, length( q ) ) );

      c = marsGrade( c );

      gl_FragColor = sRGBTransferOETF( vec4( c, 1.0 ) );

      // sensor grain; also dithers the smooth sky gradient against banding
      float n = hash( gl_FragCoord.xy + fract( time ) * 61.7 ) - 0.5;
      gl_FragColor.rgb += n * ( 1.6 / 255.0 );
    }`,
};

/** Objects flagged `userData.noAO` (decals, sprites) stay out of the AO G-buffer. */
class SceneAOPass extends GTAOPass {
  overrideVisibility(): void {
    const cache = (this as unknown as { _visibilityCache: Map<THREE.Object3D, boolean> })._visibilityCache;
    this.scene.traverse((o) => {
      cache.set(o, o.visible);
      const any = o as THREE.Object3D & { isPoints?: boolean; isLine?: boolean; isSprite?: boolean };
      if (any.isPoints || any.isLine || any.isSprite || o.userData.noAO) o.visible = false;
    });
  }
}

export class RenderPipeline {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly composer: EffectComposer;
  private readonly renderPass: RenderPass;
  private readonly ao: SceneAOPass | null = null;
  private readonly final: ShaderPass;

  constructor(renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.PerspectiveCamera, q: Quality) {
    this.renderer = renderer;
    // tone mapping happens in the final pass, never per-material
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.info.autoReset = false; // count draw calls across all passes of a frame

    const size = renderer.getDrawingBufferSize(new THREE.Vector2());
    const target = new THREE.WebGLRenderTarget(size.x, size.y, {
      type: THREE.HalfFloatType,
      samples: q.msaa,
    });
    this.composer = new EffectComposer(renderer, target);

    this.renderPass = new RenderPass(scene, camera);
    this.composer.addPass(this.renderPass);

    if (q.ao) {
      const ao = new SceneAOPass(scene, camera, size.x, size.y);
      ao.updateGtaoMaterial({ radius: 0.7, distanceExponent: 1.5, thickness: 1.2, scale: 1.1, samples: 12, screenSpaceRadius: false });
      ao.updatePdMaterial({ lumaPhi: 10, depthPhi: 2, normalPhi: 3, radius: 6, rings: 2, samples: 12 });
      ao.blendIntensity = 0.9;
      this.composer.addPass(ao);
      this.ao = ao;
    }

    if (q.bloom) {
      // threshold above 1.0: only genuinely over-bright light (the sun's disc,
      // glints off the rover's metal) blooms — never the lit ground
      this.composer.addPass(new UnrealBloomPass(new THREE.Vector2(size.x, size.y), 0.22, 0.55, 1.6));
    }

    this.final = new ShaderPass(
      new THREE.RawShaderMaterial({
        name: FinalShader.name,
        uniforms: THREE.UniformsUtils.clone(FinalShader.uniforms),
        vertexShader: FinalShader.vertexShader,
        fragmentShader: FinalShader.fragmentShader,
      }),
    );
    this.composer.addPass(this.final);
    this.setSize(innerWidth, innerHeight);
  }

  render(camera: THREE.PerspectiveCamera): void {
    this.renderer.info.reset();
    this.renderPass.camera = camera;
    if (this.ao) this.ao.camera = camera;
    this.final.uniforms.time.value = performance.now() / 1000;
    this.composer.render();
  }

  setSize(w: number, h: number): void {
    this.renderer.setSize(w, h);
    this.composer.setPixelRatio(this.renderer.getPixelRatio());
    this.composer.setSize(w, h);
    this.final.uniforms.aspect.value = w / h;
  }
}
