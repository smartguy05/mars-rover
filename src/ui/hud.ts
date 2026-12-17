import type { GameState } from '../game';
import { Wording, touchText } from '../mission/wording';
import { isTouchMode } from './touchControls';

// Plain-DOM HUD: mission stats top-left, current-objective card with compass
// arrow bottom-right, autopilot status line top-centre, transient toast
// messages for waypoint/objective awards.

const CSS = `
.hud { position: fixed; z-index: 15; color: #e8d5c0; font-family: system-ui, sans-serif;
  user-select: none; pointer-events: none; }
#hud-stats { top: 14px; left: 14px; background: rgba(20,14,10,.72); border-radius: 10px;
  padding: 10px 14px; font-size: 13px; line-height: 1.75; border: 1px solid #ffc98a22; }
#hud-stats b { color: #ffc98a; font-variant-numeric: tabular-nums; }
#hud-stats .real { opacity: .6; font-size: 11.5px; }
#hud-missions { position: fixed; z-index: 15; bottom: 16px; left: 16px; padding: 6px 12px;
  background: rgba(20,14,10,.72); border: 1px solid #ffc98a33; border-radius: 10px;
  color: #e8d5c0; font: 11px system-ui, sans-serif; letter-spacing: 2px; text-decoration: none;
  opacity: .7; transition: opacity .2s, border-color .2s; }
#hud-missions:hover, #hud-missions:focus-visible { opacity: 1; border-color: #ffc98a99; outline: none; }
#hud-objective { bottom: 16px; right: 16px; background: rgba(20,14,10,.78); border-radius: 12px;
  padding: 12px 16px; max-width: 300px; border: 1px solid #ffc98a33; }
#hud-objective .kicker { font-size: 10.5px; letter-spacing: 2px; opacity: .6; }
#hud-objective .name { color: #ffc98a; font-size: 15.5px; margin: 3px 0 5px; }
#hud-objective .blurb { font-size: 12px; opacity: .78; line-height: 1.45; }
#hud-objective .nav { display: flex; align-items: center; gap: 9px; margin-top: 8px; font-size: 13px; }
#hud-objective .arrow { display: inline-block; font-size: 19px; color: #ffc98a;
  transition: transform .2s linear; }
#hud-autopilot { top: 14px; left: 50%; transform: translateX(-50%); background: rgba(20,14,10,.8);
  border-radius: 9px; padding: 7px 16px; font-size: 13.5px; border: 1px solid #8cd7ff55;
  color: #cdeeff; white-space: nowrap; display: none; }
#hud-autopilot b { color: #8cd7ff; font-variant-numeric: tabular-nums; }
#hud-toast { top: 18%; left: 50%; transform: translateX(-50%); text-align: center;
  font-size: 17px; color: #ffc98a; background: rgba(20,14,10,.85); padding: 12px 26px;
  border-radius: 10px; border: 1px solid #ffc98a55; opacity: 0; transition: opacity .4s; }
#hud-toast .sub { font-size: 12.5px; color: #e8d5c0; opacity: .8; margin-top: 4px; }

/* touch: everything pinned to an edge keeps clear of notches, and #hud-missions
   (the menu has the link) and the map's corner are rearranged; desktop is untouched */
html.touch #hud-missions { display: none; }
html.touch #hud-stats { top: max(8px, env(safe-area-inset-top)); left: max(8px, env(safe-area-inset-left)); }
html.touch #hud-objective { bottom: max(8px, env(safe-area-inset-bottom)); right: max(8px, env(safe-area-inset-right)); pointer-events: auto; }
html.touch #hud-autopilot { top: max(8px, env(safe-area-inset-top)); }
html.touch #prompt { bottom: max(14px, calc(env(safe-area-inset-bottom) + 6px)) !important; max-width: calc(100vw - 460px); text-align: center;
  line-height: 1.35; box-sizing: border-box; }
html.touch #hud-toast { max-width: calc(100vw - 440px); }
@media (max-height: 520px) {
  html.touch #hud-stats { padding: 5px 10px; font-size: 12px; line-height: 1.5; border-radius: 8px; }
  html.touch #hud-stats .real { display: none; }
  html.touch #hud-objective { padding: 7px 11px; max-width: 210px; border-radius: 10px; cursor: pointer; }
  html.touch #hud-objective .kicker { display: none; }
  html.touch #hud-objective .name { font-size: 13px; margin: 0; }
  html.touch #hud-objective .nav { margin-top: 3px; font-size: 12px; }
  html.touch #hud-objective .arrow { font-size: 16px; }
  html.touch #hud-objective .blurb { display: none; margin-top: 5px; font-size: 11.5px; max-height: 38vh; overflow-y: auto; }
  html.touch #hud-objective.expanded { z-index: 17; max-width: 270px; }
  html.touch #hud-objective.expanded .blurb { display: block; }
  html.touch #hud-autopilot { font-size: 12px; padding: 5px 10px; max-width: calc(100vw - 460px); overflow: hidden; text-overflow: ellipsis; }
  html.touch #hud-toast { top: 52px; font-size: 14px; padding: 8px 16px; }
  html.touch #hud-toast .sub { font-size: 11.5px; }
  html.touch #prompt { font-size: 13px !important; padding: 6px 12px !important; }
}
`;

