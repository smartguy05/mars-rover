import { openLayer } from './backStack';

// A short educational card for a piece of hardware left at an Apollo site
// (public/props/facts.json, shared by the missions). Plain DOM, styled like the
// photo browser; closes on its button, Esc, a tap outside or Android Back.

export interface FactItem {
  title: string;
  body?: string[];
  missions?: Record<string, { title?: string; note?: string }>;
  sources?: { label: string; url: string }[];
}

export interface FactsFile {
  items?: Record<string, FactItem>;
}

const CSS = `
#fact-card-backdrop {
  position: fixed; inset: 0; z-index: 35; background: rgba(8, 5, 3, 0.55);
  display: flex; align-items: center; justify-content: center;
  padding: max(10px, env(safe-area-inset-top)) max(10px, env(safe-area-inset-right)) max(10px, env(safe-area-inset-bottom)) max(10px, env(safe-area-inset-left));
  font-family: system-ui, sans-serif;
}
#fact-card {
  position: relative; box-sizing: border-box; width: 100%; max-width: 520px; max-height: 100%; overflow-y: auto;
  overscroll-behavior: contain; -webkit-overflow-scrolling: touch;
  background: rgba(20, 14, 10, 0.96); color: #e8d5c0; border: 1px solid #ffc98a55; border-radius: 12px;
  padding: 18px 22px 18px; box-shadow: 0 8px 40px rgba(0, 0, 0, 0.6);
}
#fact-card h2 { margin: 0 44px 10px 0; font-size: 20px; letter-spacing: 0.5px; color: #ffc98a; line-height: 1.25; }
#fact-card p { margin: 0 0 10px; font-size: 15px; line-height: 1.5; }
#fact-card .close {
  position: absolute; top: 8px; right: 8px; min-width: 40px; min-height: 40px; cursor: pointer;
  font-size: 26px; line-height: 1; background: none; border: none; color: #e8d5c0; border-radius: 8px;
}
#fact-card .close:hover { background: #ffffff14; }
#fact-card .note {
  margin: 12px 0; padding: 10px 12px; background: #ffc98a1f; border-left: 3px solid #ffc98a; border-radius: 4px;
  font-size: 14px; line-height: 1.45;
}
#fact-card .note b { display: block; color: #ffc98a; font-size: 11px; letter-spacing: 1.2px; text-transform: uppercase; margin-bottom: 3px; }
#fact-card .sources { margin-top: 12px; font-size: 12px; opacity: 0.85; }
#fact-card .sources a { color: #ffc98a; display: inline-block; margin: 2px 12px 2px 0; }
html.touch #fact-card .close { min-width: 44px; min-height: 44px; }
html.touch #fact-card .sources a { padding: 4px 0; }
@media (max-width: 700px), (max-height: 520px) {
  #fact-card { padding: 12px 16px 14px; }
  #fact-card h2 { font-size: 17px; margin-bottom: 8px; }
  #fact-card p { font-size: 14px; line-height: 1.42; margin-bottom: 8px; }
  #fact-card .note { font-size: 13px; margin: 8px 0; padding: 8px 10px; }
}
`;

/** "apollo15" -> "Apollo 15" */
export function missionLabel(id: string): string {
  const m = /^([a-z]+)(\d+)$/.exec(id);
  return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}` : id;
}

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

export class FactCard {
  private readonly items: Record<string, FactItem>;
  private readonly missionId: string;
  private el: HTMLElement | null = null;
  private current: string | null = null;
  private release: (() => void) | null = null;
  private openedAt = 0;
  private onClose: (() => void) | null = null;

  constructor(file: FactsFile, missionId: string) {
    this.items = file.items ?? {};
    this.missionId = missionId;
    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);
    addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && this.el) this.close();
    });
  }

  get isOpen(): boolean {
    return this.el !== null;
  }

  /** the open card's kind */
  get kind(): string | null {
    return this.current;
  }

  /** a card exists for this kind (an item with a title in the file) */
  has(kind: string): boolean {
    return !!this.items[kind]?.title;
  }

  open(kind: string, onClose?: () => void): boolean {
    const item = this.items[kind];
    if (!item?.title) return false;
    if (this.el) this.close();
    this.onClose = onClose ?? null;
    const over = item.missions?.[this.missionId];
    const title = over?.title ?? item.title;
    const backdrop = document.createElement('div');
    backdrop.id = 'fact-card-backdrop';
    const sources = (item.sources ?? []).filter((s) => s.label && /^https?:\/\//i.test(s.url ?? ''));
    backdrop.innerHTML = `
      <div id="fact-card" role="dialog" aria-label="${esc(title)}">
        <button class="close" title="close (Esc)" aria-label="close">×</button>
        <h2>${esc(title)}</h2>
        ${(item.body ?? []).map((p) => `<p>${esc(p)}</p>`).join('')}
        ${over?.note ? `<div class="note"><b>On ${esc(missionLabel(this.missionId))}</b>${esc(over.note)}</div>` : ''}
        ${sources.length ? `<div class="sources">Sources: ${sources.map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)}</a>`).join('')}</div>` : ''}
      </div>`;
    backdrop.querySelector('.close')!.addEventListener('click', () => this.close());
    backdrop.addEventListener('click', (e) => {
      // the tap that opened the card must not close it
      if (e.target === backdrop && performance.now() - this.openedAt > 300) this.close();
    });
    document.body.appendChild(backdrop);
    this.el = backdrop;
    this.current = kind;
    this.openedAt = performance.now();
    this.release = openLayer(() => this.close(true));
    return true;
  }

  close(fromBack = false): void {
    if (!this.el) return;
    this.el.remove();
    this.el = null;
    this.current = null;
    if (!fromBack) this.release?.();
    this.release = null;
    const cb = this.onClose;
    this.onClose = null;
    cb?.();
  }
}
