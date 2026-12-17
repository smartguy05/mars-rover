import type { PhotoProvider, PhotoResult, PhotoTab, RawPhoto } from './photoProvider';
import type { Waypoint } from './waypoints';

// Self-hosted stop photos: one data/photos.json per mission, shaped
//   { "source": "Apollo 17 Hasselblad photographs",
//     "tabs": [{ "key": "pan", "label": "Panorama frames" }, …],
//     "stops": { "<waypoint rmc>": [RawPhoto, …] } }
// with image URLs on our own host (no CORS limits). Image paths may be
// relative: they resolve against photos.json's own URL, so "photos/x.webp" in
// /missions/apollo17/data/photos.json means /missions/apollo17/data/photos/x.webp
// — the generator writes "../photos/…" accordingly. A photo's `tab` names
// the tab it is listed under; an "All" tab (shown first) precedes the file's tabs. Fetched
// once, when the mission starts (it is small), so the prompt can say whether a
// stop has any. A missing file or a stop without an entry is not an error: the
// browser just says there are no photos for it yet (or gives the file's `emptyNotes`
// entry for that stop, e.g. a stop where the crew took none).

interface PhotosFile {
  source?: string;
  tabs?: { key: string; label: string }[];
  stops?: Record<string, RawPhoto[]>;
  /** Optional, per stop: why it has no photos (shown instead of the default empty note). */
  emptyNotes?: Record<string, string>;
}

const ALL: PhotoTab = { label: 'All', match: () => true };

export function createStaticPhotoProvider(url: string): PhotoProvider {
  const base = new URL(url, location.href);
  const resolve = (u: string) => (u ? new URL(u, base).pathname : u);
  let file: Promise<PhotosFile> | null = null;
  let loaded: PhotosFile | null = null;
  const load = (): Promise<PhotosFile> =>
    (file ??= fetch(url)
      .then((r) => (r.ok && (r.headers.get('content-type') ?? '').includes('json') ? r.json() : {}))
      .catch(() => ({}))
      .then((f: PhotosFile) => {
        for (const list of Object.values(f.stops ?? {})) {
          for (const p of list) {
            p.small = resolve(p.small);
            p.medium = resolve(p.medium);
            p.large = resolve(p.large);
          }
        }
        return (loaded = f);
      }));
  void load();
  return {
    get sourceLabel(): string {
      return loaded?.source ?? 'Mission photographs';
    },
    get tabs(): PhotoTab[] {
      const tabs = (loaded?.tabs ?? []).map((t) => ({ label: t.label, match: (p: RawPhoto) => p.tab === t.key }));
      return [ALL, ...tabs];
    },
    positioned: false,
    emptyNote: 'No photographs have been added for this stop yet.',
    unreachableNote: 'Could not load this mission’s photo list.',
    loadingNote: 'loading photographs…',
    controlsHint: 'view the photographs taken at a stop',
    hasPhotos(wp: Waypoint): boolean | null {
      return loaded ? (loaded.stops?.[wp.rmc]?.length ?? 0) > 0 : null;
    },
    async photosFor(wp: Waypoint): Promise<PhotoResult> {
      const f = await load();
      return { photos: f.stops?.[wp.rmc] ?? [], joined: true, emptyNote: f.emptyNotes?.[wp.rmc] };
    },
  };
}
