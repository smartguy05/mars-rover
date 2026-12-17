import type { BodyId } from '../mission/config';
import type { BodyModule } from './types';

/** Loads the body's code as a separate chunk, so a mission only downloads the world it is on. */
export async function loadBody(id: BodyId): Promise<BodyModule> {
  switch (id) {
    case 'mars':
      return (await import('./mars')).mars;
    case 'moon':
      return (await import('./moon')).moon;
    default:
      throw new Error(`body "${id}" is not available yet`);
  }
}
