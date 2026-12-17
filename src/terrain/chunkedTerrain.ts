import * as THREE from 'three';
import type { TerrainMeta } from '../world/coords';
import type { Heightfield } from './heightfield';
import { applyTerrainDetail } from './detailLayer';
import type { SurfaceProfile } from '../bodies/types';
import type { TerrainLimits } from '../settings';

// The playable region as a grid of 256 m chunks. Each chunk is one mesh whose
// geometry is rebuilt at 3 discrete LODs (by distance to the rover) with a
// dropped skirt hiding cracks between neighboring LODs. Vertex normals come
// from the heightfield gradient so shading is identical across LOD levels.
//
// Two optional extras, switched on by the body's view profile (the Moon has no
// fog to hide what they fix; Mars uses neither, and its chunks are built
// exactly as they always were):
// - geomorph: a LOD0/LOD1 chunk blends its vertex heights toward the next
//   coarser LOD's surface as it nears its switch distance, so at the switch
//   the two meshes have the same shape and nothing moves. The blend is done on
//   the CPU (a chunk's heights are rewritten only when its blend factor moves
//   by 1%), so shadow, AO and depth passes all see the same surface.
// - far tiles (needs meta.json `far_tiles`, tools/far_tiles.py): groups of
//   group × group chunks whose nearest point is past farTileDistM are drawn as
//   one mesh at the LOD2 vertex spacing (the same vertices as LOD2 chunks, so
//   the swap only changes texture resolution, far away) with one merged,
//   downsampled texture. That is one draw call per group out there instead of
//   one per chunk, and the full-resolution tiles of far groups are only
//   loaded near them and released again when the rover has left.
//
// Optional `limits` (the mobile preset): its own LOD and far distances and
// load/drop margins, and tiles decoded off the main thread with
// createImageBitmap, downsampled when wider than the limit. All of it is off
// without `limits`, and then tiles load through TextureLoader as always.

const LOD_STEP_M = [1, 4, 16]; // vertex spacing per LOD
const LOD_SKIRT_M = [3, 10, 30];
// Rebuild budget per frame, weighted by cost: a LOD0 rebuild (257² grid,
// 67,077 verts with skirt) costs ~8-15 ms and counts double, so at most one
// LOD0 rebuild lands per frame, or two cheaper LOD1/LOD2 rebuilds.
const REBUILD_COST = [2, 1, 1];
const REBUILD_BUDGET_PER_FRAME = 2;
const TEXTURE_CONCURRENCY = 8;
const TEX_ANISOTROPY = 16;
/** Geomorph window: a chunk at LOD n starts blending at this fraction of its switch distance. */
const MORPH_START = 0.65;
const MORPH_EPS = 0.01;
/** A far group turns near again only this much inside farTileDistM (no flicker at the line). */
const FAR_HYSTERESIS_M = 64;
/** Full-resolution chunk tiles are fetched for groups nearer than farTileDistM + this… */
const TEX_LOAD_MARGIN_M = 512;
/** …and released once their group is further than farTileDistM + this. */
const TEX_DROP_MARGIN_M = 1536;
/** A far group's texture is queued as if it were this many times nearer than it is. */
const FAR_TEX_PRIORITY = 8;

interface Chunk {
  cx: number;
  cy: number;
  mesh: THREE.Mesh;
  material: THREE.MeshStandardMaterial;
  lod: number;
  centerX: number;
  centerZ: number;
  texRequested?: boolean;
  /** applied geomorph blend (0 = own LOD, 1 = next coarser LOD's shape) */
  morph: number;
  group: FarGroup | null;
}

interface FarGroup {
  gx: number;
  gy: number;
  x0: number;
  z0: number;
  x1: number;
  z1: number;
  mesh: THREE.Mesh;
  material: THREE.MeshStandardMaterial;
  chunks: Chunk[];
  /** drawn as the merged mesh */
  far: boolean;
  texRequested?: boolean;
}

/** Fine and next-coarser-LOD heights of a geomorphing chunk's vertices. */
interface MorphData {
  fine: Float32Array;
  coarse: Float32Array;
}

type TexJob = { chunk: Chunk; group?: undefined; d: number } | { group: FarGroup; chunk?: undefined; d: number };