export class Hud {
  private stats: HTMLElement;
  private objective: HTMLElement;
  private toast: HTMLElement;
  private autopilot: HTMLElement;
  private autopilotText = '';
  private toastTimer = 0;
  private readonly positionOf: (rmc: string) => { x: number; z: number } | null;
  /** the mission's time unit as the stats line shows it ("SOL", "EVA") */
  private readonly timeUnit: string;
  private readonly wording: Wording;

  constructor(
    positionOf: (rmc: string) => { x: number; z: number } | null,
    timeUnit = 'SOL',
    wording = new Wording(undefined, timeUnit),
  ) {
    this.positionOf = positionOf;
    this.timeUnit = timeUnit;
    this.wording = wording;
    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    // the way back to the landing page (the start screen has one too)
    const back = document.createElement('a');
    back.id = 'hud-missions';
    back.href = '/';
    back.title = 'choose another mission (progress is saved)';
    back.textContent = '\u2190 ALL MISSIONS';
    document.body.appendChild(back);

    this.stats = this.el('hud-stats');
    this.objective = this.el('hud-objective');
    this.toast = this.el('hud-toast');
    this.autopilot = this.el('hud-autopilot');
    // short screens show the objective's name and distance; a tap opens its blurb
    this.objective.addEventListener('click', () => this.objective.classList.toggle('expanded'));
  }

  private set(el: HTMLElement, html: string): void {
    if (this.last.get(el) === html) return;
    this.last.set(el, html);
    el.innerHTML = html;
  }
  private readonly last = new Map<HTMLElement, string>();

  /** "Autopilot → <stop> · <distance> · Esc to cancel"; null hides the line */
  setAutopilot(stop: string | null, remainingM = 0, planning = false): void {
    let html = '';
    // on a touch screen there is a Cancel button, so the line drops "Esc to cancel"
    const hint = isTouchMode() ? '' : ' · Esc to cancel';
    if (stop !== null) {
      const d = planning
        ? 'planning route…'
        : remainingM >= 1000 ? `<b>${(remainingM / 1000).toFixed(2)}</b> km` : `<b>${remainingM.toFixed(0)}</b> m`;
      html = `Autopilot → <b>${escapeHtml(stop)}</b> · ${d}${hint}`;
    }
    if (html === this.autopilotText) return;
    this.autopilotText = html;
    this.autopilot.innerHTML = html;
    this.autopilot.style.display = html ? 'block' : 'none';
  }

  private el(id: string): HTMLElement {
    const div = document.createElement('div');
    div.id = id;
    div.className = 'hud';
    document.body.appendChild(div);
    return div;
  }

  update(
    game: GameState,
    roverX: number,
    roverZ: number,
    heading: number,
    odometerM: number,
    nearestRealDistM: number | null,
  ): void {
    const km = (odometerM / 1000).toFixed(2);
    const t = this.wording.t;
    const real = nearestRealDistM != null && nearestRealDistM > 0 && t.realDistance
      ? `<div class="real">${this.wording.plain(t.realDistance, { km: (nearestRealDistM / 1000).toFixed(2) })}</div>`
      : '';
    this.set(this.stats,
      `${this.timeUnit} <b>${game.sol}</b> &nbsp;·&nbsp; <b>${km}</b> km driven &nbsp;·&nbsp; ` +
      `<b>${game.points}</b> science pts` +
      `<div class="real">${this.wording.plain(t.visitedCount, { n: game.visited.size, s: game.visited.size === 1 ? '' : 's' })}</div>${real}`);

    const obj = game.currentObjective;
    if (!obj && game.objectives.length === 0) {
      this.set(this.objective,
        '<div class="kicker">MISSION LOG</div><div class="name">Free roam</div>' +
        `<div class="blurb">${t.noObjectives}</div>`);
      return;
    }
    if (!obj) {
      this.set(this.objective,
        '<div class="kicker">MISSION LOG</div><div class="name">All objectives reached!</div>' +
        `<div class="blurb">${t.allObjectives}</div>`);
      return;
    }
    const target = this.positionOf(obj.rmc);
    let nav = '';
    if (target) {
      const dx = target.x - roverX;
      const dz = target.z - roverZ;
      const dist = Math.hypot(dx, dz);
      // bearing of target relative to rover heading (0 = straight ahead)
      const bearing = Math.atan2(-dx, -dz) - heading;
      const deg = -bearing * (180 / Math.PI);
      nav = `<div class="nav"><span class="arrow" style="transform:rotate(${deg.toFixed(0)}deg)">➤</span>` +
        `<span>${dist >= 1000 ? (dist / 1000).toFixed(2) + ' km' : dist.toFixed(0) + ' m'}</span></div>`;
    }
    this.set(this.objective,
      `<div class="kicker">NEXT OBJECTIVE · ${this.timeUnit} ${obj.targetSol}</div>` +
      `<div class="name">${obj.name}</div>` +
      `<div class="blurb">${obj.blurb}</div>${nav}`);
  }

  showToast(title: string, sub: string): void {
    // on a touch screen "press E" reads "tap Photos"
    if (isTouchMode()) {
      title = touchText(title);
      sub = touchText(sub);
    }
    this.toast.innerHTML = `${title}<div class="sub">${sub}</div>`;
    this.toast.style.opacity = '1';
    clearTimeout(this.toastTimer);
    this.toastTimer = window.setTimeout(() => (this.toast.style.opacity = '0'), 4200);
  }
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
}
