import * as THREE from 'three';

// One analytic Mars sky, shared by the sky dome, the image-based ambient
// light, and the fog. Because distant terrain fogs toward the very colour the
// dome shows at that compass bearing, the horizon is seamless in every
// direction — including the bright dust glow under the sun.
//
// The sun direction is fixed and was fitted to the orbital imagery itself:
// regressing HiRISE brightness against the elevation model's slopes puts the
// light the mosaic was photographed under at compass azimuth ~278° (west,
// mid-afternoon). Lighting the scene from the same bearing means the shadows
// baked into the ground texture and the ones the engine casts agree.

export const SUN_AZIMUTH_DEG = 278;
export const SUN_ELEVATION_DEG = 42;

const az = THREE.MathUtils.degToRad(SUN_AZIMUTH_DEG);
const el = THREE.MathUtils.degToRad(SUN_ELEVATION_DEG);
/** Unit vector from the ground toward the sun (world: +X east, +Y up, +Z south). */
export const SUN_DIR = new THREE.Vector3(
  Math.sin(az) * Math.cos(el),
  Math.sin(el),
  -Math.cos(az) * Math.cos(el),
);

export const FOG_DENSITY = 0.00034; // optical depth per metre at FOG_BASE_Y
const FOG_BASE_Y = 40; // world Y of the crater floor
const FOG_SCALE_HEIGHT = 320; // dust thins with altitude

const f = (n: number) => n.toFixed(6);

/** GLSL: linear-HDR sky radiance for a world-space direction (no sun disc). */
export const MARS_SKY_GLSL = /* glsl */ `
const vec3 MARS_SUN = vec3( ${f(SUN_DIR.x)}, ${f(SUN_DIR.y)}, ${f(SUN_DIR.z)} );
vec3 marsSky( vec3 d ) {
  float y = clamp( d.y, 0.0, 1.0 );
  float mu = max( dot( d, MARS_SUN ), 0.0 );
  // suspended dust: bright butterscotch where the path through it is long
  // (horizon), darker tan overhead
  vec3 horizon = vec3( 0.72, 0.455, 0.265 );
  vec3 zenith = vec3( 0.40, 0.265, 0.175 );
  vec3 c = mix( horizon, zenith, pow( y, 0.55 ) );
  // dust forward-scatters strongly: a broad warm glow around the sun and a
  // tight, faintly blue aureole right at it (red light is scattered wider)
  c += vec3( 0.62, 0.50, 0.40 ) * pow( mu, 7.0 ) * 0.42;
  c += vec3( 0.72, 0.82, 1.00 ) * pow( mu, 120.0 ) * 0.75;
  return c;
}
`;

let patched = false;

/**
 * Replace three's fog chunks (globally, before any material compiles) with
 * height-aware aerial perspective that fades toward marsSky(). Only the
 * FogExp2 path changes; its `density` is read as optical depth per metre.
 * Fog is mixed in linear HDR, so the scene must be rendered to a float target
 * and tone-mapped afterwards (see render/pipeline.ts).
 */
export function installAtmosphere(): void {
  if (patched) return;
  patched = true;

  THREE.ShaderChunk.fog_pars_vertex = /* glsl */ `
#ifdef USE_FOG
  varying float vFogDepth;
  varying vec3 vFogRay;
#endif`;

  THREE.ShaderChunk.fog_vertex = /* glsl */ `
#ifdef USE_FOG
  vFogDepth = - mvPosition.z;
  vFogRay = mvPosition.xyz * mat3( viewMatrix ); // camera -> fragment, world space
#endif`;

  THREE.ShaderChunk.fog_pars_fragment = /* glsl */ `
#ifdef USE_FOG
  uniform vec3 fogColor;
  varying float vFogDepth;
  varying vec3 vFogRay;
  #ifdef FOG_EXP2
    uniform float fogDensity;
    ${MARS_SKY_GLSL}
  #else
    uniform float fogNear;
    uniform float fogFar;
  #endif
#endif`;

  THREE.ShaderChunk.fog_fragment = /* glsl */ `
#ifdef USE_FOG
  #ifdef FOG_EXP2
    float fogLen = length( vFogRay );
    vec3 fogDir = vFogRay / max( fogLen, 1e-4 );
    // exponential dust layer, integrated analytically along the view ray
    float fogDy = vFogRay.y / ${f(FOG_SCALE_HEIGHT)};
    float fogSlab = abs( fogDy ) > 1e-3 ? ( 1.0 - exp( - fogDy ) ) / fogDy : 1.0;
    float fogTau = fogDensity * exp( - ( cameraPosition.y - ${f(FOG_BASE_Y)} ) / ${f(FOG_SCALE_HEIGHT)} ) * fogLen * fogSlab;
    float fogFactor = 1.0 - exp( - fogTau );
    vec3 fogTint = marsSky( normalize( vec3( fogDir.x, 0.035, fogDir.z ) ) );
    gl_FragColor.rgb = mix( gl_FragColor.rgb, fogTint, fogFactor );
  #else
    float fogFactor = smoothstep( fogNear, fogFar, vFogDepth );
    gl_FragColor.rgb = mix( gl_FragColor.rgb, fogColor, fogFactor );
  #endif
#endif`;
}
