import { switchQuality, type QualityName } from '../settings';
import type { MissionConfig } from '../mission/config';

// Start screen: mission context, controls, and the data credits that the
// source imagery licenses ask for (text from the mission's mission.json), plus
// a link back to the landing page. Shown over the loaded scene; any key or
// click dismisses it.

const CSS = `
#start-screen { position: fixed; inset: 0; z-index: 25; display: flex; align-items: center;
  justify-content: center; background: rgba(12,8,5,.55); font-family: system-ui, sans-serif;
  transition: opacity .5s; }
#start-screen .card { background: rgba(20,14,10,.92); border: 1px solid #ffc98a44;
  border-radius: 16px; padding: 30px 38px; max-width: 560px; color: #e8d5c0; }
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

  const el = document.createElement('div');
  el.id = 'start-screen';
  el.innerHTML = `
    <div class="card">
      <a class="missions" href="/" title="choose another mission">ALL MISSIONS</a>
      <h1>${text.title}</h1>
      <div class="sub">${text.blurb}</div>
      <div class="controls">
        <b>W / S</b><span>drive forward / reverse</span>
        <b>A / D</b><span>steer</span>
        <b>E</b><span>${photosHint}</span>
        <b>F</b><span>${lines.panorama}</span>
        <b>${lines.click}</b><span>autopilot there (map dot or 3D marker) · Esc or W/A/S/D cancels</span>
        <b>mouse drag / wheel</b><span>orbit / zoom camera</span>
        <b>G</b><span>cycle graphics quality</span>
      </div>
      <div class="quality">Graphics
        ${(['low', 'medium', 'high'] as const)
          .map((q) => `<button data-q="${q}" class="${q === quality ? 'on' : ''}">${q[0].toUpperCase()}${q.slice(1)}</button>`)
          .join('')}
      </div>
      <div class="credits">${text.credits}</div>
      <div class="go">press any key to take the wheel</div>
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

  const dismiss = () => {
    removeEventListener('keydown', dismiss);
    el.removeEventListener('click', dismiss);
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 500);
    onDismiss();
  };
  addEventListener('keydown', dismiss);
  el.addEventListener('click', dismiss);
}
