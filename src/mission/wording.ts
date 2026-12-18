// Mission-specific wording for the HUD, prompts, toasts, the autopilot line, the
// photo browser, the panorama caption and the start screen. A mission's
// mission.json may override any of these templates in its `text` block; what it
// leaves out falls back to the Mars (Jezero) wording below, which reproduces the
// strings the game showed before missions existed character for character.
//
// Templates fill {placeholders}:
//   {sol}   the stop's ordering number (Mars: the sol; Apollo: the EVA)
//   {unit}  the mission's time unit ("SOL", "EVA")
//   {stop}  the stop's display name: "<timeLabel> — <label>" when the stop has a
//           label (Apollo: "EVA 2 · Station 4 — Shorty"), else "sol <sol> stop"
//   {note}  the stop's note (Mars: the waypoint note, or "waypoint <rmc>")
//   {title} the same with "Waypoint <rmc>" as the fallback (photo browser header)
//   {rmc} {site} {drive} {m} {pts} {n} {km} {source} {instrument} {id} as named;
//   {s} is "s" unless {n} is 1
//
// No Three.js here: plain strings only.

export interface MissionText {
  /** autopilot line and its toasts: the stop's name */
  autopilotStop: string;
  /** proximity prompt (HTML) */
  prompt: string;
  /** proximity prompt when the stop has neither photos nor a panorama (HTML) */
  promptEmpty: string;
  /** proximity prompt when the stop has photos but no panorama can open there (HTML) */
  promptPhotosOnly: string;
  /** first visit to a stop that is not an objective: toast title and sub-line */
  visitToast: string;
  visitToastSub: string;
  /** F with nothing to show: toast title and sub-line */
  noPanorama: string;
  noPanoramaSub: string;
  /** photo browser header */
  photosTitle: string;
  photosSub: string;
  /** photo browser lightbox caption */
  photoCaption: string;
  /** panorama caption prefix */
  panoCaption: string;
  /** baked panorama caption: what the image is made of (after the prefix and local time) */
  panoBakedNote: string;
  /** HUD lines */
  visitedCount: string;
  /** "Perseverance had driven …" under the stats; empty string hides it */
  realDistance: string;
  allObjectives: string;
  /** HUD mission log when the mission has no objectives at all */
  noObjectives: string;
  /** start screen: the F and click lines */
  startPanorama: string;
  startClick: string;
  /** first time near hardware that has a fact card: toast title and sub-line (only missions with `facts`) */
  factHint: string;
  factHintSub: string;
  /** HUD objective list: toggle label, row buttons */
  objectivesToggle: string;
  objJump: string;
  objDrive: string;
  objPhotos: string;
  objPanorama: string;
}

export const MARS_TEXT: MissionText = {
  autopilotStop: 'sol {sol} stop',
  prompt: '<b>E</b> photos · <b>F</b> panorama — Perseverance\'s sol {sol} stop <span style="opacity:.65">({note})</span>',
  promptEmpty: '<b>E</b> photos · <b>F</b> panorama — Perseverance\'s sol {sol} stop <span style="opacity:.65">({note})</span>',
  promptPhotosOnly: '<b>E</b> photos — Perseverance\'s sol {sol} stop <span style="opacity:.65">({note})</span>',
  visitToast: 'Waypoint sol {sol} — +{pts} science pts',
  visitToastSub: 'press E to see what Perseverance photographed here',
  noPanorama: 'No positioned photos at this stop',
  noPanoramaSub: 'press E for the photo browser',
  photosTitle: 'Sol {sol} — {title}',
  photosSub: '{source} · site {site}, drive {drive} · {m} m into the mission',
  photoCaption: '{instrument} · sol {sol} · {id}',
  panoCaption: 'Sol {sol}',
  panoBakedNote: 'real Navcam photos · sky and gaps reconstructed',
  visitedCount: '{n} waypoints visited',
  realDistance: 'Perseverance had driven {km} km here',
  allObjectives: 'Free roam — every photo waypoint still awards science points.',
  noObjectives: 'No stops have been mapped for this mission yet.',
  startPanorama: 'first-person panorama at a waypoint',
  startClick: 'click a waypoint',
  factHint: 'Hardware left at the site',
  factHintSub: 'Click a piece of hardware to learn what it is',
  objectivesToggle: 'All objectives',
  objJump: 'Jump',
  objDrive: 'Drive',
  objPhotos: 'Photos',
  objPanorama: 'Panorama',
};

/** The fields of a stop the templates can use (a structural subset of Waypoint). */
export interface StopFields {
  rmc: string;
  sol: number;
  site?: number;
  drive?: number;
  note: string;
  label?: string;
  timeLabel?: string;
  distTotalM: number;
}

export class Wording {
  readonly t: MissionText;
  readonly unit: string;

  constructor(overrides: Partial<MissionText> | undefined, unit: string) {
    this.t = { ...MARS_TEXT, ...(overrides ?? {}) };
    this.unit = unit;
  }

  /** "EVA 2 · Station 4 — Shorty" for a labelled stop, else "sol 13 stop" */
  stopName(w: StopFields): string {
    if (w.label) return w.timeLabel ? `${w.timeLabel} — ${w.label}` : w.label;
    return `sol ${w.sol} stop`;
  }

  /** fill a template for a stop; `extra` adds or overrides placeholders */
  stop(template: string, w: StopFields, extra: Record<string, string | number> = {}): string {
    return fill(template, {
      sol: w.sol,
      unit: this.unit,
      stop: this.stopName(w),
      note: w.note || `waypoint ${w.rmc}`,
      title: w.note || `Waypoint ${w.rmc}`,
      rmc: w.rmc,
      site: w.site ?? '',
      drive: w.drive ?? '',
      m: w.distTotalM.toFixed(0),
      ...extra,
    });
  }

  plain(template: string, values: Record<string, string | number>): string {
    return fill(template, { unit: this.unit, ...values });
  }
}

/**
 * Touch form of a mission's key-hint wording, so no mission.json needs a touch
 * variant: a prompt that opens with key hints ("<b>E</b> photos · <b>F</b>
 * panorama — {stop}") keeps only what follows the dash (the Photos and Panorama
 * buttons say the rest), and "press E" becomes "tap Photos". Strings without
 * key hints come back unchanged.
 */
export function touchPrompt(html: string): string {
  return html.replace(/^(?:<b>[A-Za-z]{1,5}<\/b>[^<—·]*[·\s]*)+—\s*/, '');
}

export function touchText(s: string): string {
  return s.replace(/\bpress E\b/g, 'tap Photos').replace(/\bF at\b/g, 'Panorama at').replace(/\bclick a\b/g, 'tap a').replace(/\bClick a\b/g, 'Tap a').replace(/ · Esc to cancel/g, '');
}

function fill(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (m, k: string) => (k in values ? String(values[k]) : m));
}
