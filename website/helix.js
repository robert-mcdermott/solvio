// Project two sampled ribbons along a gently curving axis, painting far points first.
const canvas = document.querySelector('#helix')
const ctx = canvas.getContext('2d')
ctx.scale(2, 2)
let seed = 8736
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
const points = []
for (let i = 0; i < 445; i++) {
  const t = i / 444
  const u = t * 1040 - 520
  const a = u / 77 + 0.25
  const r = 112 + 19 * Math.cos(u / 122)
  const cx = 430 + u * 0.88
  const cy = 327 - u * 0.52 + Math.sin(u / 129) * 40
  const fade = Math.min(1, Math.pow(Math.sin(Math.PI * t), 1.7) * 2.25)
  function dot(angle, radius, size, opacity, strand, scatter = 0) {
    const v = radius * Math.sin(angle)
    const z = (Math.cos(angle) * radius) / 130
    const x = cx + v * 0.38 + (random() - 0.5) * scatter
    const y = cy + v * 0.94 + (random() - 0.5) * scatter
    const ink = strand ? (z > 0.38 ? '#057467' : '#21a592') : z > 0.38 ? '#063d53' : '#13738c'
    const edge = Math.max(0, Math.min(1, x / 110, (850 - x) / 72, y / 50, (630 - y) / 78))
    points.push({
      x,
      y,
      z,
      size: size * (1 + z * 0.28),
      ink,
      alpha: opacity * edge * fade * (0.76 + 0.24 * z),
    })
  }
  for (let strand = 0; strand < 2; strand++) {
    const phase = a + strand * Math.PI
    for (let k = -6; k <= 6; k++) {
      dot(phase + k * 0.04, r + k * 2, 1.23 + random() * 0.56, 0.95, strand, 1.1)
    }
    for (let n = 0; n < 9; n++) {
      dot(
        phase + random() * 0.55 - 0.275,
        r + random() * 35 - 17,
        0.4 + random() * 1.6,
        0.2 + random() * 0.47,
        strand,
        random() * 158,
      )
    }
    if (i % 9 === 0) {
      for (let j = 0; j < 20; j++) dot(phase, r * (j / 20), 1.25, 0.7, strand)
    }
  }
}
for (const p of points.sort((a, b) => a.z - b.z)) {
  ctx.fillStyle = p.ink
  ctx.globalAlpha = p.alpha
  ctx.beginPath()
  ctx.arc(p.x, p.y, p.size, 0, 2 * Math.PI)
  ctx.fill()
}
