import { qualityChoices, switchQuality, type QualityName } from '../settings';
import type { MissionConfig } from '../mission/config';
import { enterImmersive } from '../platform';
import { touchText } from '../mission/wording';
import { isTouchMode } from './touchControls';

// Start screen: mission context, controls, and the data credits that the
// source imagery licenses ask for (text from the mission's mission.json), plus
// a link back to the landing page. Shown over the loaded scene; any key or
// click (a tap) dismisses it. On a short screen the card goes into two columns
// and scrolls if it still does not fit; a scroll gesture is not a click.

const CSS = `
#start-screen { position: fixed; inset: 0; z-index: 25; display: flex; align-items: center;
  justify-content: center; background: rgba(12,8,5,.55); font-family: system-ui, sans-serif;
  transition: opacity .5s; }
#start-screen { box-sizing: border-box; padding: max(8px, env(safe-area-inset-top)) max(8px, env(safe-area-inset-right))
  max(8px, env(safe-area-inset-bottom)) max(8px, env(safe-area-inset-left)); }
#start-screen .card { background: rgba(20,14,10,.92); border: 1px solid #ffc98a44;
  border-radius: 16px; padding: 30px 38px; max-width: 560px; color: #e8d5c0;
  max-height: 100%; overflow-y: auto; box-sizing: border-box; overscroll-behavior: contain; position: relative; }
#start-screen .cols { display: flex; flex-direction: column; }
#start-screen .left, #start-screen .right { display: contents; }
#start-screen h1 { order: 1; } #start-screen .sub { order: 2; } #start-screen .controls { order: 3; }
#start-screen .quality { order: 4; } #start-screen .credits { order: 5; } #start-screen .go { order: 6; }
#start-screen h1 { margin: 0; color: #ffc98a; font-size: 26px; letter-spacing: 5px; }
#start-screen .sub { opacity: .75; font-size: 13.5px; margin: 8px 0 16px; line-height: 1.5; }
#start-screen .controls { display: grid; grid-template-columns: auto 1fr; gap: 5px 14px;
  font-size: 13.5px; margin-bottom: 16px; }
#start-screen .controls b { color: #ffc98a; font-weight: 600; }
#start-screen .credits { font-size: 10.5px; opacity: .5; line-height: 1.6; }
#start-screen .quality { display: flex; align-items: center; gap: 8px; font-size: 13px; margin-bottom: 16px; }
#start-screen .quality button { background: none; border: 1px solid #ffc98a55; color: #e8d5c0;
  border-radius: 6px; padding: 4px 12px; font: inherit; cursor: pointer; }
#start-screen .quality button.on { background: #ffc98a; color: #20140c; border-color: #ffc98a; }
#start-screen .missions { float: right; font-size: 12.5px; color: #ffc98a; opacity: .7;
  text-decoration: none; letter-spacing: 1px; margin-top: 6px; }
#start-screen .missions:hover { opacity: 1; }
#start-screen .go { margin-top: 14px; font-size: 14px; color: #ffc98a; animation: pulse 1.6s infinite; }
html.touch #start-screen .quality button { min-height: 40px; padding: 4px 14px; }
html.touch #start-screen .missions { padding: 10px 6px; margin-top: -4px; }
@media (max-height: 520px) {
  #start-screen .card { max-width: min(900px, 100%); padding: 14px 22px; border-radius: 12px; }
  #start-screen .cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 24px; align-items: start; }
  #start-screen .left, #start-screen .right { display: flex; flex-direction: column; }
  #start-screen .missions { position: absolute; top: 12px; right: 18px; float: none; margin: 0; }
  #start-screen h1 { font-size: 20px; letter-spacing: 4px; }
  #start-screen .sub { font-size: 11.5px; margin: 6px 0 8px; line-height: 1.35; }
  #start-screen .controls { font-size: 11.5px; gap: 2px 10px; margin: 22px 0 6px; line-height: 1.3; }
  #start-screen .quality { font-size: 12px; margin-bottom: 0; gap: 6px; flex-wrap: wrap; }
  #start-screen .quality button, html.touch #start-screen .quality button { min-height: 32px; padding: 2px 10px; }
  #start-screen .credits { font-size: 9px; line-height: 1.35; }
  #start-screen .go { order: 4; margin: 4px 0 8px; font-size: 13px; }
}
@keyframes pulse { 50% { opacity: .45; } }
`;

/** `photosHint` is the photo provider's line for the E key (PhotoProvider.controlsHint). */
export function showStartScreen(
  quality: QualityName,
  text: MissionConfig['start'],
  onDismiss: () => void,
  photosHint = "view Perseverance's photos at a waypoint",
  lines: { panorama: string; click: string } = { panorama: 'first-person panorama at a waypoint', click: 'click a waypoint' },
): void {
  const style = document.createElement('style');
  style.textContent = CSS;
  document.head.appendChild(style);

  const touch = isTouchMode();
  const controls = touch
    ? `
        <b>left thumb</b><span>drive: slide up / down for forward / reverse, left / right to steer</span>
        <b>Photos</b><span>${photosHint}</span>
        <b>Panorama</b><span>${lines.panorama}</span>
        <b>${touchText(lines.click)}</b><span>autopilot there (map or 3D marker) · the Cancel button or the stick takes the wheel back</span>
        <b>drag / pinch</b><span>orbit / zoom camera</span>
        <b>map</b><span>tap it to enlarge; tap a stop to drive there</span>
        <b>menu</b><span>full screen, graphics quality, all missions</span>`
    : `
        <b>W / S</b><span>drive forward / reverse</span>
        <b>A / D</b><span>steer</span>
        <b>E</b><span>${photosHint}</span>
        <b>F</b><span>${lines.panorama}</span>
        <b>${lines.click}</b><span>autopilot there (map dot or 3D marker) · Esc or W/A/S/D cancels</span>
        <b>mouse drag / wheel</b><span>orbit / zoom camera</span>
        <b>G</b><span>cycle graphics quality</span>`;
  const el = document.createElement('div');
  el.id = 'start-screen';
  el.innerHTML = `
    <div class="card">
      <a class="missions" href="/" title="choose another mission">ALL MISSIONS</a>
      <div class="cols">
        <div class="left">
          <h1>${text.title}</h1>
          <div class="sub">${touch ? touchText(text.blurb) : text.blurb}</div>
          <div class="quality">Graphics
            ${qualityChoices(quality)
              .map((q) => `<button data-q="${q.name}" class="${q.name === quality ? 'on' : ''}">${q.label}</button>`)
              .join('')}
          </div>
        </div>
        <div class="right">
          <div class="controls">${controls}
          </div>
          <div class="go">${touch ? 'tap to take the wheel' : 'press any key to take the wheel'}</div>
          <div class="credits">${text.credits}</div>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(el);

  el.querySelector('.missions')!.addEventListener('click', (e) => e.stopPropagation());
  for (const btn of el.querySelectorAll<HTMLButtonElement>('.quality button')) {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const q = btn.dataset.q as QualityName;
      if (q !== quality) switchQuality(q);
    });
  }

  const dismiss = (e?: Event) => {
    // full screen and landscape lock need a tap, so they start from this very handler
    if (e?.type === 'click' && isTouchMode()) void enterImmersive();
    removeEventListener('keydown', dismiss);
    el.removeEventListener('click', dismiss);
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 500);
    onDismiss();
  };
  addEventListener('keydown', dismiss);
  el.addEventListener('click', dismiss);
}
