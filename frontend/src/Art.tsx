import { useEffect, useRef } from 'react'

export function Mark({ size = 32 }: { size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      strokeLinecap="round"
      strokeWidth="4.6"
    >
      <path stroke="var(--accent)" d="M6 19C6 10 14 4 22 4c5 0 9 2 12 6M7 26C7 14 21 9 30 16" />
      <path
        stroke="var(--strong-accent)"
        d="M34 21C34 30 26 36 18 36c-5 0-9-2-12-6M33 14C33 26 19 31 10 24"
      />
    </svg>
  )
}

// Two helical ribbons sampled in 3D. Depth affects dot weight, hue and opacity.
export function Helix({ accent, night }: { accent: string; night: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const ctx = canvas.current!.getContext('2d')!
    ctx.setTransform(3, 0, 0, 3, 0, 0)
    ctx.clearRect(0, 0, 720, 150)
    const tau = 2 * Math.PI
    const fade = (x: number) => Math.pow(Math.max(0, Math.sin((Math.PI * x) / 720)), 1.35)
    let seed = 21
    function random() {
      seed = (seed * 16807) % 2147483647
      return seed / 2147483647
    }
    const points: number[][] = []
    function point(x: number, y: number, z: number, r: number, alpha: number, side: number) {
      points.push([x, y, z, r, alpha * fade(x), side])
    }
    for (let i = 0; i < 325; i++) {
      const x = 2.22 * i
      const u = x - 360
      const a = (u * tau) / 245 + 0.58
      const center = 75 + Math.sin(u / 90) * 7
      const radius = 44 + 5 * Math.cos(u / 72)
      for (let strand = 0; strand < 2; strand++) {
        const angle = a + Math.PI * strand
        for (let j = -5; j <= 5; j++) {
          const phase = angle + j * 0.066
          const z = Math.cos(phase)
          const y = center + (radius + j * 1.35) * Math.sin(phase)
          point(x, y, z, 0.77 + 0.21 * z + 0.18 * Math.cos(j * 0.55), 0.8 + 0.19 * z, strand)
        }
        if (i % 6 === 0) {
          const z = Math.cos(angle)
          for (let n = 0; n < 14; n++) {
            const f = (n + 1) / 15
            point(x, center + radius * f * Math.sin(angle), z * f, 0.77, 0.43 + 0.18 * z, strand)
          }
        }
        for (let n = 0; n < 4; n++) {
          const offset = (random() - 0.5) * 53
          point(
            x + random() * 8,
            center + (radius + offset) * Math.sin(angle + random() - 0.5),
            random(),
            random() * 0.95,
            0.07 + random() * 0.34,
            strand,
          )
        }
      }
    }
    for (const [x, y, z, r, alpha, side] of points.sort((a, b) => a[2] - b[2])) {
      ctx.fillStyle = side ? accent : night ? '#88bcff' : '#276f9b'
      ctx.globalAlpha = z > 0 ? alpha : alpha * 0.68
      ctx.beginPath()
      ctx.arc(x, y, r, 0, tau)
      ctx.fill()
    }
  }, [accent, night])
  return <canvas aria-hidden="true" className="helix" width="2160" height="450" ref={canvas} />
}