export class ChunkedTerrain {
  readonly group = new THREE.Group();
  private readonly chunks: Chunk[] = [];
  private readonly groups: FarGroup[] = [];
  private readonly meta: TerrainMeta;
  private readonly field: Heightfield;
  private readonly surface: SurfaceProfile;
  private texQueue: TexJob[] = [];
  private texLoading = 0;
  private readonly texLoader = new THREE.TextureLoader();
  private readonly limits: TerrainLimits | null;
  /** bitmap loaders (limits only): chunk tiles and far tiles, each with its own resize */
  private chunkBitmapLoader: THREE.ImageBitmapLoader | null = null;
  private farBitmapLoader: THREE.ImageBitmapLoader | null = null;
  private texLoadMargin = TEX_LOAD_MARGIN_M;
  private texDropMargin = TEX_DROP_MARGIN_M;
  private texConcurrency = TEXTURE_CONCURRENCY;
  private anisotropy = TEX_ANISOTROPY;
  /** bytes of tile textures on the GPU (RGBA8 plus mips), for the memory estimate */
  private texBytes = 0;
  /** < [0] → LOD0, < [1] → LOD1, else LOD2 (the body's view profile) */
  private readonly lodDistM: [number, number];
  private readonly geomorph: boolean;
  private readonly farDistM: number;
  private readonly tileUrl: (cx: number, cy: number) => string;
  private readonly farTileUrl: ((gx: number, gy: number) => string) | null;
  private focusX = 0;
  private focusZ = 0;

  /**
   * `tileUrl` gives the imagery tile of chunk (cx, cy); `farTileUrl` the merged
   * texture of far group (gx, gy), when meta.json has `far_tiles` and the body
   * a farTileDistM.
   */
  constructor(
    meta: TerrainMeta,
    field: Heightfield,
    surface: SurfaceProfile,
    tileUrl: (cx: number, cy: number) => string,
    farTileUrl: ((gx: number, gy: number) => string) | null = null,
    limits: TerrainLimits | null = null,
  ) {
    this.meta = meta;
    this.field = field;
    this.surface = surface;
    this.limits = limits;
    this.lodDistM = limits ? limits.lodDistM : surface.view.lodDistM;
    this.geomorph = surface.view.geomorph;
    this.tileUrl = tileUrl;
    const useFar = !!(meta.far_tiles && surface.view.farTileDistM !== null && farTileUrl);
    this.farTileUrl = useFar ? farTileUrl : null;
    this.farDistM = useFar ? (limits ? limits.farTileDistM : (surface.view.farTileDistM as number)) : Infinity;
    if (limits) this.setupLimits(limits, meta);

    for (let cy = 0; cy < meta.chunks_y; cy++) {
      for (let cx = 0; cx < meta.chunks_x; cx++) {
        const material = this.terrainMaterial();
        const mesh = new THREE.Mesh(this.buildGeometry(cx, cy, 2), material);
        mesh.receiveShadow = true;
        this.group.add(mesh);
        this.chunks.push({
          cx,
          cy,
          mesh,
          material,
          lod: 2,
          centerX: (cx + 0.5) * meta.chunk_m,
          centerZ: (cy + 0.5) * meta.chunk_m,
          morph: 0,
          group: null,
        });
      }
    }
    if (useFar) this.buildFarGroups();
  }

  private setupLimits(l: TerrainLimits, meta: TerrainMeta): void {
    this.texLoadMargin = l.texLoadMarginM;
    this.texDropMargin = l.texDropMarginM;
    this.texConcurrency = l.texConcurrency;
    this.anisotropy = l.anisotropy;
    if (typeof createImageBitmap !== 'function') return; // old browser: plain loader
    const opts = (px: number, max: number): ImageBitmapOptions => ({
      // the bitmap is flipped here, and flipY is off on its texture (three ignores flipY for bitmaps)
      imageOrientation: 'flipY',
      premultiplyAlpha: 'none',
      ...(max > 0 && px > max ? { resizeWidth: max, resizeHeight: max, resizeQuality: 'high' as const } : {}),
    });
    // A `tex_edge: "shared"` tile's UVs are half texels of meta.tex_tile_px. Resizing keeps the
    // image's extent, so the same UVs still hit the same ground points (no change needed); only
    // the edge texels become averages of two original rows, which neighbours share half of.
    const max = meta.tex_edge === 'shared' ? l.maxSharedEdgeTilePx : l.maxChunkTilePx;
    this.chunkBitmapLoader = new THREE.ImageBitmapLoader().setOptions(opts(meta.tex_tile_px, max));
    if (meta.far_tiles) {
      const farPx = meta.far_tiles.group * meta.far_tiles.px_per_chunk;
      this.farBitmapLoader = new THREE.ImageBitmapLoader().setOptions(opts(farPx, l.maxFarTilePx));
    }
  }

