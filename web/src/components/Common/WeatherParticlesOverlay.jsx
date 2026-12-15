import { useEffect, useMemo, useState } from 'react';
import { useMediaQuery } from '../../hooks/useMediaQuery';
import { resolveWeatherParticleKind } from '../../utils/calendarFormat';

const PARTICLE_COUNTS = Object.freeze({
  rain: 22,
  heavy_rain: 34,
  snow: 20,
  blizzard: 30,
  sakura: 14,
  leaves: 12,
  ash: 16,
  sparks: 14,
  mist: 4,
});

const getPrefersReducedMotion = () => {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false;
  }
  return Boolean(window.matchMedia('(prefers-reduced-motion: reduce)')?.matches);
};

const WeatherParticlesOverlay = ({ session = null, enabled = true }) => {
  const [reducedMotion, setReducedMotion] = useState(getPrefersReducedMotion);
  const isConstrainedViewport = useMediaQuery('(max-width: 1279px), (hover: none) and (pointer: coarse)');

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return undefined;
    }
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (!mq) return undefined;
    const sync = () => setReducedMotion(Boolean(mq.matches));
    sync();
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', sync);
      return () => mq.removeEventListener('change', sync);
    }
    if (typeof mq.addListener === 'function') {
      mq.addListener(sync);
      return () => mq.removeListener(sync);
    }
    return undefined;
  }, []);

  const kind = useMemo(
    () => resolveWeatherParticleKind(session, { weatherAmbientParticles: enabled }),
    [session, enabled]
  );

  const isIndoor = Boolean(session?.weather?.is_indoor || session?.weather?.active?.is_indoor);

  const particles = useMemo(() => {
    const baseCount = PARTICLE_COUNTS[kind] || 0;
    if (!baseCount) return [];
    const count = isConstrainedViewport
      ? Math.max(kind === 'mist' ? 2 : 6, Math.round(baseCount * 0.5))
      : baseCount;
    return Array.from({ length: count }, (_, idx) => {
      const leftPct = Math.round(((idx * 37 + 13) % 98) + 1);
      const delaySec = -((idx * 0.43) % 4.8).toFixed(2);
      const durationBase =
        kind === 'heavy_rain' || kind === 'blizzard'
          ? 0.9
          : kind === 'rain'
            ? 1.25
            : kind === 'mist'
              ? 14
              : 6.2;
      const durationSec = (durationBase + ((idx * 17) % 10) * (kind === 'mist' ? 0.6 : 0.25)).toFixed(2);
      return {
        id: `${kind}-${idx}`,
        style: {
          '--hk-wp-left': `${leftPct}%`,
          '--hk-wp-delay': `${delaySec}s`,
          '--hk-wp-duration': `${durationSec}s`,
          '--hk-wp-drift': `${((idx % 5) - 2) * 14}px`,
        },
      };
    });
  }, [kind, isConstrainedViewport]);

  if (!enabled || reducedMotion || !kind || kind === 'none' || particles.length === 0) {
    return null;
  }

  return (
    <div
      aria-hidden="true"
      data-testid="weather-particles-overlay"
      data-particle-kind={kind}
      data-indoor={isIndoor ? 'true' : 'false'}
      className={`hk-weather-particles hk-weather-kind-${kind} absolute inset-0 pointer-events-none select-none overflow-hidden transition-opacity duration-700 ${
        isIndoor ? 'opacity-25' : 'opacity-75'
      }`}
    >
      {particles.map((p) => (
        <span
          key={p.id}
          className={`hk-weather-particle hk-weather-particle-${kind}`}
          style={p.style}
        />
      ))}
    </div>
  );
};

export default WeatherParticlesOverlay;
