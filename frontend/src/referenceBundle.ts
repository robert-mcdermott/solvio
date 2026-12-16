import { gunzipSync } from 'fflate'
import build37 from './references/GRCh37.bin?url'
import build38 from './references/GRCh38.bin?url'
import pathways from './references/pathways.bin?url'
import catalog from './references/manifest.json'

export { catalog }
const urls = { GRCh37: build37, GRCh38: build38, pathways }

// These are content-addressed assets on this installation. No user input
// (including gene names and variant coordinates) goes into an asset request.
export async function referenceText(key: keyof typeof urls) {
  const response = await fetch(urls[key], {
    mode: 'same-origin',
    redirect: 'error',
    credentials: 'omit',
  })
  if (!response.ok) throw Error('The installed reference is unavailable. Refresh the application.')
  const data = gunzipSync(new Uint8Array(await response.arrayBuffer()))
  if (!crypto.subtle) throw Error('Use HTTPS or localhost to verify installed reference files.')
  const digest = await crypto.subtle.digest('SHA-256', data)
  const hex = Array.from(new Uint8Array(digest), (v) => v.toString(16).padStart(2, '0')).join('')
  if (hex !== catalog[key].sha256)
    throw Error('Reference checksum mismatch. Check the application build.')
  return new TextDecoder('utf-8', { fatal: true }).decode(data)
}
