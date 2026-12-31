/** What the Workers page shows about each server. */

export type Limits = {
  cpus: number
  memoryMB: number
  seconds: number
  // Space for copies of files that are too large to send with each job.
  filesGB: number
}
export type Worker = {
  id: number
  name: string
  state:
    | 'waiting'
    | 'expired'
    | 'setup'
    | 'stopped'
    | 'failed'
    | 'offline'
    | 'paused'
    | 'busy'
    | 'ready'
  managed: boolean
  busy: boolean
  code: boolean
  builtin: boolean
  seen: string | null
  lastJob: string | null
  step?: string
  failed?: boolean
  expires?: string | null
  connection?: 'network' | 'ssh'
  host?: string
  limits?: Limits
  machine?: { engine: string; arch: string; cpus: number; memoryMB: number } | null
  update?: string
  command?: string
}
export type Fleet = {
  workers: Worker[]
  lab: string | null
  fixed: boolean
  ssh: boolean
  labs: { id: string; name: string }[]
  added?: number
  setupCommand?: string
}

export const loopback = (host: string) => /^(localhost|127\.0\.0\.1|\[::1\])$/.test(host)

export const stateLabel = (w: Worker) =>
  ({
    waiting: 'Waiting for the setup command',
    expired: 'Setup code expired',
    setup: 'Setting up',
    stopped: 'Setup stopped',
    failed: 'Setup failed',
    offline: w.seen || !w.managed ? 'Not connected' : 'Starting',
    paused: w.busy ? 'Pausing after this job' : 'Paused',
    busy: 'Running a job',
    ready: 'Ready',
  })[w.state]

export const settingUp = (w: Worker) =>
  w.state === 'waiting' || w.state === 'setup' || !!w.step

const gigabytes = (mb: number) => {
  const value = mb / 1024
  return `${value >= 10 ? Math.round(value) : Math.round(value * 10) / 10} GB`
}

export function runsLabel(w: Worker) {
  const parts = [w.code && 'generated programs', w.builtin && 'built-in lab analyses'].filter(Boolean)
  return parts.length ? 'Runs ' + parts.join(' and ') : 'Reports its programs when it connects'
}

export function machineLabel(w: Worker) {
  const m = w.machine
  if (!m) return ''
  const engine = m.engine === 'podman' ? 'Podman' : 'Docker'
  return `${m.cpus} CPUs · ${gigabytes(m.memoryMB)} memory · ${m.arch} · ${engine}`
}

export function limitsLabel(l: Limits) {
  const cpus = l.cpus === 1 ? '1 CPU' : `${l.cpus} CPUs`
  return `Each program gets up to ${cpus}, ${gigabytes(l.memoryMB)} and ${Math.round(l.seconds / 60)} min` +
    (l.filesGB ? ` · keeps up to ${l.filesGB.toLocaleString('en-US')} GB of files` : ' · keeps no files')
}

/** What to do next, in the words an administrator needs at that moment. */
export function advice(w: Worker, port = '8430') {
  const local = w.connection === 'ssh'
  const place = local ? 'on the computer that runs Solvio' : 'on the worker'
  if (w.state === 'waiting') return `Run the setup command ${place}. The code works once.`
  if (w.state === 'expired') return 'The code was not used in time. Get a new setup command.'
  if (w.state === 'stopped')
    return `The setup went silent. Run this ${place} to continue where it stopped.`
  if (w.state === 'failed')
    return `Fix the problem above, then run this ${place} to continue where it stopped.`
  if (w.state === 'offline' && w.seen)
    return local
      ? `Connect it with: uv run manage.py connect_worker${port === '8430' ? '' : ' --port ' + port}`
      : 'Check that the server is on and can reach Solvio.'
  if (w.update) return `${w.update} Run this ${place}. The worker finishes its current job first.`
  return ''
}

export function limitsFrom(form: FormData): Limits {
  const number = (name: string) => Number(form.get(name))
  return {
    cpus: number('cpus'),
    memoryMB: Math.round(number('memory') * 1024),
    seconds: Math.round(number('minutes') * 60),
    filesGB: number('files'),
  }
}