  /** Bytes of tile textures uploaded and not yet released (RGBA8 + mipmaps). */
  get textureBytes(): number {
    return this.texBytes;
  }

  private terrainMaterial(): THREE.MeshStandardMaterial {
    const material = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      roughness: 1,
      metalness: 0,
    });
    // flat body tone until the real imagery tile arrives
    material.color.set(this.surface.terrain.placeholderColor);
    applyTerrainDetail(material, this.surface.terrain, this.surface.sunDir);
    return material;
  }

  private buildFarGroups(): void {
    const { chunk_m, chunks_x, chunks_y } = this.meta;
    const g = this.meta.far_tiles!.group;
    const step = this.stepOf(2);
    for (let gy = 0; gy * g < chunks_y; gy++) {
      for (let gx = 0; gx * g < chunks_x; gx++) {
        const cw = Math.min(g, chunks_x - gx * g);
        const ch = Math.min(g, chunks_y - gy * g);
        const x0 = gx * g * chunk_m;
        const z0 = gy * g * chunk_m;
        const material = this.terrainMaterial();
        const geo = this.buildGrid(x0, z0, Math.round((cw * chunk_m) / step), Math.round((ch * chunk_m) / step), step, LOD_SKIRT_M[2]);
        const mesh = new THREE.Mesh(geo, material);
        mesh.receiveShadow = true;
        mesh.visible = false;
        this.group.add(mesh);
        const grp: FarGroup = {
          gx, gy, x0, z0, x1: x0 + cw * chunk_m, z1: z0 + ch * chunk_m, mesh, material, chunks: [], far: false,
        };
        for (let j = 0; j < ch; j++) {
          for (let i = 0; i < cw; i++) {
            const c = this.chunks[(gy * g + j) * chunks_x + gx * g + i];
            c.group = grp;
            grp.chunks.push(c);
          }
        }
        this.groups.push(grp);
      }
    }
  }

  /** True once every queued texture tile has finished loading. */
  get texturesIdle(): boolean {
    return this.texQueue.length === 0 && this.texLoading === 0;
  }

  /** Draw calls the terrain would issue with no frustum culling: visible chunks + far groups. */
  get meshCount(): { chunks: number; farGroups: number } {
    let chunks = 0;
    for (const c of this.chunks) if (c.mesh.visible) chunks++;
    let farGroups = 0;
    for (const g of this.groups) if (g.far) farGroups++;
    return { chunks, farGroups };
  }

  /** Kick off async texture loads, nearest to (x,z) first. */
  loadTextures(x: number, z: number): void {
    this.focusX = x;
    this.focusZ = z;
    // only tiles that haven't been requested yet — re-prioritising must
    // never re-download (and re-upload) tiles that are already on the GPU
    const jobs: TexJob[] = [];
    for (const c of this.chunks) {
      if (c.texRequested) continue;
      // with far tiles, a far group's full-resolution tiles wait until it nears
      if (c.group && this.groupDist(c.group, x, z) > this.farDistM + this.texLoadMargin) continue;
      jobs.push({ chunk: c, d: Math.hypot(c.centerX - x, c.centerZ - z) });
    }
    // far groups are few, small, and fill the whole distant view: they jump
    // ahead of all but the nearest chunk tiles
    for (const g of this.groups) {
      if (!g.texRequested) jobs.push({ group: g, d: this.groupDist(g, x, z) / FAR_TEX_PRIORITY });
    }
    this.texQueue = jobs.sort((a, b) => a.d - b.d);
    for (let i = 0; i < this.texConcurrency; i++) this.pumpTextures();
  }

  private pumpTextures(): void {
    const job = this.texQueue.shift();
    if (!job) return;
    const target = job.chunk ?? job.group;
    target.texRequested = true;
    this.texLoading++;
    const url = job.chunk ? this.tileUrl(job.chunk.cx, job.chunk.cy) : this.farTileUrl!(job.group.gx, job.group.gy);
    const done = (tex: THREE.Texture) => {
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = this.anisotropy; // clamped to the GPU max at upload
      if (tex.userData.bytes === undefined) {
        const img = tex.image as { width: number; height: number };
        tex.userData.bytes = Math.round(img.width * img.height * 4 * (4 / 3));
      }
      if (target.texRequested) {
        this.texBytes += tex.userData.bytes as number;
        // a tile released and re-requested while in flight arrives twice
        if (target.material.map && target.material.map !== tex) this.releaseMap(target.material.map);
        target.material.map = tex;
        target.material.color.set(0xffffff);
        target.material.needsUpdate = true;
      } else {
        tex.userData.bytes = 0; // never counted
        this.releaseMap(tex); // released while it was in flight
      }
      this.texLoading--;
      this.pumpTextures();
    };
    const fail = () => {
      this.texLoading--;
      this.pumpTextures();
    };
    const plain = () => this.texLoader.load(url, done, undefined, fail);
    const bitmaps = job.chunk ? this.chunkBitmapLoader : this.farBitmapLoader;
    if (!bitmaps) {
      plain();
      return;
    }
    // decoded (and downsampled) off the main thread; if that is refused, the full-size tile
    bitmaps.load(
      url,
      (bitmap) => {
        const tex = new THREE.Texture(bitmap as unknown as HTMLImageElement);
        tex.flipY = false; // flipped when decoded
        tex.needsUpdate = true;
        tex.userData.bytes = Math.round(bitmap.width * bitmap.height * 4 * (4 / 3));
        // the GPU has its copy after the upload: drop the decoded pixels
        tex.onUpdate = () => bitmap.close();
        done(tex);
      },
      undefined,
      plain,
    );
  }

  /** Dispose a tile texture, also closing a bitmap that was never uploaded. */
  private releaseMap(tex: THREE.Texture): void {
    this.texBytes -= (tex.userData.bytes as number | undefined) ?? 0;
    tex.userData.bytes = 0;
    tex.dispose();
    (tex.image as { close?: () => void } | null)?.close?.();
  }

  /** Swap chunk LODs based on distance to the rover; a cost-weighted budget per frame. */
  update(focusX: number, focusZ: number): void {
    if (this.groups.length) this.updateFarGroups(focusX, focusZ, false);
    let spent = 0;
    for (const chunk of this.chunks) {
      if (spent >= REBUILD_BUDGET_PER_FRAME) break;
      if (chunk.group?.far) continue; // hidden behind its group's merged mesh, and LOD2 already
      const want = this.desiredLod(chunk, focusX, focusZ);
      if (want !== chunk.lod) {
        this.rebuild(chunk, want, focusX, focusZ);
        spent += REBUILD_COST[want];
      }
    }
    if (this.geomorph) this.updateMorphs(focusX, focusZ);
  }

  /**
   * Rebuild every chunk whose LOD doesn't match its distance to (x,z), with
   * no per-frame budget. Meant to be called once at boot, while the loading
   * screen is still up, so the player doesn't watch LOD pop-in stream in.
   */
  primeLods(x: number, z: number): void {
    if (this.groups.length) this.updateFarGroups(x, z, true);
    for (const chunk of this.chunks) {
      const want = this.desiredLod(chunk, x, z);
      if (want !== chunk.lod) this.rebuild(chunk, want, x, z);
    }
    if (this.geomorph) this.updateMorphs(x, z);
  }

  private rebuild(chunk: Chunk, lod: number, focusX: number, focusZ: number): void {
    chunk.mesh.geometry.dispose();
    chunk.mesh.geometry = this.buildGeometry(chunk.cx, chunk.cy, lod);
    chunk.lod = lod;
    if (this.geomorph) {
      chunk.morph = 0; // the new geometry holds its own LOD's heights
      this.applyMorph(chunk, this.morphFactor(chunk, focusX, focusZ));
    }
  }

  private desiredLod(chunk: Chunk, focusX: number, focusZ: number): number {
    const d = Math.hypot(chunk.centerX - focusX, chunk.centerZ - focusZ);
    return d < this.lodDistM[0] ? 0 : d < this.lodDistM[1] ? 1 : 2;
  }

  // ---- geomorphing ---------------------------------------------------------

  private morphFactor(chunk: Chunk, focusX: number, focusZ: number): number {
    if (chunk.lod >= 2) return 0;
    const L = this.lodDistM[chunk.lod];
    const d = Math.hypot(chunk.centerX - focusX, chunk.centerZ - focusZ);
    return THREE.MathUtils.smoothstep(d, L * MORPH_START, L);
  }

  private updateMorphs(focusX: number, focusZ: number): void {
    for (const chunk of this.chunks) {
      if (chunk.lod >= 2 || !chunk.mesh.visible) continue;
      const m = this.morphFactor(chunk, focusX, focusZ);
      const settled = (m === 0 || m === 1) && m !== chunk.morph;
      if (settled || Math.abs(m - chunk.morph) >= MORPH_EPS) this.applyMorph(chunk, m);
    }
  }

  private applyMorph(chunk: Chunk, m: number): void {
    const data = chunk.mesh.geometry.userData.morph as MorphData | undefined;
    if (!data || m === chunk.morph) return;
    const pos = chunk.mesh.geometry.getAttribute('position') as THREE.BufferAttribute;
    const arr = pos.array as Float32Array;
    const { fine, coarse } = data;
    for (let i = 0; i < fine.length; i++) arr[i * 3 + 1] = fine[i] + (coarse[i] - fine[i]) * m;
    pos.needsUpdate = true;
    chunk.morph = m;
  }

  /**
   * Height of LOD `lod`'s surface at (x, z): bilinear over that LOD's grid,
   * split into the same two triangles per quad buildGrid() emits.
   */
  private lodSurfaceAt(x: number, z: number, x0: number, z0: number, lod: number): number {
    const step = this.stepOf(lod);
    const n = Math.round(this.meta.chunk_m / step);
    const fx = (x - x0) / step;
    const fz = (z - z0) / step;
    const i = Math.min(n - 1, Math.max(0, Math.floor(fx)));
    const j = Math.min(n - 1, Math.max(0, Math.floor(fz)));
    const u = fx - i;
    const v = fz - j;
    const ax = x0 + i * step;
    const az = z0 + j * step;
    const ha = this.field.heightAt(ax, az);
    const hb = this.field.heightAt(ax + step, az);
    const hc = this.field.heightAt(ax, az + step);
    const hd = this.field.heightAt(ax + step, az + step);
    // triangles (a, c, b) and (b, c, d): the diagonal runs from b to c
    return u + v <= 1 ? ha + u * (hb - ha) + v * (hc - ha) : hd + (1 - u) * (hc - hd) + (1 - v) * (hb - hd);
  }

  // ---- far groups ----------------------------------------------------------

  /** Distance from (x, z) to the nearest point of a group's rectangle. */
  private groupDist(g: FarGroup, x: number, z: number): number {
    const dx = Math.max(g.x0 - x, 0, x - g.x1);
    const dz = Math.max(g.z0 - z, 0, z - g.z1);
    return Math.hypot(dx, dz);
  }

  private updateFarGroups(x: number, z: number, force: boolean): void {
    let changed = false;
    for (const g of this.groups) {
      const d = this.groupDist(g, x, z);
      const far = force ? d > this.farDistM : g.far ? d > this.farDistM - FAR_HYSTERESIS_M : d > this.farDistM;
      if (far !== g.far || force) {
        if (far !== g.far) changed = true;
        g.far = far;
        g.mesh.visible = far;
        for (const c of g.chunks) c.mesh.visible = !far;
      }
      // release full-resolution tiles the rover has left far behind
      if (far && d > this.farDistM + this.texDropMargin) {
        for (const c of g.chunks) {
          if (!c.texRequested) continue;
          c.texRequested = false;
          if (c.material.map) this.releaseMap(c.material.map);
          c.material.map = null;
          c.material.color.set(this.surface.terrain.placeholderColor);
          c.material.needsUpdate = true;
        }
      }
    }
    // the set of groups near the rover changed: fetch their tiles
    if (changed && !force) this.loadTextures(x, z);
  }

  // ---- meshing -------------------------------------------------------------

  private stepOf(lod: number): number {
    return Math.max(LOD_STEP_M[lod], this.field.res);
  }

  private buildGeometry(cx: number, cy: number, lod: number): THREE.BufferGeometry {
    const { chunk_m } = this.meta;
    const step = this.stepOf(lod);
    const n = Math.round(chunk_m / step); // quads per side
    const x0 = cx * chunk_m;
    const z0 = cy * chunk_m;
    const geo = this.buildGrid(x0, z0, n, n, step, LOD_SKIRT_M[lod], this.meta.tex_edge === 'shared');
    if (this.geomorph && lod < 2) {
      // each vertex's height on the next coarser LOD's surface; skirts keep their drop
      const pos = geo.getAttribute('position') as THREE.BufferAttribute;
      const count = pos.count;
      const fine = new Float32Array(count);
      const coarse = new Float32Array(count);
      const gridCount = (n + 1) * (n + 1);
      const skirt = LOD_SKIRT_M[lod];
      for (let k = 0; k < count; k++) {
        fine[k] = pos.getY(k);
        const c = this.lodSurfaceAt(pos.getX(k), pos.getZ(k), x0, z0, lod + 1);
        coarse[k] = k < gridCount ? c : c - skirt;
      }
      geo.userData.morph = { fine, coarse } satisfies MorphData;
    }
    return geo;
  }

  /**
   * A grid of nx × nz quads of `step` metres from (x0, z0), with a skirt dropped `skirt` metres.
   * `edgeTexels`: the tile's outer texel centres lie on the edges (meta.json tex_edge
   * 'shared'), so u, v run from half a texel to one minus half a texel; otherwise 0..1.
   */
  private buildGrid(x0: number, z0: number, nx: number, nz: number, step: number, skirt: number, edgeTexels = false): THREE.BufferGeometry {
    const N = this.meta.tex_tile_px;
    const uvOf = edgeTexels ? (f: number) => (0.5 + f * (N - 1)) / N : (f: number) => f;
    const vx = nx + 1;
    const vz = nz + 1;

    const gridCount = vx * vz;
    const skirtCount = vx * 2 + vz * 2;
    const positions = new Float32Array((gridCount + skirtCount) * 3);
    const normals = new Float32Array((gridCount + skirtCount) * 3);
    const uvs = new Float32Array((gridCount + skirtCount) * 2);

    let p = 0;
    let uv = 0;
    for (let j = 0; j < vz; j++) {
      for (let i = 0; i < vx; i++) {
        const x = x0 + i * step;
        const z = z0 + j * step;
        positions[p] = x;
        positions[p + 1] = this.field.heightAt(x, z);
        positions[p + 2] = z;
        const g = this.field.gradientAt(x, z);
        const inv = 1 / Math.hypot(g.dx, 1, g.dz);
        normals[p] = -g.dx * inv;
        normals[p + 1] = inv;
        normals[p + 2] = -g.dz * inv;
        p += 3;
        uvs[uv++] = uvOf(i / nx);
        uvs[uv++] = 1 - uvOf(j / nz);
      }
    }

    const indices: number[] = [];
    for (let j = 0; j < nz; j++) {
      for (let i = 0; i < nx; i++) {
        const a = j * vx + i;
        const b = a + 1;
        const c = a + vx;
        const d = c + 1;
        indices.push(a, c, b, b, c, d);
      }
    }

    // skirt: duplicate each border vertex, dropped by `skirt` meters
    let s = gridCount;
    const edge = (gridIndex: number) => {
      positions[s * 3] = positions[gridIndex * 3];
      positions[s * 3 + 1] = positions[gridIndex * 3 + 1] - skirt;
      positions[s * 3 + 2] = positions[gridIndex * 3 + 2];
      normals[s * 3] = normals[gridIndex * 3];
      normals[s * 3 + 1] = normals[gridIndex * 3 + 1];
      normals[s * 3 + 2] = normals[gridIndex * 3 + 2];
      uvs[s * 2] = uvs[gridIndex * 2];
      uvs[s * 2 + 1] = uvs[gridIndex * 2 + 1];
      return s++;
    };
    const addSkirtRow = (count: number, gridIndexOf: (k: number) => number, flip: boolean) => {
      let prev = edge(gridIndexOf(0));
      for (let k = 1; k < count; k++) {
        const gPrev = gridIndexOf(k - 1);
        const gCur = gridIndexOf(k);
        const cur = edge(gCur);
        if (flip) indices.push(gPrev, prev, gCur, gCur, prev, cur);
        else indices.push(gPrev, gCur, prev, prev, gCur, cur);
        prev = cur;
      }
    };
    addSkirtRow(vx, (k) => k, false); // north edge
    addSkirtRow(vx, (k) => (vz - 1) * vx + k, true); // south edge
    addSkirtRow(vz, (k) => k * vx, true); // west edge
    addSkirtRow(vz, (k) => k * vx + (vx - 1), false); // east edge

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    return geo;
  }
}
