import { DEFAULT_MISSION, loadMission } from './mission/config';

// Page entry. Imports no Three.js: the landing page is plain DOM, and the game
// (main.ts, Three.js, the body's sky/lighting) is a separate chunk that only
// loads once a mission is chosen.
//   /                      landing page (mission cards from /missions/index.json)
//   /?mission=<id>         that mission
//   /?test                 Jezero, for scripted runs (same as ?mission=jezero&test)

const params = new URLSearchParams(location.search);
const missionId = params.get('mission');

const loading = document.getElementById('loading');
const status = (msg: string) => {
  const el = document.getElementById('loading-status');
  if (el) el.textContent = msg;
};

async function start(): Promise<void> {
  if (!missionId && !params.has('test')) {
    loading?.remove();
    const { showLanding } = await import('./landing/landing');
    await showLanding(document.getElementById('app')!);
    return;
  }
  const mission = await loadMission(missionId ?? DEFAULT_MISSION);
  document.title = mission.loading.tab;
  const title = loading?.querySelector('.title');
  if (title) title.textContent = mission.loading.title;
  status(mission.loading.status);
  const { boot } = await import('./main');
  await boot(mission);
}

start().catch((err) => {
  console.error(err);
  status(`failed to load: ${err.message ?? err}`);
  if (loading) {
    loading.style.pointerEvents = 'auto';
    const back = document.createElement('a');
    back.href = '/';
    back.textContent = 'back to missions';
    back.style.cssText = 'color:#ffc98a;font-size:13px;margin-top:8px;';
    loading.appendChild(back);
  }
});
