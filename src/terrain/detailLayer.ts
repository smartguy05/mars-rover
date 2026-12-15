import * as THREE from 'three';

// Close-range surface detail: a single 512x512 tileable value-noise texture,
// generated once and shared by every chunk material, injected into
// MeshStandardMaterial's shader via onBeforeCompile. There is no per-chunk
// UV space we can rely on for detail tiling (each chunk's UVs cover just its
// own 256 m tile, and LOD/skirt geometry changes vertex density under it), so
// the detail coordinate is world-space (vDetailPos.xz) instead: three world-
// space octaves — coarse tiled every 3.1 m, fine tiled every 0.43 m (rotated
// via `dRot` so its repeats don't visibly align with the coarse one), and an
// ultra-fine octave tiled every 0.085 m (rotated again via `dRot2`, a
// different angle from `dRot`) for grazing-angle close-up detail. Three
// smoothstep fades key off view-space distance (`vViewPosition`, already
// provided by three's chunks) — coarse 30→120 m, fine 12→45 m, ultra 5→16 m —
// so each octave ramps in close to the camera and back out to nothing at its
// own range; far chunks keep rendering exactly as before, and the whole thing
// degrades gracefully to a no-op when a chunk's real texture hasn't loaded
// yet (the injection never touches vUv/map state).
//
// On top of the three fBm octaves sits a procedural directional sand-ripple
// term: a ~0.35 m-wavelength sine whose phase runs along a fixed NNE axis,
// warped by the coarse fBm so the crests bend instead of running dead
// straight, masked patchy by the fine roughness fBm so ripples don't blanket
// every surface uniformly, and attenuated by `fwidth` of its own phase so the
// (unmipmapped, analytic) sine fades out before it can alias/moiré at
// distance. It nudges diffuse, roughness, and the normal alongside the fBm
// octaves.
//
// R,G channels hold a world-space normal perturbation (finite-differenced
// from a 4-octave fBm height field, *0.5+0.5 encoded); B is an independent
// fBm used for albedo variation; A is a phase-shifted fBm for roughness
// variation. All four channels come from the same tileable value-noise
// lattice machinery, just seeded/offset differently, and are reused at all
// three sample scales (coarse/fine/ultra) plus by the ripple mask.

const TEX_SIZE = 512;
const BASE_CELLS = 6; // noise cells across the texture at octave 0
const OCTAVES = 4;

