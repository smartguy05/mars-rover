import * as THREE from 'three';
import type { TerrainMeta } from '../world/coords';
import type { Heightfield } from './heightfield';
import { applyTerrainDetail } from './detailLayer';
import type { SurfaceProfile } from '../bodies/types';

// The playable region as a grid of 256 m chunks. Each chunk is one mesh whose
// geometry is rebuilt at 3 discrete LODs (by distance to the rover) with a
// dropped skirt hiding cracks between neighboring LODs. Vertex normals come
// from the heightfield gradient so shading is identical across LOD levels.

const LOD_STEP_M = [1, 4, 16]; // vertex spacing per LOD
const LOD_SKIRT_M = [3, 10, 30];
// Rebuild budget per frame, weighted by cost: a LOD0 rebuild (257² grid,
// 67,077 verts with skirt) costs ~8-15 ms and counts double, so at most one
// LOD0 rebuild lands per frame, or two cheaper LOD1/LOD2 rebuilds.
const REBUILD_COST = [2, 1, 1];
const REBUILD_BUDGET_PER_FRAME = 2;
const TEXTURE_CONCURRENCY = 8;

interface Chunk {
  cx: number;
  cy: number;
  mesh: THREE.Mesh;
  material: THREE.MeshStandardMaterial;
  lod: number;
  centerX: number;
  centerZ: number;
  texRequested?: boolean;
}

export class ChunkedTerrain {
  readonly group = new THREE.Group();
  private readonly chunks: Chunk[] = [];
  private readonly meta: TerrainMeta;
  private readonly field: Heightfield;
  private texQueue: Chunk[] = [];
  private texLoading = 0;
  private readonly texLoader = new THREE.TextureLoader();
  /** < [0] → LOD0, < [1] → LOD1, else LOD2 (the body's view profile) */
  private readonly lodDistM: [number, number];
  private readonly tileUrl: (cx: number, cy: number) => string;

  /** `tileUrl` gives the imagery tile of chunk (cx, cy). */
  constructor(meta: TerrainMeta, field: Heightfield, surface: SurfaceProfile, tileUrl: (cx: number, cy: number) => string) {
    this.meta = meta;
    this.field = field;
    this.lodDistM = surface.view.lodDistM;
    this.tileUrl = tileUrl;

    for (let cy = 0; cy < meta.chunks_y; cy++) {
      for (let cx = 0; cx < meta.chunks_x; cx++) {
        const material = new THREE.MeshStandardMaterial({
          color: 0xffffff,
          roughness: 1,
          metalness: 0,
        });
        // flat body tone until the real imagery tile arrives
        material.color.set(surface.terrain.placeholderColor);
        applyTerrainDetail(material, surface.terrain, surface.sunDir);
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
        });
      }
    }
  }

  /** True once every queued texture tile has finished loading. */
  get texturesIdle(): boolean {
    return this.texQueue.length === 0 && this.texLoading === 0;
  }

  /** Kick off async texture loads, nearest to (x,z) first. */
  loadTextures(x: number, z: number): void {
    // only chunks whose tile hasn't been requested yet — re-prioritising must
    // never re-download (and re-upload) tiles that are already on the GPU
    this.texQueue = this.chunks.filter((c) => !c.texRequested).sort(
      (a, b) =>
        (a.centerX - x) ** 2 + (a.centerZ - z) ** 2 - ((b.centerX - x) ** 2 + (b.centerZ - z) ** 2),
    );
    for (let i = 0; i < TEXTURE_CONCURRENCY; i++) this.pumpTextures();
  }

  private pumpTextures(): void {
    const chunk = this.texQueue.shift();
    if (!chunk) return;
    chunk.texRequested = true;
    this.texLoading++;
    this.texLoader.load(
      this.tileUrl(chunk.cx, chunk.cy),
      (tex) => {
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = 16; // clamped to the GPU max at upload
        chunk.material.map = tex;
        chunk.material.color.set(0xffffff);
        chunk.material.needsUpdate = true;
        this.texLoading--;
        this.pumpTextures();
      },
      undefined,
      () => {
        this.texLoading--;
        this.pumpTextures();
      },
    );
  }

  /** Swap chunk LODs based on distance to the rover; a cost-weighted budget per frame. */
  update(focusX: number, focusZ: number): void {
    let spent = 0;
    for (const chunk of this.chunks) {
      if (spent >= REBUILD_BUDGET_PER_FRAME) break;
      const want = this.desiredLod(chunk, focusX, focusZ);
      if (want !== chunk.lod) {
        chunk.mesh.geometry.dispose();
        chunk.mesh.geometry = this.buildGeometry(chunk.cx, chunk.cy, want);
        chunk.lod = want;
        spent += REBUILD_COST[want];
      }
    }
  }

  /**
   * Rebuild every chunk whose LOD doesn't match its distance to (x,z), with
   * no per-frame budget. Meant to be called once at boot, while the loading
   * screen is still up, so the player doesn't watch LOD pop-in stream in.
   */
  primeLods(x: number, z: number): void {
    for (const chunk of this.chunks) {
      const want = this.desiredLod(chunk, x, z);
      if (want !== chunk.lod) {
        chunk.mesh.geometry.dispose();
        chunk.mesh.geometry = this.buildGeometry(chunk.cx, chunk.cy, want);
        chunk.lod = want;
      }
    }
  }

  private desiredLod(chunk: Chunk, focusX: number, focusZ: number): number {
    const d = Math.hypot(chunk.centerX - focusX, chunk.centerZ - focusZ);
    return d < this.lodDistM[0] ? 0 : d < this.lodDistM[1] ? 1 : 2;
  }

  private buildGeometry(cx: number, cy: number, lod: number): THREE.BufferGeometry {
    const { chunk_m } = this.meta;
    const step = Math.max(LOD_STEP_M[lod], this.field.res);
    const n = Math.round(chunk_m / step); // quads per side
    const verts = n + 1;
    const skirt = LOD_SKIRT_M[lod];
    const x0 = cx * chunk_m;
    const z0 = cy * chunk_m;

    const gridCount = verts * verts;
    const skirtCount = verts * 4;
    const positions = new Float32Array((gridCount + skirtCount) * 3);
    const normals = new Float32Array((gridCount + skirtCount) * 3);
    const uvs = new Float32Array((gridCount + skirtCount) * 2);

    let p = 0;
    let uv = 0;
    for (let j = 0; j < verts; j++) {
      for (let i = 0; i < verts; i++) {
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
        uvs[uv++] = i / n;
        uvs[uv++] = 1 - j / n;
      }
    }

    const indices: number[] = [];
    for (let j = 0; j < n; j++) {
      for (let i = 0; i < n; i++) {
        const a = j * verts + i;
        const b = a + 1;
        const c = a + verts;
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
    const addSkirtRow = (gridIndexOf: (k: number) => number, flip: boolean) => {
      let prev = edge(gridIndexOf(0));
      for (let k = 1; k < verts; k++) {
        const gPrev = gridIndexOf(k - 1);
        const gCur = gridIndexOf(k);
        const cur = edge(gCur);
        if (flip) indices.push(gPrev, prev, gCur, gCur, prev, cur);
        else indices.push(gPrev, gCur, prev, prev, gCur, cur);
        prev = cur;
      }
    };
    addSkirtRow((k) => k, false); // north edge
    addSkirtRow((k) => (verts - 1) * verts + k, true); // south edge
    addSkirtRow((k) => k * verts, true); // west edge
    addSkirtRow((k) => k * verts + (verts - 1), false); // east edge

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    return geo;
  }
}
