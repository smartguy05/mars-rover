import type { Waypoint } from './waypoints';
import type { PhotoPointing, PhotoProvider, PhotoResult, PhotoTab, RawPhoto } from './photoProvider';

// Perseverance raw-images API (mars.nasa.gov, CORS *). We query by the
// waypoint's sol, then join client-side on site+drive (string/int coercion —
// the API returns drive as a string, waypoints as an int). If the join finds
// nothing (mid-drive images at an RMC not in the waypoints file), fall back
// to everything shot that sol.

const API = 'https://mars.nasa.gov/rss/api/?feed=raw_images&category=mars2020&feedtype=json';
const MAX_PAGES = 4; // 100/page hard cap upstream

function parseTuple(s: unknown): number[] | null {
  if (typeof s !== 'string') return null;
  const parts = s.trim().replace(/^\(/, '').replace(/\)$/, '').split(',');
  if (parts.length === 0 || parts.some((p) => p.trim() === '')) return null;
  const nums = parts.map((p) => parseFloat(p));
  return nums.some((n) => Number.isNaN(n)) ? null : nums;
}

function parseVec3(s: unknown): [number, number, number] | null {
  const t = parseTuple(s);
  return t && t.length === 3 ? (t as [number, number, number]) : null;
}

function parseRect(s: unknown): { x: number; y: number; w: number; h: number } | null {
  const t = parseTuple(s);
  return t && t.length === 4 ? { x: t[0], y: t[1], w: t[2], h: t[3] } : null;
}

function parseCahv(
  list: unknown,
): { A: [number, number, number] | null; H: [number, number, number] | null; V: [number, number, number] | null } | null {
  if (typeof list !== 'string') return null;
  const parts = list.split(';');
  const A = parseVec3(parts[1]);
  const H = parseVec3(parts[2]);
  const V = parseVec3(parts[3]);
  if (!A || !H || !V) return null;
  return { A, H, V };
}

function parsePointing(img: any): PhotoPointing | undefined {
  const ext = img?.extended;
  if (!ext) return undefined;
  const mastAz = parseFloat(ext.mastAz);
  const mastEl = parseFloat(ext.mastEl);
  if (
    ext.mastAz == null ||
    ext.mastEl == null ||
    ext.mastAz === 'UNK' ||
    ext.mastEl === 'UNK' ||
    Number.isNaN(mastAz) ||
    Number.isNaN(mastEl)
  ) {
    return undefined;
  }

  const cahv = parseCahv(img?.camera?.camera_model_component_list);
  const rect = parseRect(ext.subframeRect);
  const dim = parseTuple(ext.dimension);
  const scaleFactor = parseFloat(ext.scaleFactor);

  return {
    mastAz,
    mastEl,
    cameraVector: parseVec3(img?.camera?.camera_vector),
    modelType: typeof img?.camera?.camera_model_type === 'string' ? img.camera.camera_model_type : '',
    A: cahv?.A ?? null,
    H: cahv?.H ?? null,
    V: cahv?.V ?? null,
    subframe: rect,
    dimension: dim && dim.length === 2 ? { w: dim[0], h: dim[1] } : null,
    scaleFactor: Number.isNaN(scaleFactor) ? 1 : scaleFactor,
  };
}

export const CAMERA_TABS: PhotoTab[] = [
  { label: 'Mastcam-Z', match: (p) => p.instrument.startsWith('MCZ_') },
  { label: 'Navcam', match: (p) => p.instrument.startsWith('NAVCAM_') },
  { label: 'Hazcam', match: (p) => p.instrument.includes('HAZCAM') },
  { label: 'All', match: () => true },
];

const cache = new Map<string, PhotoResult>();

export async function fetchWaypointPhotos(wp: Waypoint): Promise<PhotoResult> {
  const cached = cache.get(wp.rmc);
  if (cached) return cached;

  const all: RawPhoto[] = [];
  for (let page = 0; page < MAX_PAGES; page++) {
    const url =
      `${API}&num=100&page=${page}&order=sol+asc` +
      `&condition_2=${wp.sol}:sol:gte&condition_3=${wp.sol}:sol:lte` +
      `&extended=sample_type::full,`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`raw_images API: ${res.status}`);
    const data = await res.json();
    for (const img of data.images ?? []) {
      all.push({
        imageid: img.imageid,
        sol: img.sol,
        site: img.site,
        drive: String(img.drive),
        instrument: img.camera?.instrument ?? '?',
        dateTakenUtc: img.date_taken_utc ?? '',
        small: img.image_files?.small ?? '',
        medium: img.image_files?.medium ?? '',
        large: img.image_files?.large ?? '',
        fullRes: img.image_files?.full_res ?? '',
        pointing: parsePointing(img),
      });
    }
    if (!data.images || all.length >= (data.total_results ?? 0)) break;
  }

  const joined = all.filter(
    (p) => p.site === wp.site && String(p.drive) === String(wp.drive),
  );
  const result: PhotoResult =
    joined.length > 0 ? { photos: joined, joined: true } : { photos: all, joined: false };
  cache.set(wp.rmc, result);
  return result;
}

export const marsRawApiProvider: PhotoProvider = {
  sourceLabel: 'Perseverance raw images',
  tabs: CAMERA_TABS,
  photosFor: fetchWaypointPhotos,
};
