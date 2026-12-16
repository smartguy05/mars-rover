import type { PhotoProvider, PhotoResult, RawPhoto } from './photoProvider';
import type { Waypoint } from './waypoints';

// Self-hosted stop photos: one data/photos.json per mission, shaped
//   { "stops": { "<waypoint rmc>": [RawPhoto, …] } }
// with image URLs on our own host (no CORS limits). Fetched once, when the
// mission starts (it is small), so the prompt can say whether a stop has any.
// A missing file or a stop without an entry is not an error: the browser just
// says there are no photos for it yet.

interface PhotosFile {
  stops?: Record<string, RawPhoto[]>;
}

export function createStaticPhotoProvider(url: string): PhotoProvider {
  let file: Promise<PhotosFile> | null = null;
  const load = (): Promise<PhotosFile> =>
    (file ??= fetch(url)
      .then((r) => (r.ok && (r.headers.get('content-type') ?? '').includes('json') ? r.json() : {}))
      .catch(() => ({})));
  let loaded: PhotosFile | null = null;
  void load().then((f) => (loaded = f));
  return {
    sourceLabel: 'Mission photographs',
    tabs: [{ label: 'All', match: () => true }],
    emptyNote: 'No photographs have been added for this stop yet.',
    unreachableNote: 'Could not load this mission’s photo list.',
    loadingNote: 'loading photographs…',
    controlsHint: 'view the photographs taken at a stop',
    hasPhotos(wp: Waypoint): boolean | null {
      return loaded ? (loaded.stops?.[wp.rmc]?.length ?? 0) > 0 : null;
    },
    async photosFor(wp: Waypoint): Promise<PhotoResult> {
      const f = await load();
      return { photos: f.stops?.[wp.rmc] ?? [], joined: true };
    },
  };
}
