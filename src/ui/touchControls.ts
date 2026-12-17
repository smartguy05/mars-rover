import type { Input } from '../input';
import { canFullscreen, enterImmersive, exitFullscreen, isFullscreen, isInstalledApp, isTouchPrimary } from '../platform';
import { openLayer } from './backStack';

// Touch controls: a floating left-thumb joystick, action buttons (photos,
// panorama, cancel autopilot) and a small menu. Touch mode is the class `touch`
// on <html>: on from the start on phones and tablets, and on at the first touch
// anywhere else (a laptop with a touchscreen); it goes off again when a driving
// key or a mouse is used on a device whose main pointer is not a finger.
// Everything is hidden by CSS unless the class is on, and by the game while the
// start screen, photo browser or panorama is up (input disabled).

export const isTouchMode = (): boolean => document.documentElement.classList.contains('touch');
const setTouchMode = (on: boolean): void => {
  document.documentElement.classList.toggle('touch', on);
};

const STICK_R = 60; // px: how far the knob travels
const DEAD = 0.12;
const DRIVE_KEYS = new Set(['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright']);

const CSS = `
html, body { overscroll-behavior: none; }
body { user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; -webkit-tap-highlight-color: transparent; }
#photo-overlay .grid figcaption, #photo-lightbox .caption { user-select: text; -webkit-user-select: text; }
#tc-root { display: none; }
html.touch #tc-root { display: block; }
#tc-root.off { display: none !important; }
#tc-zone { position: fixed; left: 0; bottom: 0; width: 46vw; height: 64vh; z-index: 12; touch-action: none; }
#tc-layer { position: fixed; inset: 0; z-index: 12; pointer-events: none; }
#tc-hint, #tc-base { position: absolute; width: ${STICK_R * 2}px; height: ${STICK_R * 2}px; box-sizing: border-box;
  border-radius: 50%; border: 2px solid #ffc98a66; background: rgba(20,14,10,.18); }
#tc-hint { left: max(24px, calc(env(safe-area-inset-left) + 12px)); bottom: max(24px, calc(env(safe-area-inset-bottom) + 12px)); opacity: .55; }
#tc-hint::after { content: ''; position: absolute; left: 50%; top: 50%; width: 36px; height: 36px; margin: -18px;
  border-radius: 50%; background: #ffc98a33; border: 1px solid #ffc98a55; }
#tc-base { display: none; left: 0; top: 0; background: rgba(20,14,10,.3); }
#tc-knob { position: absolute; left: 50%; top: 50%; width: 52px; height: 52px; margin: -26px;
  border-radius: 50%; background: rgba(255,201,138,.55); border: 2px solid #ffc98acc; }
#tc-actions { position: fixed; z-index: 16; right: max(14px, env(safe-area-inset-right)); bottom: 196px;
  display: flex; gap: 8px; }
.tc-btn { min-width: 44px; min-height: 44px; box-sizing: border-box; padding: 8px 14px; border-radius: 12px;
  background: rgba(20,14,10,.82); color: #ffc98a; border: 1px solid #ffc98a66; font: 600 14px system-ui, sans-serif;
  touch-action: manipulation; cursor: pointer; display: none; }
.tc-btn:active { background: rgba(60,38,20,.95); }
.tc-btn.show { display: block; }
#tc-menu-btn { position: fixed; z-index: 16; display: block; top: max(8px, env(safe-area-inset-top));
  right: calc(max(8px, env(safe-area-inset-right)) + var(--mm-w, 130px) + 10px); padding: 0; width: 44px; font-size: 20px; line-height: 1; }
#tc-menu-back { position: fixed; inset: 0; z-index: 28; display: none; touch-action: manipulation; }
#tc-menu-back.open { display: block; }
#tc-menu { position: fixed; z-index: 29; display: none; flex-direction: column; gap: 6px; padding: 8px; min-width: 210px;
  top: calc(max(8px, env(safe-area-inset-top)) + 50px);
  right: calc(max(8px, env(safe-area-inset-right)) + var(--mm-w, 130px) + 10px);
  background: rgba(20,14,10,.95); border: 1px solid #ffc98a55; border-radius: 12px; }
#tc-menu.open { display: flex; }
#tc-menu .tc-btn, #tc-menu a.tc-btn { display: flex; align-items: center; text-align: left; text-decoration: none; width: 100%; }
#tc-menu .tc-btn[hidden] { display: none; }
#rotate-notice { position: fixed; inset: 0; z-index: 100; display: none; flex-direction: column; align-items: center;
  justify-content: center; gap: 18px; background: #120b07; color: #e8d5c0; font-family: system-ui, sans-serif; text-align: center;
  touch-action: none; }
#rotate-notice .phone { font-size: 56px; display: inline-block; animation: tc-rot 2.4s ease-in-out infinite; }
#rotate-notice .msg { font-size: 22px; color: #ffc98a; letter-spacing: 1px; }
#rotate-notice a { color: #ffc98a; font-size: 14px; letter-spacing: 1px; padding: 12px 18px; }
@keyframes tc-rot { 0%, 25% { transform: rotate(0); } 60%, 100% { transform: rotate(-90deg); } }
@media (orientation: portrait) and (pointer: coarse) { #rotate-notice { display: flex; } }
@media (max-height: 520px) {
  html.touch #tc-actions { bottom: 68px; }
}
`;

