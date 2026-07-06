import { decode } from 'fast-png';
import type { TerrainMeta } from '../world/coords';

// In-memory heightfield decoded from the 16-bit PNG produced by preprocessing.
// All terrain queries in the game (meshing, rover pose, camera clamp) go
// through heightAt/gradientAt — O(1) bilinear lookups.
export class Heightfield {
  readonly width: number; // samples
  readonly height: number;
  readonly res: number; // meters between samples
  private readonly data: Uint16Array;
  private readonly yScale: number; // meters per height unit

  constructor(meta: TerrainMeta, data: Uint16Array, width: number, height: number) {
    this.data = data;
    this.width = width;
    this.height = height;
    this.res = meta.height_res_m;
    this.yScale = (meta.z_max - meta.z_min) / 65535;
  }

  static async load(meta: TerrainMeta, onStatus?: (msg: string) => void): Promise<Heightfield> {
    onStatus?.('downloading elevation model…');
    const res = await fetch('/assets/terrain/height_full.png');
    if (!res.ok) throw new Error(`height_full.png: ${res.status}`);
    const buf = await res.arrayBuffer();
    onStatus?.('decoding elevation model…');
    const png = decode(new Uint8Array(buf));
    if (png.depth !== 16 || png.channels !== 1) {
      throw new Error(`expected 16-bit grayscale heightmap, got depth=${png.depth} channels=${png.channels}`);
    }
    return new Heightfield(meta, png.data as Uint16Array, png.width, png.height);
  }

  /** Terrain height (world Y, meters above z_min) at world x/z. Clamps at edges. */
  heightAt(x: number, z: number): number {
    const fx = Math.min(Math.max(x / this.res, 0), this.width - 1.001);
    const fz = Math.min(Math.max(z / this.res, 0), this.height - 1.001);
    const x0 = Math.floor(fx);
    const z0 = Math.floor(fz);
    const tx = fx - x0;
    const tz = fz - z0;
    const i = z0 * this.width + x0;
    const h00 = this.data[i];
    const h10 = this.data[i + 1];
    const h01 = this.data[i + this.width];
    const h11 = this.data[i + this.width + 1];
    const top = h00 + (h10 - h00) * tx;
    const bot = h01 + (h11 - h01) * tx;
    return (top + (bot - top) * tz) * this.yScale;
  }

  /** d(height)/dx and d(height)/dz (unitless slope) via central differences. */
  gradientAt(x: number, z: number): { dx: number; dz: number } {
    const e = this.res;
    return {
      dx: (this.heightAt(x + e, z) - this.heightAt(x - e, z)) / (2 * e),
      dz: (this.heightAt(x, z + e) - this.heightAt(x, z - e)) / (2 * e),
    };
  }
}
