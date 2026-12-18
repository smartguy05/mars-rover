import type { Waypoint } from './waypoints';
import type { PhotoProvider, RawPhoto } from './photoProvider';
import { Wording } from '../mission/wording';
import { openLayer } from '../ui/backStack';

// Full-screen DOM photo browser for a waypoint's real rover photos.
// DOM <img> only — the NASA image host has no CORS headers, so pixels must
// never touch a canvas/WebGL texture (they would taint it). Hotlinking is fine.

const CSS = `
#photo-overlay {
  position: fixed; inset: 0; z-index: 30; background: rgba(12, 8, 5, 0.94);
  display: flex; flex-direction: column; font-family: system-ui, sans-serif;
  color: #e8d5c0;
}
#photo-overlay header {
  display: flex; align-items: baseline; gap: 14px; padding: 14px 20px 8px;
}
#photo-overlay header h2 { margin: 0; font-size: 19px; letter-spacing: 1px; color: #ffc98a; }
#photo-overlay header .sub { font-size: 13px; opacity: 0.75; }
#photo-overlay header .actions { margin-left: auto; display: flex; align-items: center; gap: 8px; }
#photo-overlay header .pano {
  cursor: pointer; font-size: 13px;
  background: #2a1d12; color: #d8b894; border: 1px solid #574433;
  border-radius: 15px; padding: 5px 14px;
}
#photo-overlay header .close {
  cursor: pointer; font-size: 26px; line-height: 1;
  background: none; border: none; color: #e8d5c0; padding: 4px 10px;
}
#photo-overlay .tabs { display: flex; gap: 6px; padding: 0 20px 10px; }
#photo-overlay .tabs button {
  background: #2a1d12; color: #d8b894; border: 1px solid #574433;
  border-radius: 15px; padding: 5px 14px; font-size: 13px; cursor: pointer;
}
#photo-overlay .tabs button.active { background: #ffc98a; color: #241609; border-color: #ffc98a; }
#photo-overlay .tabs .count { opacity: 0.6; margin-left: 5px; font-size: 11px; }
#photo-overlay .grid {
  flex: 1; overflow-y: auto; display: grid; gap: 10px; padding: 4px 20px 20px;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); align-content: start;
}
#photo-overlay .grid img {
  width: 100%; aspect-ratio: 4/3; object-fit: cover; border-radius: 6px;
  cursor: pointer; background: #1c130c; display: block;
}
#photo-overlay .grid figure { margin: 0; }
#photo-overlay .grid figcaption { font-size: 11px; opacity: 0.6; padding-top: 3px; }
#photo-overlay .grid .note { grid-column: 1 / -1; }
#photo-overlay .note { padding: 30px 20px; font-size: 15px; opacity: 0.8; }
#photo-lightbox {
  position: fixed; inset: 0; z-index: 40; background: rgba(5, 3, 2, 0.96);
  display: flex; align-items: center; justify-content: center; flex-direction: column;
}
#photo-lightbox img { max-width: 94vw; max-height: 86vh; border-radius: 4px; }
#photo-lightbox .caption {
  color: #d8b894; font: 13px system-ui, sans-serif; padding: 10px; text-align: center;
}
#photo-lightbox .caption a { color: #ffc98a; }
#photo-lightbox .caption .facts { opacity: 0.7; font-size: 12px; }
#photo-overlay .grid figcaption b { font-weight: 600; opacity: 0.95; }
#photo-lightbox { touch-action: none; overflow: hidden; }
#photo-lightbox img { transform-origin: 50% 50%; user-select: none; -webkit-user-drag: none; will-change: transform; }
#photo-lightbox .lb-close { display: none; position: absolute; top: max(8px, env(safe-area-inset-top)); right: max(8px, env(safe-area-inset-right));
  min-width: 44px; min-height: 44px; border-radius: 12px; border: 1px solid #ffc98a66; background: rgba(20,14,10,.8);
  color: #ffc98a; font-size: 24px; line-height: 1; cursor: pointer; }
html.touch #photo-lightbox .lb-close { display: block; }
#photo-lightbox .lb-nav { position: absolute; top: 50%; transform: translateY(-50%); width: 44px; height: 44px; padding: 0 0 4px; border-radius: 50%;
  border: 1px solid #ffc98a66; background: rgba(20,14,10,.7); color: #ffc98a; font-size: 30px; line-height: 1; cursor: pointer; z-index: 2; }
#photo-lightbox .lb-nav:hover { background: rgba(20,14,10,.9); border-color: #ffc98a; }
#photo-lightbox .lb-prev { left: max(8px, env(safe-area-inset-left)); }
#photo-lightbox .lb-next { right: max(8px, env(safe-area-inset-right)); }
html.touch #photo-lightbox .lb-nav { width: 52px; height: 52px; font-size: 34px; }
#photo-lightbox .count { position: absolute; top: max(8px, env(safe-area-inset-top)); left: max(10px, env(safe-area-inset-left));
  font: 12px system-ui, sans-serif; color: #d8b894; opacity: .8; pointer-events: none; }
/* small screens: a header that wraps, tabs that scroll sideways, smaller thumbnails, a 44 px close button */
@media (max-width: 700px), (max-height: 520px) {
  #photo-overlay header { flex-wrap: wrap; gap: 2px 12px; align-items: center;
    padding: max(8px, env(safe-area-inset-top)) max(14px, env(safe-area-inset-right)) 6px max(14px, env(safe-area-inset-left)); }
  #photo-overlay header h2 { font-size: 16px; }
  #photo-overlay header .sub { font-size: 12px; flex-basis: 100%; order: 3; }
  #photo-overlay header .pano { min-height: 40px; }
  #photo-overlay header .close { min-width: 44px; min-height: 44px; }
  #photo-overlay .tabs { overflow-x: auto; flex-wrap: nowrap; white-space: nowrap; -webkit-overflow-scrolling: touch;
    padding: 0 max(14px, env(safe-area-inset-right)) 8px max(14px, env(safe-area-inset-left)); }
  #photo-overlay .tabs button { flex: none; min-height: 36px; }
  #photo-overlay .tabs .sub { flex: none; }
  #photo-overlay .grid { grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 8px;
    padding: 4px max(14px, env(safe-area-inset-right)) max(16px, env(safe-area-inset-bottom)) max(14px, env(safe-area-inset-left)); }
  #photo-overlay { overscroll-behavior: contain; }
}
@media (max-height: 520px) {
  #photo-lightbox img { max-width: 100vw; max-height: 100vh; max-height: 100dvh; border-radius: 0; }
  #photo-lightbox .caption { position: absolute; left: 0; right: 0; bottom: 0; padding: 6px 14px max(6px, env(safe-area-inset-bottom));
    background: linear-gradient(transparent, rgba(5,3,2,.88) 40%); font-size: 12px; pointer-events: none; }
  #photo-lightbox .caption a { pointer-events: auto; }
}
`;

