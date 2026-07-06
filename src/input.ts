// Keyboard state → rover input. WASD / arrows drive; other systems (photo
// overlay, etc.) can register key handlers and pause driving via `enabled`.

export class Input {
  enabled = true;
  private readonly down = new Set<string>();
  private readonly keyHandlers = new Map<string, () => void>();

  constructor() {
    addEventListener('keydown', (e) => {
      if (e.repeat) return;
      const handler = this.keyHandlers.get(e.key.toLowerCase());
      if (handler) handler();
      this.down.add(e.key.toLowerCase());
    });
    addEventListener('keyup', (e) => this.down.delete(e.key.toLowerCase()));
    addEventListener('blur', () => this.down.clear());
  }

  onKey(key: string, handler: () => void): void {
    this.keyHandlers.set(key.toLowerCase(), handler);
  }

  get throttle(): number {
    if (!this.enabled) return 0;
    return (this.down.has('w') || this.down.has('arrowup') ? 1 : 0) -
      (this.down.has('s') || this.down.has('arrowdown') ? 1 : 0);
  }

  get steer(): number {
    if (!this.enabled) return 0;
    return (this.down.has('a') || this.down.has('arrowleft') ? 1 : 0) -
      (this.down.has('d') || this.down.has('arrowright') ? 1 : 0);
  }
}
