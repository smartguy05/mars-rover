import { lowerQuality, switchQuality, type QualityName } from '../settings';

// A phone can lose the WebGL context (memory pressure, the tab was in the
// background). three cannot rebuild a whole game's resources in place, so the
// page saves and reloads. If that happens twice within a minute the next
// reload is at a lower preset; if it still happens on the lowest one we stop
// reloading and ask, so it can never loop.

const STAMP = 'mars.contextLost';
const RELOAD_DELAY_MS = 1000;
const LOOP_WINDOW_MS = 60_000;

export interface ContextRecoveryOptions {
  /** write the game state (called before any reload) */
  save: () => void;
  quality: QualityName;
}

function box(): HTMLDivElement {
  const el = document.createElement('div');
  el.style.cssText =
    'position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);z-index:100;max-width:80vw;' +
    'padding:16px 20px;border-radius:8px;background:rgba(26,15,10,0.94);color:#ffc98a;' +
    'font:15px system-ui,sans-serif;text-align:center;line-height:1.4;border:1px solid #6b4a2f;';
  document.body.appendChild(el);
  return el;
}

export function installContextRecovery(canvas: HTMLCanvasElement, opts: ContextRecoveryOptions): void {
  let handled = false;
  canvas.addEventListener('webglcontextlost', (e) => {
    e.preventDefault(); // tells the browser we handle it
    if (handled) return;
    handled = true;
    try {
      opts.save();
    } catch {
      /* saving must not stop the recovery */
    }
    let last = 0;
    try {
      last = Number(sessionStorage.getItem(STAMP)) || 0;
      sessionStorage.setItem(STAMP, String(Date.now()));
    } catch {
      /* storage blocked: treat as the first time */
    }
    const again = Date.now() - last < LOOP_WINDOW_MS;
    const el = box();
    if (!again) {
      el.textContent = 'The graphics were interrupted. Reloading…';
      setTimeout(() => location.reload(), RELOAD_DELAY_MS);
      return;
    }
    if (opts.quality === 'mobile') {
      el.textContent = 'The graphics keep stopping, even at the lowest setting. Closing other tabs or apps may help.';
      const retry = document.createElement('button');
      retry.textContent = 'Try again';
      retry.style.cssText =
        'display:block;margin:12px auto 6px;padding:8px 18px;font:inherit;border-radius:6px;border:1px solid #ffc98a;background:#3a2417;color:#ffc98a;';
      retry.onclick = () => location.reload();
      const link = document.createElement('a');
      link.href = '/';
      link.textContent = 'All missions';
      link.style.cssText = 'color:#ffc98a;font-size:13px;';
      el.append(retry, link);
      return;
    }
    const lower = lowerQuality(opts.quality);
    el.textContent = `The graphics stopped again. Switching to ${lower} quality…`;
    // switchQuality saves the preset and drops ?q= and ?reset
    setTimeout(() => switchQuality(lower), RELOAD_DELAY_MS);
  });
}