export class PhotoOverlay {
  private el: HTMLElement | null = null;
  private onClose: (() => void) | null = null;
  private readonly provider: PhotoProvider;
  private readonly wording: Wording;
  private releaseLayer: (() => void) | null = null;
  /** the photos of the tab on show, and the lightbox over them */
  private shown: RawPhoto[] = [];
  private lightbox: { box: HTMLElement; index: number; release: () => void; reset: () => void } | null = null;

  get isOpen(): boolean {
    return this.el !== null;
  }

  constructor(provider: PhotoProvider, wording = new Wording(undefined, 'SOL')) {
    this.provider = provider;
    this.wording = wording;
    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);
    addEventListener('keydown', (e) => {
      if (this.lightbox) {
        // next / previous photo; input is off while the browser is open, so the arrows do not drive
        if (e.key === 'ArrowRight') this.step(1);
        else if (e.key === 'ArrowLeft') this.step(-1);
      }
      if (e.key !== 'Escape') return;
      if (this.lightbox) this.closeLightbox();
      else this.close();
    });
  }

  async open(wp: Waypoint, onClose: () => void, onPano?: () => void): Promise<void> {
    if (this.el) return;
    this.onClose = onClose;

    const el = document.createElement('div');
    el.id = 'photo-overlay';
    const t = this.wording.t;
    el.innerHTML = `
      <header>
        <h2>${escapeHtml(this.wording.stop(t.photosTitle, wp))}</h2>
        <span class="sub">${escapeHtml(this.wording.stop(t.photosSub, wp, { source: this.provider.sourceLabel }))}</span>
        <div class="actions">
          ${onPano ? '<button class="pano">View panorama</button>' : ''}
          <button class="close" title="close (Esc)">×</button>
        </div>
      </header>
      <div class="tabs"></div>
      <div class="grid"><div class="note">${escapeHtml(this.provider.loadingNote ?? 'contacting Mars…')}</div></div>
    `;
    el.querySelector('.close')!.addEventListener('click', () => this.close());
    if (onPano) {
      el.querySelector('.pano')!.addEventListener('click', () => {
        this.close();
        onPano();
      });
    }
    document.body.appendChild(el);
    this.el = el;
    this.releaseLayer = openLayer(() => this.close(true));

    let result;
    try {
      result = await this.provider.photosFor(wp);
    } catch {
      const grid = el.querySelector('.grid')!;
      grid.innerHTML = `<div class="note">${escapeHtml(
        this.provider.unreachableNote ??
          'Could not reach the NASA raw-images API — photos need a network connection. The drive itself works fine offline.',
      )}</div>`;
      return;
    }
    if (this.el !== el) return; // closed while fetching

    const { photos, joined } = result;
    if (photos.length === 0) {
      el.querySelector('.grid')!.innerHTML = `<div class="note">${escapeHtml(
        result.emptyNote ?? this.provider.emptyNote ?? 'No raw images published for this sol.',
      )}</div>`;
      return;
    }

    const tabs = el.querySelector('.tabs') as HTMLElement;
    const pick = this.provider.tabs.map((t) => ({
      ...t,
      count: photos.filter((p) => t.match(p)).length,
    }));
    const first = pick.find((t) => t.count > 0) ?? pick[pick.length - 1];
    for (const tab of pick) {
      if (tab.count === 0) continue;
      const btn = document.createElement('button');
      btn.innerHTML = `${tab.label}<span class="count">${tab.count}</span>`;
      if (tab.label === first.label) btn.classList.add('active');
      btn.addEventListener('click', () => {
        tabs.querySelectorAll('button').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        this.renderGrid(photos.filter((p) => tab.match(p)));
      });
      tabs.appendChild(btn);
    }
    if (!joined) {
      const hint = document.createElement('span');
      hint.className = 'sub';
      hint.style.alignSelf = 'center';
      hint.textContent = '(all photos from this sol — exact spot not localized)';
      tabs.appendChild(hint);
    }
    this.renderGrid(photos.filter((p) => first.match(p)));
  }

  private renderGrid(photos: RawPhoto[]): void {
    const grid = this.el?.querySelector('.grid');
    if (!grid) return;
    grid.innerHTML = '';
    this.shown = photos;
    for (const p of photos) {
      const fig = document.createElement('figure');
      const img = document.createElement('img');
      img.loading = 'lazy';
      img.src = p.small || p.medium;
      img.alt = p.imageid;
      img.addEventListener('click', () => this.openLightbox(photos.indexOf(p)));
      const cap = document.createElement('figcaption');
      if (p.caption !== undefined) {
        // mission photographs: frame id, then the short caption
        const id = document.createElement('b');
        id.textContent = p.imageid;
        cap.append(id, document.createElement('br'), p.caption);
        img.alt = `${p.imageid}: ${p.caption}`;
      } else {
        cap.textContent = `${p.instrument} · ${p.dateTakenUtc.slice(0, 16).replace('T', ' ')}`;
      }
      fig.append(img, cap);
      grid.appendChild(fig);
    }
  }

  private step(by: number): void {
    const L = this.lightbox;
    if (!L || this.shown.length < 2) return;
    this.showPhoto((L.index + by + this.shown.length) % this.shown.length);
  }

  private openLightbox(index: number): void {
    this.closeLightbox();
    const box = document.createElement('div');
    box.id = 'photo-lightbox';
    document.body.appendChild(box);

    // zoom and pan of the photo on show (pinch, drag); a swipe at scale 1 changes photo
    let scale = 1;
    let tx = 0;
    let ty = 0;
    const apply = () => {
      const img = box.querySelector('img');
      if (img) img.style.transform = scale === 1 && tx === 0 && ty === 0 ? '' : `translate(${tx}px, ${ty}px) scale(${scale})`;
    };
    const reset = () => {
      scale = 1;
      tx = ty = 0;
      apply();
    };
    const pts = new Map<number, { x: number; y: number }>();
    let start: { x: number; y: number; t: number; onPhoto: boolean } | null = null;
    let moved = 0;
    let span = 0;
    let gesture = false; // a second finger came down: not a tap, not a swipe
    const spanOf = () => {
      const [a, b] = [...pts.values()];
      return Math.hypot(a.x - b.x, a.y - b.y);
    };
    box.addEventListener('pointerdown', (e) => {
      if ((e.target as HTMLElement).closest('.caption a, .lb-close, .lb-nav')) return;
      if (pts.size === 0) {
        start = { x: e.clientX, y: e.clientY, t: performance.now(), onPhoto: e.target === box || (e.target as HTMLElement).tagName === 'IMG' };
        moved = 0;
        gesture = false;
      } else gesture = true;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      box.setPointerCapture(e.pointerId);
      if (pts.size === 2) span = spanOf();
    });
    box.addEventListener('pointermove', (e) => {
      const p = pts.get(e.pointerId);
      if (!p) return;
      const dx = e.clientX - p.x;
      const dy = e.clientY - p.y;
      p.x = e.clientX;
      p.y = e.clientY;
      moved = Math.max(moved, start ? Math.hypot(e.clientX - start.x, e.clientY - start.y) : 0);
      if (pts.size === 2) {
        const now = spanOf();
        if (span > 0) scale = Math.min(6, Math.max(1, scale * (now / span)));
        span = now;
        if (scale === 1) tx = ty = 0;
        apply();
      } else if (scale > 1) {
        tx += dx;
        ty += dy;
        apply();
      }
    });
    const lift = (e: PointerEvent, cancelled: boolean) => {
      if (!pts.delete(e.pointerId)) return;
      if (pts.size === 1) span = 0;
      if (pts.size > 0 || !start) return;
      const s = start;
      start = null;
      if (cancelled || gesture || !s.onPhoto) return;
      const dx = e.clientX - s.x;
      const dy = e.clientY - s.y;
      if (scale === 1 && Math.abs(dx) > 50 && Math.abs(dx) > 1.5 * Math.abs(dy)) this.step(dx < 0 ? 1 : -1);
      else if (moved < 10) this.closeLightbox(); // a tap closes
    };
    box.addEventListener('pointerup', (e) => lift(e, false));
    box.addEventListener('pointercancel', (e) => lift(e, true));
    box.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        scale = Math.min(6, Math.max(1, scale * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
        if (scale === 1) tx = ty = 0;
        apply();
      },
      { passive: false },
    );

    this.lightbox = { box, index, release: openLayer(() => this.closeLightbox(true)), reset };
    this.showPhoto(index);
  }

  private showPhoto(index: number): void {
    const L = this.lightbox;
    const p = this.shown[index];
    if (!L || !p) return;
    L.index = index;
    L.reset();
    const box = L.box;
    const n = this.shown.length;
    const nav = `<span class="count">${index + 1} / ${n}</span><button class="lb-close" aria-label="Close photo">×</button>`
      + (n > 1 ? `<button class="lb-nav lb-prev" aria-label="Previous photo">‹</button><button class="lb-nav lb-next" aria-label="Next photo">›</button>` : '');
    if (p.caption !== undefined) {
      // mission photographs: id and caption, then what is known about the frame
      const facts = [
        p.photographer ? `photo: ${p.photographer}` : '',
        p.film === 'bw' ? 'black-and-white film' : p.film === 'colour' ? 'colour film' : '',
        p.instrument,
        p.magazine ? `magazine ${p.magazine}` : '',
        p.get ? `${p.getApprox ? 'about ' : ''}${p.get} GET` : '',
      ].filter(Boolean);
      box.innerHTML = `
        <img src="${escapeHtml(p.large || p.medium)}" alt="${escapeHtml(p.imageid)}" draggable="false" />
        <div class="caption"><b>${escapeHtml(p.imageid)}</b> · ${escapeHtml(p.caption)}<br>
          <span class="facts">${escapeHtml(facts.join(' · '))}</span>
          ${p.link ? `· <a href="${escapeHtml(p.link)}" target="_blank" rel="noreferrer">journal entry ↗</a>` : ''}
        </div>${nav}
      `;
    } else {
      box.innerHTML = `
      <img src="${p.large || p.medium}" alt="${p.imageid}" draggable="false" />
      <div class="caption">${this.wording.plain(this.wording.t.photoCaption, { instrument: p.instrument, sol: p.sol, id: p.imageid })}
        ${p.fullRes ? `· <a href="${p.fullRes}" target="_blank" rel="noreferrer">full resolution ↗</a>` : ''}
      </div>${nav}
    `;
    }
    box.querySelector('.lb-close')!.addEventListener('click', () => this.closeLightbox());
    for (const [sel, by] of [['.lb-prev', -1], ['.lb-next', 1]] as const) {
      box.querySelector(sel)?.addEventListener('click', (e) => {
        e.stopPropagation();
        this.step(by);
      });
    }
  }

  private closeLightbox(fromBack = false): void {
    const L = this.lightbox;
    if (!L) return;
    this.lightbox = null;
    L.box.remove();
    if (!fromBack) L.release();
  }

  close(fromBack = false): void {
    if (!this.el) return;
    this.el.remove();
    this.el = null;
    this.closeLightbox();
    const release = this.releaseLayer;
    this.releaseLayer = null;
    if (!fromBack) release?.();
    this.shown = [];
    this.onClose?.();
    this.onClose = null;
  }
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
}
