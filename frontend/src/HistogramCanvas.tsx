import { useEffect, useRef, useState } from 'react'

export function HistogramCanvas({ png, description }: { png: Blob; description: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    setFailed(false)
    async function draw() {
      const image = await createImageBitmap(png)
      if (live) canvas.current?.getContext('2d')?.drawImage(image, 0, 0)
      image.close()
    }
    draw().catch(() => {
      if (live) setFailed(true)
    })
    return () => {
      live = false
    }
  }, [png])
  return failed ? (
    <p>Preview unavailable. Download the PNG to view the distribution.</p>
  ) : (
    <canvas ref={canvas} role="img" width="1800" height="900" aria-label={description} />
  )
}
