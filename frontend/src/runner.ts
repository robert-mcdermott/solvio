import type { Installed } from './bootstrap.ts'

export function generatedRunner(item: Installed, verifyR = false) {
  return !!item.generated && item.figure === 'none' && (!verifyR || !!item.r_version)
}

export type EngineProfile = { engine?: 'docker' | 'podman' }

export function engineName(profile?: EngineProfile) {
  if (!profile) return 'local runner'
  // Before engine selection, all saved profiles came from Podman.
  if (profile.engine === undefined || profile.engine === 'podman') return 'Podman'
  return profile.engine === 'docker' ? 'Docker' : 'unknown engine'
}
