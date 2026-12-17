// Keyboard state → rover input. WASD / arrows drive; other systems (photo
// overlay, etc.) can register key handlers and pause driving via `enabled`.

export class Input {
  enabled = true;
  private readonly down = new Set<string>();
  private readonly keyHandlers = new Map<string, () => void>();
  // the on-screen joystick (-1..1; steer + = left, as the keys)
  private stickThrottle = 0;
  private stickSteer = 0;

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

  /** The analog source (touch joystick); added to the keys, clamped. 0, 0 releases it. */
  setStick(throttle: number, steer: number): void {
    this.stickThrottle = clamp1(throttle);
    this.stickSteer = clamp1(steer);
  }

  /** Run a key's handler as if it were pressed: on-screen buttons share the E/F/G/Escape paths. */
  trigger(key: string): void {
    this.keyHandlers.get(key.toLowerCase())?.();
  }

  get throttle(): number {
    if (!this.enabled) return 0;
    return clamp1((this.down.has('w') || this.down.has('arrowup') ? 1 : 0) -
      (this.down.has('s') || this.down.has('arrowdown') ? 1 : 0) + this.stickThrottle);
  }

  get steer(): number {
    if (!this.enabled) return 0;
    return clamp1((this.down.has('a') || this.down.has('arrowleft') ? 1 : 0) -
      (this.down.has('d') || this.down.has('arrowright') ? 1 : 0) + this.stickSteer);
  }
}

const clamp1 = (v: number): number => Math.max(-1, Math.min(1, v));
