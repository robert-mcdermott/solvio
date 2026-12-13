import { useEffect, useLayoutEffect, useState } from 'react'
import { Check, Monitor, Moon, Sun, Settings2 } from 'lucide-react'
import { Mark } from './Art'
import './appearance.css'

const palettes = {
  teal: ['Solvio teal', '#087970', '#65dbc7'],
  blue: ['Cobalt', '#2457b7', '#91bcff'],
  violet: ['Violet', '#7040b2', '#cea6ff'],
  rust: ['Copper', '#a3441d', '#ffb58b'],
} as const
type Palette = keyof typeof palettes
export type Branding = {
  name?: string
  palette?: Palette
  light?: string
  dark?: string
  lightLogo?: boolean
  darkLogo?: boolean
  revision?: number
}
const modes = { system: Monitor, light: Sun, dark: Moon }
type Preference = { mode: keyof typeof modes; palette: Palette | 'default' }
const storageKey = 'solvio.appearance.v1'
const defaults: Preference = { mode: 'system', palette: 'default' }
function stored(): Preference {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey) || 'null')
    if (
      value &&
      Object.hasOwn(modes, value.mode) &&
      (value.palette === 'default' || Object.hasOwn(palettes, value.palette))
    )
      return value
  } catch {
    /* A private browser may restrict storage. */
  }
  return defaults
}

function accent(brand: Branding | undefined, palette: Preference['palette'], night: boolean) {
  const fallback =
    palettes[palette === 'default' ? brand?.palette || 'teal' : palette][night ? 2 : 1]
  if (palette !== 'default') return fallback
  return (night ? brand?.dark : brand?.light) || fallback
}

export function useAppearance(brand?: Branding) {
  const [preference, set] = useState(stored)
  const [systemDark, detect] = useState(() => matchMedia('(prefers-color-scheme: dark)').matches)
  const [temporary, warn] = useState(false)
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)')
    const changed = () => detect(media.matches)
    const storage = (event: StorageEvent) => {
      if (!event.key || event.key === storageKey) set(stored())
    }
    media.addEventListener('change', changed)
    window.addEventListener('storage', storage)
    return () => {
      media.removeEventListener('change', changed)
      window.removeEventListener('storage', storage)
    }
  }, [])
  function choose(next: Preference) {
    set(next)
    try {
      localStorage.setItem(storageKey, JSON.stringify(next))
      warn(false)
    } catch {
      warn(true)
    }
  }
  const night = preference.mode === 'dark' || (preference.mode === 'system' && systemDark)
  const color = accent(brand, preference.palette, night)
  useLayoutEffect(() => {
    const root = document.documentElement
    root.dataset.mode = night ? 'dark' : 'light'
    root.style.setProperty('--accent', color)
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', night ? '#101722' : '#ffffff')
    document.title = brand?.name ? brand.name + ' · Solvio' : 'Solvio · Biomedical research'
  }, [color, night, brand?.name])
  return { preference, choose, night, color, temporary, brand }
}

type Settings = ReturnType<typeof useAppearance>

export function Brand({
  brand,
  night,
  small = false,
}: {
  brand?: Branding
  night: boolean
  small?: boolean
}) {
  const name = brand?.name || 'Solvio'
  const logo = brand?.lightLogo || brand?.darkLogo
  if (logo) {
    const version = (night && brand.darkLogo) || !brand.lightLogo ? 'dark' : 'light'
    return (
      <img
        className="org-logo"
        alt={name}
        src={'/api/branding/' + version + '.png?v=' + brand.revision}
      />
    )
  }
  return (
    <>
      <Mark size={small ? 24 : 35} />
      <span className={brand?.name ? 'org-name' : undefined}>{name}</span>
    </>
  )
}

export function Appearance({ settings, canBrand }: { settings: Settings; canBrand?: boolean }) {
  const { preference, choose, temporary, night, brand } = settings
  const custom = !!(brand?.dark || brand?.light)
  const choices: Preference['palette'][] = ['default', ...(Object.keys(palettes) as Palette[])]
  return (
    <div className="appearance">
      <h3>Display mode</h3>
      <div className="mode-choices" role="group" aria-label="Display mode">
        {(Object.keys(modes) as Preference['mode'][]).map((mode) => {
          const Icon = modes[mode]
          return (
            <button
              key={mode}
              aria-pressed={mode === preference.mode}
              onClick={() => choose({ ...preference, mode })}
            >
              <Icon size={17} />
              {mode[0].toUpperCase() + mode.slice(1)}
            </button>
          )
        })}
      </div>
      <h3>Color palette</h3>
      <div className="palette-choices" role="group" aria-label="Color palette">
        {choices.map((key) => {
          const name =
            key === 'default'
              ? 'Default · ' +
                (custom ? brand?.name || 'Organization' : palettes[brand?.palette || 'teal'][0])
              : palettes[key][0]
          return (
            <button
              key={key}
              aria-pressed={key === preference.palette}
              onClick={() => choose({ ...preference, palette: key })}
            >
              <span className="color-pair" aria-hidden="true">
                <i style={{ backgroundColor: accent(brand, key, night) }} />
                <i style={{ backgroundColor: accent(brand, key, !night) }} />
              </span>
              {name}
              {key === preference.palette && <Check size={16} />}
            </button>
          )
        })}
      </div>
      <p>
        {temporary
          ? 'Storage is unavailable. These settings last until you reload.'
          : 'Saved in this browser. Figures and printable briefs keep their publication colors.'}
      </p>
      {canBrand && (
        <a href="/admin/solvio/branding/1/change/" target="_blank" rel="noreferrer">
          <Settings2 size={17} />
          Organization branding
        </a>
      )}
    </div>
  )
}
