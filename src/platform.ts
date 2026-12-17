// What kind of device this is, and full screen / landscape for touch devices.
// No Three.js here: the landing page imports this too.

/** The main pointer is a finger (phones and tablets; not a laptop with a touchscreen). */
export const isTouchPrimary = (): boolean => matchMedia('(pointer: coarse)').matches;

/** Running as an installed app (no browser bar to get rid of). */
export const isInstalledApp = (): boolean =>
  (navigator as Navigator & { standalone?: boolean }).standalone === true ||
  matchMedia('(display-mode: standalone)').matches ||
  // a page that called requestFullscreen() matches this too
  (matchMedia('(display-mode: fullscreen)').matches && !document.fullscreenElement);

export const canFullscreen = (): boolean => document.fullscreenEnabled === true;
export const isFullscreen = (): boolean => document.fullscreenElement !== null;

/**
 * Full screen, locked to landscape. Must be called from a tap or a click. Both
 * steps are best effort: the browser may refuse either (iPhones have no page
 * full screen, desktops cannot lock the orientation), and the game runs anyway.
 */
export async function enterImmersive(): Promise<void> {
  if (!isInstalledApp() && canFullscreen() && !isFullscreen()) {
    await document.documentElement.requestFullscreen({ navigationUI: 'hide' }).catch(() => undefined);
  }
  await lockLandscape();
}

/** Works in full screen and in the installed app; does nothing elsewhere. */
export async function lockLandscape(): Promise<void> {
  const o = screen.orientation as (ScreenOrientation & { lock?: (o: string) => Promise<void> }) | undefined;
  try {
    await o?.lock?.('landscape');
  } catch {
    /* not allowed here: the rotate notice covers it */
  }
}

export async function exitFullscreen(): Promise<void> {
  if (isFullscreen()) await document.exitFullscreen().catch(() => undefined);
}
