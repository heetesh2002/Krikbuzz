const CONFIGS = {
  banner: [
    { x: 6, s: 5, d: 7.5, delay: -1.2, o: 0.72, drift: 14 },
    { x: 14, s: 4, d: 9.0, delay: -4.1, o: 0.56, drift: -10 },
    { x: 23, s: 6, d: 8.2, delay: -2.4, o: 0.65, drift: 12 },
    { x: 32, s: 3.5, d: 10.2, delay: -6.0, o: 0.5, drift: -8 },
    { x: 43, s: 5.5, d: 7.8, delay: -3.2, o: 0.68, drift: 16 },
    { x: 54, s: 4, d: 9.5, delay: -5.4, o: 0.58, drift: -12 },
    { x: 65, s: 6, d: 8.4, delay: -0.9, o: 0.7, drift: 10 },
    { x: 76, s: 4.5, d: 9.8, delay: -4.8, o: 0.54, drift: -14 },
    { x: 86, s: 5.5, d: 7.6, delay: -2.1, o: 0.7, drift: 11 },
    { x: 94, s: 4, d: 8.9, delay: -6.7, o: 0.6, drift: -9 },
  ],
  hero: [
    { x: 8, s: 5, d: 9.5, delay: -2.0, o: 0.58, drift: 18 },
    { x: 19, s: 3.5, d: 12.0, delay: -5.5, o: 0.44, drift: -14 },
    { x: 29, s: 6, d: 10.4, delay: -3.1, o: 0.52, drift: 16 },
    { x: 41, s: 4, d: 11.6, delay: -7.4, o: 0.45, drift: -12 },
    { x: 52, s: 5.5, d: 9.8, delay: -1.4, o: 0.55, drift: 15 },
    { x: 63, s: 3.5, d: 12.8, delay: -8.2, o: 0.4, drift: -16 },
    { x: 74, s: 6.5, d: 10.1, delay: -4.3, o: 0.62, drift: 14 },
    { x: 84, s: 4.5, d: 11.2, delay: -6.1, o: 0.5, drift: -11 },
    { x: 93, s: 5, d: 9.4, delay: -2.8, o: 0.58, drift: 12 },
  ],
  page: [
    { x: 4, s: 5, d: 14, delay: -3, o: 0.5, drift: 24 },
    { x: 12, s: 4, d: 17, delay: -9, o: 0.4, drift: -20 },
    { x: 21, s: 6, d: 15, delay: -5, o: 0.55, drift: 22 },
    { x: 31, s: 4, d: 18, delay: -12, o: 0.38, drift: -18 },
    { x: 42, s: 5.5, d: 13.5, delay: -2, o: 0.52, drift: 26 },
    { x: 53, s: 4, d: 16.5, delay: -7, o: 0.42, drift: -22 },
    { x: 64, s: 6, d: 14.8, delay: -10, o: 0.54, drift: 20 },
    { x: 74, s: 4.5, d: 17.5, delay: -4, o: 0.44, drift: -24 },
    { x: 85, s: 5.5, d: 13.8, delay: -8, o: 0.52, drift: 18 },
    { x: 94, s: 4.5, d: 16, delay: -11, o: 0.45, drift: -16 },
  ],
}

/** Decorative winter snowfall overlay; non-interactive and hidden from assistive tech. */
export default function Snowfall({ variant = 'banner' }) {
  const flakes = CONFIGS[variant] || CONFIGS.banner
  return (
    <div className={`snowfall snow-${variant}`} aria-hidden="true">
      {flakes.map((f, i) => (
        <span
          key={i}
          className="flake"
          style={{
            '--x': `${f.x}%`,
            '--s': `${f.s}px`,
            '--d': `${f.d}s`,
            '--delay': `${f.delay}s`,
            '--o': f.o,
            '--drift': `${f.drift}px`,
          }}
        />
      ))}
    </div>
  )
}
