// The Android Back button (and the browser's) closes the topmost open layer
// (photo browser, lightbox, panorama, big map, menu) instead of leaving the
// mission. Layers stand on history entries, one per depth.
//
// A layer closed another way (its own X, Esc) leaves its entry in place for the
// next layer to reuse. Stepping back at that moment would race with a layer that
// opens right after it (photo browser → panorama): history.back() is
// asynchronous and would take the new layer's entry. A Back press that finds no
// layer open passes over the spare entries, so it still leaves in one press.

const depthOf = (state: unknown): number => (state as { layerDepth?: number } | null)?.layerDepth ?? 0;

const stack: { close: () => void }[] = [];
let depth = depthOf(history.state); // history entries of ours at or before the current one

addEventListener('popstate', (e) => {
  const d = depthOf(e.state);
  const forward = d > depth;
  depth = d;
  if (forward) return;
  const top = stack.pop();
  if (top) top.close();
  else history.back(); // a spare entry: keep going
});

/**
 * Call when a layer opens; `close` closes it (called when Back is pressed).
 * Returns `release`: call it when the layer closes by any other route (safe to call twice).
 */
export function openLayer(close: () => void): () => void {
  const layer = { close };
  stack.push(layer);
  if (stack.length > depth) history.pushState({ layerDepth: ++depth }, '');
  return () => {
    const i = stack.indexOf(layer);
    if (i >= 0) stack.splice(i, 1);
  };
}
