import type { MissionIndexEntry } from '../mission/config';

// Landing page: one card per mission from /missions/index.json. Plain DOM and
// no Three.js, so choosing a mission downloads nothing but this list and the
// card thumbnails; a card is a link to /?mission=<id>, which loads the game.

const CSS = `
#landing { position: fixed; inset: 0; overflow-y: auto; overflow-x: hidden; -webkit-text-size-adjust: 100%; background:
  radial-gradient(ellipse at 50% -20%, #3a2214 0%, #1a0f0a 55%, #0d0806 100%);
  color: #e8d5c0; font-family: system-ui, sans-serif; }
#landing .wrap { max-width: 1040px; margin: 0 auto; padding: 64px 28px 48px; box-sizing: border-box; }
#landing h1 { margin: 0; color: #ffc98a; font-size: 30px; font-weight: 600; letter-spacing: 6px; }
#landing .lead { margin: 10px 0 40px; max-width: 620px; font-size: 14.5px; line-height: 1.6; opacity: .72; }
#landing .grid { display: grid; gap: 22px; grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr)); }
#landing a.card { display: flex; flex-direction: column; text-decoration: none; color: inherit;
  background: rgba(20,14,10,.86); border: 1px solid #ffc98a2e; border-radius: 14px; overflow: hidden;
  transition: border-color .2s, transform .2s, box-shadow .2s; }
#landing a.card:focus-visible { border-color: #ffc98a99; outline: none; }
@media (hover: hover) {
  #landing a.card:hover, #landing a.card:focus-visible { border-color: #ffc98a99; transform: translateY(-2px);
    box-shadow: 0 10px 30px rgba(0,0,0,.45); outline: none; }
}
#landing a.card:active { border-color: #ffc98a99; }
#landing .thumb { aspect-ratio: 16 / 9; background: #241609 center / cover no-repeat; }
#landing .body { padding: 16px 18px 18px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
#landing .row { display: flex; align-items: baseline; gap: 10px; }
#landing h2 { margin: 0; font-size: 18px; font-weight: 600; color: #ffc98a; letter-spacing: 1px; }
#landing .badge { margin-left: auto; font-size: 10.5px; letter-spacing: 2px; text-transform: uppercase;
  border: 1px solid #ffc98a44; border-radius: 10px; padding: 2px 8px; opacity: .8; }
#landing .blurb { font-size: 13.5px; line-height: 1.55; opacity: .75; flex: 1; }
#landing .meta { font-size: 12px; opacity: .5; }
#landing .note { font-size: 14px; opacity: .7; }
#landing .about { margin-top: 52px; padding-top: 30px; border-top: 1px solid #ffc98a22; }
#landing .about h2 { font-size: 15px; letter-spacing: 3px; text-transform: uppercase; }
#landing .about .intro { margin: 10px 0 24px; max-width: 700px; font-size: 14px; line-height: 1.65; opacity: .75; }
#landing .facts { display: grid; gap: 20px 28px; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); }
#landing .facts h3 { margin: 0 0 6px; font-size: 13px; font-weight: 600; color: #ffc98a; letter-spacing: .5px; }
#landing .facts p { margin: 0; font-size: 13px; line-height: 1.6; opacity: .7; }
@media (max-width: 600px) {
  #landing .wrap { padding: max(36px, env(safe-area-inset-top)) max(16px, env(safe-area-inset-right)) max(32px, env(safe-area-inset-bottom)) max(16px, env(safe-area-inset-left)); }
  #landing h1 { font-size: 24px; letter-spacing: 4px; }
  #landing .lead { margin-bottom: 28px; }
  #landing .about { margin-top: 36px; }
}
@media (max-height: 520px) and (min-width: 601px) {
  #landing .wrap { padding: max(24px, env(safe-area-inset-top)) max(24px, env(safe-area-inset-right)) 32px max(24px, env(safe-area-inset-left)); }
  #landing .lead { margin-bottom: 24px; }
}
#landing footer { margin-top: 44px; font-size: 11px; opacity: .4; line-height: 1.6; }
`;

const esc = (s: string): string =>
  s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);