export interface TouchHooks {
  /** false while the start screen, photo browser or a panorama is up */
  active: () => boolean;
  /** buttons that would do something at the nearby stop */
  canPhotos: () => boolean;
  canPanorama: () => boolean;
  /** the autopilot is driving */
  autopilotActive: () => boolean;
  qualityName: string;
}

export class TouchControls {
  private readonly root = document.createElement('div');
  private readonly zone = document.createElement('div');
  private readonly base = document.createElement('div');
  private readonly knob = document.createElement('div');
  private readonly hint = document.createElement('div');
  private readonly photos = this.button('Photos', 'Photos');
  private readonly panorama = this.button('Panorama', 'Panorama');
  private readonly cancel = this.button('Cancel autopilot', 'Cancel autopilot');
  private readonly menuBtn = this.button('Menu', '\u2630');
  private readonly menu = document.createElement('div');
  private readonly menuBack = document.createElement('div');
  private readonly fsBtn = this.button('Full screen', 'Full screen');
  private readonly gfxBtn = this.button('Graphics', 'Graphics');
  private stickId: number | null = null;
  private ox = 0;
  private oy = 0;
  private releaseMenuLayer: (() => void) | null = null;
  private readonly shown = new Map<HTMLElement, boolean>();

  constructor(private readonly input: Input, private readonly hooks: TouchHooks) {
    if (isTouchPrimary()) setTouchMode(true);
    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    this.root.id = 'tc-root';
    const layer = document.createElement('div');
    layer.id = 'tc-layer';
    this.hint.id = 'tc-hint';
    this.base.id = 'tc-base';
    this.knob.id = 'tc-knob';
    this.base.appendChild(this.knob);
    layer.append(this.hint, this.base);
    this.zone.id = 'tc-zone';

    const actions = document.createElement('div');
    actions.id = 'tc-actions';
    actions.append(this.cancel, this.photos, this.panorama);
    this.menuBtn.id = 'tc-menu-btn';
    this.menuBtn.classList.add('show');
    this.menuBtn.setAttribute('aria-haspopup', 'true');

    this.menu.id = 'tc-menu';
    this.menuBack.id = 'tc-menu-back';
    this.fsBtn.classList.add('show');
    this.gfxBtn.classList.add('show');
    const missions = document.createElement('a');
    missions.className = 'tc-btn show';
    missions.href = '/';
    missions.textContent = 'All missions';
    missions.setAttribute('aria-label', 'All missions');
    this.menu.append(this.fsBtn, this.gfxBtn, missions);
    this.root.append(layer, this.zone, actions, this.menuBtn, this.menuBack, this.menu);
    document.body.appendChild(this.root);

    const notice = document.createElement('div');
    notice.id = 'rotate-notice';
    notice.innerHTML =
      '<span class="phone" aria-hidden="true">\u{1F4F1}</span><div class="msg">Turn your device sideways</div>' +
      '<a href="/">All missions</a>';
    document.body.appendChild(notice);

    this.photos.addEventListener('click', () => input.trigger('e'));
    this.panorama.addEventListener('click', () => input.trigger('f'));
    this.cancel.addEventListener('click', () => input.trigger('escape'));
    this.menuBtn.addEventListener('click', () => (this.menuOpen ? this.closeMenu() : this.openMenu()));
    this.menuBack.addEventListener('click', () => this.closeMenu());
    this.gfxBtn.addEventListener('click', () => {
      this.closeMenu();
      input.trigger('g');
    });
    this.fsBtn.addEventListener('click', () => {
      this.closeMenu();
      void (isFullscreen() ? exitFullscreen() : enterImmersive());
    });
    document.addEventListener('fullscreenchange', () => this.labels());
    this.labels();

    this.stickEvents();
    this.modeEvents();
    addEventListener('blur', () => this.releaseStick());
    // a long press must not open the browser's menu on the canvas or the controls
    addEventListener('contextmenu', (e) => {
      if (isTouchMode() && e.target instanceof HTMLElement && (e.target.tagName === 'CANVAS' || this.root.contains(e.target))) {
        e.preventDefault();
      }
    });
  }

