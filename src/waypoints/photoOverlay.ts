import type { Waypoint } from './waypoints';
import type { PhotoProvider, RawPhoto } from './photoProvider';
import { Wording } from '../mission/wording';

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
`;

export class PhotoOverlay {
  private el: HTMLElement | null = null;
  private onClose: (() => void) | null = null;
  private readonly provider: PhotoProvider;
  private readonly wording: Wording;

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
      if (e.key !== 'Escape') return;
      const lightbox = document.getElementById('photo-lightbox');
      if (lightbox) lightbox.remove();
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
    for (const p of photos) {
      const fig = document.createElement('figure');
      const img = document.createElement('img');
      img.loading = 'lazy';
      img.src = p.small || p.medium;
      img.alt = p.imageid;
      img.addEventListener('click', () => this.openLightbox(p));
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

  private openLightbox(p: RawPhoto): void {
    document.getElementById('photo-lightbox')?.remove();
    const box = document.createElement('div');
    box.id = 'photo-lightbox';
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
        <img src="${escapeHtml(p.large || p.medium)}" alt="${escapeHtml(p.imageid)}" />
        <div class="caption"><b>${escapeHtml(p.imageid)}</b> · ${escapeHtml(p.caption)}<br>
          <span class="facts">${escapeHtml(facts.join(' · '))}</span>
          ${p.link ? `· <a href="${escapeHtml(p.link)}" target="_blank" rel="noreferrer">journal entry ↗</a>` : ''}
        </div>
      `;
    } else {
      box.innerHTML = `
      <img src="${p.large || p.medium}" alt="${p.imageid}" />
      <div class="caption">${this.wording.plain(this.wording.t.photoCaption, { instrument: p.instrument, sol: p.sol, id: p.imageid })}
        ${p.fullRes ? `· <a href="${p.fullRes}" target="_blank" rel="noreferrer">full resolution ↗</a>` : ''}
      </div>
    `;
    }
    box.addEventListener('click', (e) => {
      if (e.target === box || (e.target as HTMLElement).tagName === 'IMG') box.remove();
    });
    document.body.appendChild(box);
  }

  close(): void {
    if (!this.el) return;
    this.el.remove();
    this.el = null;
    document.getElementById('photo-lightbox')?.remove();
    this.onClose?.();
    this.onClose = null;
  }
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
}