export async function showLanding(parent: HTMLElement): Promise<void> {
  const style = document.createElement('style');
  style.textContent = CSS;
  document.head.appendChild(style);

  const el = document.createElement('div');
  el.id = 'landing';
  el.innerHTML = `
    <div class="wrap">
      <h1>ROVER MISSIONS</h1>
      <div class="lead">Drive real landing sites, rebuilt from orbital elevation models and imagery,
        and visit the stops the crews and rovers actually made. Pick a mission; only that
        mission's terrain is downloaded.</div>
      <div class="grid"><div class="note">loading missions…</div></div>
      <section class="about">
        <h2>Built from real mission data</h2>
        <div class="intro">These places are not invented. Each site is rebuilt from what
          spacecraft measured and what the rovers and crews recorded there, as faithfully as
          the data allows.</div>
        <div class="facts">
          <div><h3>The ground</h3><p>The shape of the terrain is an elevation model measured from
            orbit by stereo imaging: Mars Reconnaissance Orbiter's HiRISE camera at Jezero (1 m
            posts) and the Lunar Reconnaissance Orbiter Camera at the Apollo sites (2 m, 5 m at the edges of Hadley). Every
            hill, crater and rille is where it really is, at true scale.</p></div>
          <div><h3>The surface</h3><p>The ground is painted with the orbiters' own photographs
            of it, at 25 cm per pixel on Mars and 50 cm on the Moon. On the Moon you can find
            the lunar modules' descent stages and the crews' tracks in them.</p></div>
          <div><h3>The light</h3><p>The sun stands where it stood when the orbital images were
            taken, so the game's shadows fall the same way as the ones in the imagery. The Earth
            hangs in the lunar sky at its true position for each landing site.</p></div>
          <div><h3>The stops</h3><p>Perseverance's waypoints come from NASA's own traverse
            data. The Apollo stations were located from the Lunar Reconnaissance Orbiter's
            images, the crews' rover navigation readouts and the traverse maps of the Apollo
            Lunar Surface Journal.</p></div>
          <div><h3>The photographs</h3><p>At each stop you can browse the pictures actually
            taken there: Perseverance's raw images from NASA, and the Apollo crews' Hasselblad
            frames. The panoramas are stitched from the crews' and the rover's own frames and
            aligned to the terrain's skyline.</p></div>
          <div><h3>The hardware</h3><p>The Lunar Roving Vehicle, lunar modules, flags and
            surface experiments are modelled at their real dimensions and stand where the
            orbiter photographed them. Perseverance is NASA's own 3D model.</p></div>
          <div><h3>What is reconstructed</h3><p>Orbital data stops at about half a metre, so
            what is finer than that — loose rocks, pebbles and the grain of the soil underfoot —
            is generated to match each site's character. Parts of a panorama the cameras did
            not cover are filled in from the game's own view. The rovers drive faster than the
            real ones did.</p></div>
        </div>
      </section>
      <footer>Not affiliated with NASA. Data credits are listed on each mission's start screen.</footer>
    </div>`;
  parent.appendChild(el);
  const grid = el.querySelector('.grid')!;

  let missions: MissionIndexEntry[];
  try {
    const res = await fetch('/missions/index.json');
    if (!res.ok) throw new Error(String(res.status));
    missions = ((await res.json()) as { missions: MissionIndexEntry[] }).missions;
  } catch {
    grid.innerHTML = '<div class="note">Could not load the mission list.</div>';
    return;
  }

  grid.innerHTML = '';
  for (const m of missions) {
    const card = document.createElement('a');
    card.className = 'card';
    card.href = `/?mission=${encodeURIComponent(m.id)}`;
    card.innerHTML = `
      <div class="thumb" role="img" aria-label="${esc(m.title)}"></div>
      <div class="body">
        <div class="row"><h2>${esc(m.title)}</h2><span class="badge">${esc(m.body)}</span></div>
        <div class="blurb">${esc(m.blurb)}</div>
        <div class="meta">download ≈ ${esc(m.size)}</div>
      </div>`;
    (card.querySelector('.thumb') as HTMLElement).style.backgroundImage = `url("${encodeURI(m.thumbnail)}")`;
    grid.appendChild(card);
  }
}