  private get menuOpen(): boolean {
    return this.menu.classList.contains('open');
  }

  private button(label: string, text: string): HTMLButtonElement {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'tc-btn';
    b.setAttribute('aria-label', label);
    b.textContent = text;
    return b;
  }

  private labels(): void {
    const q = this.hooks.qualityName;
    this.gfxBtn.textContent = `Graphics: ${q[0].toUpperCase()}${q.slice(1)}`;
    this.fsBtn.textContent = isFullscreen() ? 'Exit full screen' : 'Full screen';
    this.fsBtn.hidden = isInstalledApp() || !canFullscreen();
  }

  private openMenu(): void {
    this.labels();
    this.menu.classList.add('open');
    this.menuBack.classList.add('open');
    this.releaseMenuLayer = openLayer(() => this.closeMenu(true));
  }

  private closeMenu(fromBack = false): void {
    this.menu.classList.remove('open');
    this.menuBack.classList.remove('open');
    const release = this.releaseMenuLayer;
    this.releaseMenuLayer = null;
    if (!fromBack) release?.();
  }

  // ---- touch mode on and off ----

  private modeEvents(): void {
    addEventListener(
      'pointerdown',
      (e) => {
        if (e.pointerType === 'touch') setTouchMode(true);
        else if (e.pointerType === 'mouse' && !isTouchPrimary()) setTouchMode(false);
      },
      true,
    );
    addEventListener('keydown', (e) => {
      if (DRIVE_KEYS.has(e.key.toLowerCase()) && !isTouchPrimary()) setTouchMode(false);
    });
  }

  // ---- the joystick ----

  private stickEvents(): void {
    const z = this.zone;
    z.addEventListener('pointerdown', (e) => {
      if (this.stickId !== null || !this.hooks.active()) return;
      this.stickId = e.pointerId;
      z.setPointerCapture(e.pointerId);
      // the ring appears under the thumb, kept on screen
      this.ox = Math.min(Math.max(e.clientX, STICK_R + 8), innerWidth - STICK_R - 8);
      this.oy = Math.min(Math.max(e.clientY, STICK_R + 8), innerHeight - STICK_R - 8);
      this.base.style.display = 'block';
      this.base.style.transform = `translate(${this.ox - STICK_R}px, ${this.oy - STICK_R}px)`;
      this.hint.style.display = 'none';
      this.moveStick(e.clientX, e.clientY);
      e.preventDefault();
    });
    z.addEventListener('pointermove', (e) => {
      if (e.pointerId !== this.stickId) return;
      if (!this.hooks.active()) return this.releaseStick();
      this.moveStick(e.clientX, e.clientY);
    });
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture'] as const) {
      z.addEventListener(type, (e) => {
        if (e.pointerId === this.stickId) this.releaseStick();
      });
    }
  }

  private moveStick(x: number, y: number): void {
    let dx = x - this.ox;
    let dy = y - this.oy;
    const len = Math.hypot(dx, dy);
    if (len > STICK_R) {
      dx = (dx / len) * STICK_R;
      dy = (dy / len) * STICK_R;
    }
    this.knob.style.transform = `translate(${dx}px, ${dy}px)`;
    const mag = Math.min(1, len / STICK_R);
    if (mag < DEAD) return this.input.setStick(0, 0);
    const m = (mag - DEAD) / (1 - DEAD); // 0 at the dead zone's edge, 1 at the rim
    this.input.setStick(-(dy / len) * m, -(dx / len) * m);
  }

  private releaseStick(): void {
    if (this.stickId === null) return;
    const id = this.stickId;
    this.stickId = null;
    try {
      this.zone.releasePointerCapture(id);
    } catch {
      /* already released */
    }
    this.input.setStick(0, 0);
    this.base.style.display = 'none';
    this.knob.style.transform = '';
    this.hint.style.display = '';
  }

  /** once per frame: show what applies at the nearby stop, let go of the stick if driving is off */
  update(): void {
    const active = this.hooks.active();
    this.root.classList.toggle('off', !active);
    if (!active || matchMedia('(orientation: portrait) and (pointer: coarse)').matches) this.releaseStick();
    if (!active) return;
    this.show(this.photos, this.hooks.canPhotos());
    this.show(this.panorama, this.hooks.canPanorama());
    this.show(this.cancel, this.hooks.autopilotActive());
  }

  private show(el: HTMLElement, on: boolean): void {
    if (this.shown.get(el) === on) return;
    this.shown.set(el, on);
    el.classList.toggle('show', on);
  }
}
