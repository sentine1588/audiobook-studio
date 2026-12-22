import { useId } from "react"

// A deterministic illustration for projects without cover art. No audio is sampled.
export function SoundArt({ seed = "" }: { seed?: string }) {
  const id = useId()
  const hash = Array.from(seed).reduce((n, c) => (31 * n + c.charCodeAt(0)) >>> 0, 0)
  const hue = seed ? hash % 360 : 215
  const phase = (hash % 16) / 4
  return <svg className="art" viewBox="0 0 560 300" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <defs>
      <linearGradient id={id} x2="1" y2=".3">
        <stop stopColor={`hsl(${hue - 38} 100% 75%)`} />
        <stop offset=".45" stopColor={`hsl(${hue + 16} 100% 72%)`} />
        <stop offset="1" stopColor={`hsl(${hue + 94} 95% 77%)`} />
      </linearGradient>
      <radialGradient id={id + "bg"}>
        <stop stopColor={`hsl(${hue + 29} 58% 28%)`} />
        <stop offset="1" stopColor={`hsl(${hue + 18} 38% 10%)`} />
      </radialGradient>
    </defs>
    <rect width="560" height="300" fill={`url(#${id}bg)`} />
    <g stroke={`url(#${id})`} fill="none">
      {Array.from({ length: 38 }, (_, i) => {
        const t = i / 37
        const lift = Math.sin(phase + t * 3.14) * 72
        return <path key={i} opacity={0.42 + 0.45 * t}
          d={`M -20 ${170 - 55 * t} C 100 ${240 - lift}, 136 ${-90 + 360 * t}, 255 ${175 - t * 52} S 420 ${385 - 475 * t + lift}, 580 ${75 + 82 * t}`} />
      })}
    </g>
    <g fill={`url(#${id})`}>
      {Array.from({ length: 89 }, (_, i) => {
        const envelope = Math.sin(i * Math.PI / 88) ** 3
        const h = 2 + envelope * (16 + 160 * Math.sin(i * .36 + phase) ** 2 * (.52 + .47 * Math.cos(i * 1.51)))
        return <rect key={i} x={58 + i * 5} y={150 - h / 2} width="2.5" height={h} rx="1.25" />
      })}
    </g>
  </svg>
}
