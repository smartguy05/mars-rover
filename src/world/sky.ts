import * as THREE from 'three';

// Martian daytime sky: butterscotch horizon fading to a pale grey-blue zenith,
// matching exponential fog (which also hides LOD pops and the region edge),
// one warm sun + soft hemisphere fill.

export const FOG_COLOR = 0xc89878;

export function createSky(scene: THREE.Scene): { sun: THREE.DirectionalLight } {
  scene.fog = new THREE.FogExp2(FOG_COLOR, 0.00045);

  const skyGeo = new THREE.SphereGeometry(9000, 32, 16);
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: {
      horizonColor: { value: new THREE.Color(0xc88a5a) },
      midColor: { value: new THREE.Color(0xc49b8a) },
      zenithColor: { value: new THREE.Color(0x8e8a94) },
    },
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        vec4 pos = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_Position = pos.xyww; // pin to far plane
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 horizonColor;
      uniform vec3 midColor;
      uniform vec3 zenithColor;
      varying vec3 vDir;
      void main() {
        float h = clamp(vDir.y, 0.0, 1.0);
        vec3 col = h < 0.18
          ? mix(horizonColor, midColor, smoothstep(0.0, 0.18, h))
          : mix(midColor, zenithColor, smoothstep(0.18, 0.65, h));
        // below the horizon, hold the horizon color (terrain covers it anyway)
        if (vDir.y < 0.0) col = horizonColor;
        gl_FragColor = vec4(col, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `,
  });
  const sky = new THREE.Mesh(skyGeo, skyMat);
  sky.frustumCulled = false;
  sky.renderOrder = -1;
  scene.add(sky);

  const sun = new THREE.DirectionalLight(0xffe2c4, 2.4);
  sun.position.set(-0.55, 0.75, -0.35).multiplyScalar(1000);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  sun.shadow.camera.near = 100;
  sun.shadow.camera.far = 2500;
  const s = 80; // tight box around the rover; retargeted each frame
  sun.shadow.camera.left = -s;
  sun.shadow.camera.right = s;
  sun.shadow.camera.top = s;
  sun.shadow.camera.bottom = -s;
  sun.shadow.bias = -0.0002;
  sun.shadow.normalBias = 1.0; // heightfield terrain self-shadow acne
  scene.add(sun);
  scene.add(sun.target);

  const hemi = new THREE.HemisphereLight(0xc9a68a, 0x4a2f1e, 0.55);
  scene.add(hemi);

  // small hazy sun disc
  const discTex = makeSunDisc();
  const disc = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: discTex, transparent: true, fog: false, depthWrite: false }),
  );
  disc.scale.setScalar(700);
  disc.position.copy(sun.position).normalize().multiplyScalar(8500);
  scene.add(disc);

  return { sun };
}

function makeSunDisc(): THREE.Texture {
  const size = 128;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, 'rgba(255,250,240,1)');
  grad.addColorStop(0.25, 'rgba(255,240,220,0.85)');
  grad.addColorStop(1, 'rgba(255,230,200,0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