/** mulberry32: tiny, fast, deterministic PRNG. Returns a () => [0,1) generator. */
function mulberry32(seed: number): () => number {
  let a = seed | 0;
  return function () {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Deterministic pseudo-random value in [0,1) for an integer lattice cell + seed/layer. */
function latticeHash(ix: number, iy: number, seed: number): number {
  const state = (Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 2147483647)) | 0;
  return mulberry32(state)();
}

const smooth = (t: number): number => t * t * (3 - 2 * t);
const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;

/**
 * Value noise at continuous coords (x,y), periodic with period `latticeSize`
 * in both axes (lattice cells wrap mod latticeSize so tiles seam cleanly).
 */
function valueNoise(x: number, y: number, latticeSize: number, seed: number): number {
  const x0 = Math.floor(x);
  const y0 = Math.floor(y);
  const xf = x - x0;
  const yf = y - y0;
  const wrap = (v: number) => ((v % latticeSize) + latticeSize) % latticeSize;
  const h00 = latticeHash(wrap(x0), wrap(y0), seed);
  const h10 = latticeHash(wrap(x0 + 1), wrap(y0), seed);
  const h01 = latticeHash(wrap(x0), wrap(y0 + 1), seed);
  const h11 = latticeHash(wrap(x0 + 1), wrap(y0 + 1), seed);
  const sx = smooth(xf);
  const sy = smooth(yf);
  return lerp(lerp(h00, h10, sx), lerp(h01, h11, sx), sy);
}

/**
 * `OCTAVES`-octave fBm in [0,1], sampled at (u,v) in units of "base cells"
 * (i.e. u,v each range over [0, BASE_CELLS) across the texture). Each octave
 * doubles the lattice frequency and halves the amplitude; because the
 * texture-to-cell mapping is an exact multiple of the base period at every
 * octave, the sum stays perfectly tileable at the texture's own edges.
 */
function fbm(u: number, v: number, seed: number): number {
  let amp = 0.5;
  let freq = 1;
  let sum = 0;
  let norm = 0;
  for (let o = 0; o < OCTAVES; o++) {
    const latticeSize = BASE_CELLS * freq;
    sum += amp * valueNoise(u * freq, v * freq, latticeSize, seed + o * 101);
    norm += amp;
    amp *= 0.5;
    freq *= 2;
  }
  return sum / norm;
}

function buildDetailTexture(): THREE.DataTexture {
  const data = new Uint8Array(TEX_SIZE * TEX_SIZE * 4);
  const cellsPerPixel = BASE_CELLS / TEX_SIZE;
  const eps = 0.25 * cellsPerPixel; // finite-difference step, in base-cell units

  const HEIGHT_SEED = 1;
  const ALBEDO_SEED = 5000;
  const ROUGH_SEED = 9000;

  for (let py = 0; py < TEX_SIZE; py++) {
    const v = py * cellsPerPixel;
    for (let px = 0; px < TEX_SIZE; px++) {
      const u = px * cellsPerPixel;

      // R,G: normal perturbation from finite-differencing the height fBm.
      const hC = fbm(u, v, HEIGHT_SEED);
      const hX = fbm(u + eps, v, HEIGHT_SEED);
      const hY = fbm(u, v + eps, HEIGHT_SEED);
      const gx = THREE.MathUtils.clamp(((hX - hC) / eps) * 0.15, -1, 1);
      const gy = THREE.MathUtils.clamp(((hY - hC) / eps) * 0.15, -1, 1);

      // B: independent fBm for albedo variation.
      const albedo = fbm(u, v, ALBEDO_SEED);

      // A: phase-shifted fBm for roughness variation.
      const rough = fbm(u + BASE_CELLS * 0.37, v + BASE_CELLS * 0.61, ROUGH_SEED);

      const i = (py * TEX_SIZE + px) * 4;
      data[i] = Math.round((gx * 0.5 + 0.5) * 255);
      data[i + 1] = Math.round((gy * 0.5 + 0.5) * 255);
      data[i + 2] = Math.round(albedo * 255);
      data[i + 3] = Math.round(rough * 255);
    }
  }

  const tex = new THREE.DataTexture(data, TEX_SIZE, TEX_SIZE, THREE.RGBAFormat);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = true;
  tex.anisotropy = 8;
  tex.colorSpace = THREE.NoColorSpace;
  tex.needsUpdate = true;
  return tex;
}

const detailTexture = buildDetailTexture();

// Shared across every chunk material so there's exactly one texture upload
// and one uniform object graph, regardless of how many of the 216 chunks
// wire up the detail layer.
const detailMapUniform = { value: detailTexture };
const detailNormalScaleUniform = { value: 1.0 };

/**
 * Injects the close-range detail layer into a chunk's MeshStandardMaterial
 * via onBeforeCompile. Pure string transform on the shader passed to the
 * hook — the material itself is never touched here. customProgramCacheKey
 * is a constant so all chunks compile at most two programs total (map vs.
 * no-map, three's stock cache param already splits those).
 */
export function applyTerrainDetail(material: THREE.MeshStandardMaterial): void {
  material.customProgramCacheKey = () => 'terrain-detail-v3';
  material.onBeforeCompile = (shader) => {
    shader.uniforms.detailMap = detailMapUniform;
    shader.uniforms.detailNormalScale = detailNormalScaleUniform;

    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        '#include <common>\nvarying vec3 vDetailPos;\nvarying vec3 vDetailNormal;',
      )
      .replace(
        '#include <beginnormal_vertex>',
        '#include <beginnormal_vertex>\nvDetailNormal = normalize( mat3( modelMatrix ) * objectNormal );',
      )
      .replace(
        '#include <begin_vertex>',
        '#include <begin_vertex>\nvDetailPos = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;',
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        '#include <common>\nuniform sampler2D detailMap;\nuniform float detailNormalScale;\nvarying vec3 vDetailPos;\nvarying vec3 vDetailNormal;',
      )
      .replace(
        '#include <map_fragment>',
        `#include <map_fragment>
// the orbital mosaic bakes in its own (hard, near-black) shading; lift it so
// shaded ground still carries colour and the engine's sun does the modelling
diffuseColor.rgb = pow( diffuseColor.rgb, vec3( 0.82 ) );
float dDist = length( vViewPosition );
float dFade = 1.0 - smoothstep( 30.0, 120.0, dDist );
float dFadeFine = 1.0 - smoothstep( 12.0, 45.0, dDist );
float dFadeUltra = 1.0 - smoothstep( 5.0, 16.0, dDist );
const mat2 dRot = mat2( 0.8, -0.6, 0.6, 0.8 );
const mat2 dRot2 = mat2( 0.6, 0.8, -0.8, 0.6 );
vec4 dCoarse = texture2D( detailMap, vDetailPos.xz / 3.1 );
vec4 dFine   = texture2D( detailMap, dRot * vDetailPos.xz / 0.43 );
vec4 dUltra  = texture2D( detailMap, dRot2 * vDetailPos.xz / 0.085 );
// sand ripples: directional sine (~0.35 m wavelength, crests ~NNE), phase-warped
// by the coarse fBm so crests bend, masked patchy by the fine roughness fBm, and
// fwidth-attenuated so the un-mipmapped sine can never moiré at distance.
float ripPhase = dot( vDetailPos.xz, vec2( 0.94, 0.34 ) ) / 0.35 + ( dCoarse.b - 0.5 ) * 2.6;
float ripAA = 1.0 - smoothstep( 0.25, 0.5, fwidth( ripPhase ) );
float ripMask = smoothstep( 0.35, 0.75, dFine.a ) * dFadeFine * ripAA;
float rip = sin( 6.2831853 * ripPhase );
diffuseColor.rgb *= mix( 1.0, 0.84 + 0.32 * mix( dCoarse.b, dFine.b, 0.5 ), dFade );
diffuseColor.rgb *= mix( 1.0, 0.86 + 0.28 * dUltra.b, dFadeUltra );
diffuseColor.rgb *= 1.0 - 0.08 * ripMask * ( 0.5 + 0.5 * rip );`,
      )
      .replace(
        '#include <roughnessmap_fragment>',
        `#include <roughnessmap_fragment>
roughnessFactor = clamp( roughnessFactor
  - 0.25 * ( mix( dCoarse.a, dFine.a, 0.6 ) - 0.5 ) * dFade
  - 0.15 * ( dUltra.a - 0.5 ) * dFadeUltra, 0.05, 1.0 );`,
      )
      .replace(
        '#include <normal_fragment_maps>',
        `#include <normal_fragment_maps>
{
  vec2 dnC = dCoarse.rg * 2.0 - 1.0;
  vec2 dnF = ( dFine.rg * 2.0 - 1.0 ) * mat2( 0.8, 0.6, -0.6, 0.8 );
  vec2 dnU = ( dUltra.rg * 2.0 - 1.0 ) * mat2( 0.6, -0.8, 0.8, 0.6 );
  vec2 dnRip = vec2( 0.94, 0.34 ) * cos( 6.2831853 * ripPhase ) * 0.30 * ripMask;
  vec2 dnXZ = ( dnC * 0.55 + dnF * 0.9 * dFadeFine + dnU * 1.4 * dFadeUltra + dnRip ) * dFade * detailNormalScale;
  vec3 dWN = normalize( vDetailNormal + vec3( dnXZ.x, 0.0, dnXZ.y ) );
  normal = normalize( ( viewMatrix * vec4( dWN, 0.0 ) ).xyz );
}`,
      );
  };
}
