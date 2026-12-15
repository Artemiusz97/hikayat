import { useEffect, useRef, useState } from 'react';
import {
  MAX_INTERACTIVE_PARTICLES,
  MOBILE_BREAKPOINT,
  HYBRID_AMBIENT_COUNTS,
  SAKURA_PALETTE,
  SAKURA_NIGHT_PALETTE,
  SAKURA_NIGHT_POLLEN_COLORS,
  getReadingBandOpacity,
  createHybridAmbientParticle,
  createPointerMoveParticles,
  createPointerDownParticles,
  traceFourPointStar,
  drawCrystalFlake,
  drawSakuraPetal,
  drawSoftOrb,
  tickInteractiveParticles,
  tickHybridThemeEffects,
} from './themeParticleEffects';

const MAX_DPR = 2;
const MARGIN = 18;

const DESKTOP_COUNTS = {
  snow: 46,
  sakura: 32,
  sakura_night: 32,
  midas: 14,
  royal_purple: 16,
  halloween: HYBRID_AMBIENT_COUNTS.halloween.desktop,
  cny: HYBRID_AMBIENT_COUNTS.cny.desktop,
};
const MOBILE_COUNTS = {
  snow: 22,
  sakura: 16,
  sakura_night: 16,
  midas: 7,
  royal_purple: 8,
  halloween: HYBRID_AMBIENT_COUNTS.halloween.mobile,
  cny: HYBRID_AMBIENT_COUNTS.cny.mobile,
};
const HYBRID_AMBIENT_VARIANTS = new Set(['halloween', 'cny']);
const INTERACTIVE_VARIANTS = new Set(['halloween', 'cny', 'sakura', 'sakura_night', 'royal_purple', 'snow']);

const getPrefersReducedMotion = () => {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false;
  }
  return Boolean(window.matchMedia('(prefers-reduced-motion: reduce)')?.matches);
};

const isConstrainedViewport = (w) =>
  w < 1280 ||
  (typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    Boolean(window.matchMedia('(hover: none) and (pointer: coarse)')?.matches));

const pickPerimeterPosition = (width, height) => {
  const isMobile = width < MOBILE_BREAKPOINT;
  const roll = Math.random();
  if (isMobile) {
    if (roll < 0.34) {
      return { x: (0.02 + Math.random() * 0.11) * width, y: (0.04 + Math.random() * 0.92) * height };
    }
    if (roll < 0.68) {
      return { x: (0.87 + Math.random() * 0.11) * width, y: (0.04 + Math.random() * 0.92) * height };
    }
    if (roll < 0.84) {
      return { x: (0.13 + Math.random() * 0.74) * width, y: (0.02 + Math.random() * 0.07) * height };
    }
    return { x: (0.13 + Math.random() * 0.74) * width, y: (0.91 + Math.random() * 0.07) * height };
  }
  if (roll < 0.34) {
    return { x: (0.02 + Math.random() * 0.22) * width, y: (0.05 + Math.random() * 0.90) * height };
  }
  if (roll < 0.68) {
    return { x: (0.76 + Math.random() * 0.22) * width, y: (0.05 + Math.random() * 0.90) * height };
  }
  if (roll < 0.84) {
    return { x: (0.24 + Math.random() * 0.52) * width, y: (0.02 + Math.random() * 0.09) * height };
  }
  return { x: (0.24 + Math.random() * 0.52) * width, y: (0.89 + Math.random() * 0.09) * height };
};

const createParticle = (variant, width, height, staggered = false) => {
  if (HYBRID_AMBIENT_VARIANTS.has(variant)) {
    return createHybridAmbientParticle(variant, width, height, staggered);
  }
  if (variant === 'midas' || variant === 'royal_purple') {
    const { x, y } = pickPerimeterPosition(width, height);
    const duration = 1.6 + Math.random() * 1.4;
    const age = staggered && Math.random() < 0.42
      ? Math.random() * duration
      : -(0.3 + Math.random() * 3.4);
    return {
      x,
      y,
      duration,
      age,
      radius: 7 + Math.random() * 8,
      alpha: 0.55 + Math.random() * 0.4,
      rot: Math.random() * Math.PI * 2,
      rotSpin: (Math.random() < 0.5 ? -1 : 1) * (0.2 + Math.random() * 0.18),
      tint: variant === 'royal_purple' && Math.random() < 0.35 ? 'amethyst' : 'gold',
    };
  }

  if (variant === 'sakura' || variant === 'sakura_night') {
    if (variant === 'sakura_night' && Math.random() < 0.16) {
      return {
        isPollen: true,
        x: Math.random() * (width + MARGIN * 2) - MARGIN,
        y: staggered ? Math.random() * (height + MARGIN * 2) - MARGIN : -MARGIN * Math.random(),
        radius: 1.4 + Math.random() * 1.4,
        vx: 6 + Math.random() * 14,
        vy: 10 + Math.random() * 16,
        swayAmp: 8 + Math.random() * 12,
        swayFreq: 0.65 + Math.random() * 0.7,
        phase: Math.random() * Math.PI * 2,
        alpha: 0.48 + Math.random() * 0.34,
        color: SAKURA_NIGHT_POLLEN_COLORS[Math.floor(Math.random() * SAKURA_NIGHT_POLLEN_COLORS.length)],
      };
    }
    const palette = variant === 'sakura_night' ? SAKURA_NIGHT_PALETTE : SAKURA_PALETTE;
    const length = 7.5 + Math.random() * 5.5;
    const petalWidth = 4.5 + Math.random() * 3.0;
    return {
      isPollen: false,
      x: Math.random() * (width + MARGIN * 2) - MARGIN,
      y: staggered ? Math.random() * (height + MARGIN * 2) - MARGIN : -MARGIN * Math.random(),
      length,
      petalWidth,
      vx: 12 + Math.random() * 22,
      vy: 16 + Math.random() * 22,
      swayAmp: 10 + Math.random() * 18,
      swayFreq: 0.55 + Math.random() * 0.7,
      phase: Math.random() * Math.PI * 2,
      rot: Math.random() * Math.PI * 2,
      vRot: (Math.random() - 0.5) * 1.1,
      flipPhase: Math.random() * Math.PI * 2,
      flipSpeed: 1.1 + Math.random() * 1.6,
      alpha: 0.54 + Math.random() * 0.34,
      color: palette[Math.floor(Math.random() * palette.length)],
    };
  }

  const isCrystal = Math.random() < 0.18;
  const radius = isCrystal ? 3.2 + Math.random() * 2.4 : 1.1 + Math.random() * 2.3;
  return {
    x: Math.random() * (width + MARGIN * 2) - MARGIN,
    y: staggered ? Math.random() * (height + MARGIN * 2) - MARGIN : -MARGIN * Math.random(),
    isCrystal,
    radius,
    vy: (isCrystal ? 18 : 20) + Math.random() * 28,
    vx: (Math.random() - 0.5) * 8,
    swayAmp: 6 + Math.random() * 14,
    swayFreq: 0.45 + Math.random() * 0.75,
    phase: Math.random() * Math.PI * 2,
    alpha: isCrystal ? 0.34 + Math.random() * 0.32 : 0.28 + Math.random() * 0.46,
    rot: Math.random() * Math.PI * 2,
    vRot: (Math.random() - 0.5) * 0.7,
  };
};

const drawDiamondGlint = (ctx, x, y, radius, rot, intensity, scale, tint = 'gold') => {
  const r = radius * scale;
  const isAmethyst = tint === 'amethyst';
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(rot);

  ctx.fillStyle = isAmethyst
    ? `rgba(196, 132, 255, ${(intensity * 0.24).toFixed(3)})`
    : `rgba(245, 197, 66, ${(intensity * 0.22).toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(0, 0, r * 0.68, 0, Math.PI * 2);
  ctx.fill();

  traceFourPointStar(ctx, r, r * 0.12);
  ctx.fillStyle = isAmethyst
    ? `rgba(246, 236, 255, ${(intensity * 0.94).toFixed(3)})`
    : `rgba(255, 251, 235, ${(intensity * 0.95).toFixed(3)})`;
  ctx.fill();

  ctx.save();
  ctx.rotate(Math.PI / 4);
  traceFourPointStar(ctx, r * 0.45, r * 0.08);
  ctx.fillStyle = isAmethyst
    ? `rgba(212, 168, 255, ${(intensity * 0.78).toFixed(3)})`
    : `rgba(255, 224, 125, ${(intensity * 0.78).toFixed(3)})`;
  ctx.fill();
  ctx.restore();

  ctx.fillStyle = `rgba(255, 255, 255, ${intensity.toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(0, 0, r * 0.13, 0, Math.PI * 2);
  ctx.fill();

  ctx.restore();
};

/** Foreground particle & ambient light overlay for special themes ('snow' | 'sakura' | 'sakura_night' | 'midas' | 'royal_purple' | 'halloween' | 'cny'). */
const ThemeParticlesOverlay = ({ variant = 'snow' }) => {
  const canvasRef = useRef(null);
  const [reducedMotion, setReducedMotion] = useState(getPrefersReducedMotion);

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

  useEffect(() => {
    if (reducedMotion || typeof window === 'undefined') return undefined;
    const canvas = canvasRef.current;
    if (!canvas || typeof canvas.getContext !== 'function') return undefined;

    let ctx = null;
    try {
      ctx = canvas.getContext('2d');
    } catch {
      ctx = null;
    }
    if (!ctx) return undefined;

    let width = Math.max(1, Math.round(window.innerWidth || 1280));
    let height = Math.max(1, Math.round(window.innerHeight || 720));
    let dpr = isConstrainedViewport(width) ? 1 : Math.min(window.devicePixelRatio || 1, MAX_DPR);
    let particles = [];
    let interactiveParticles = [];
    let rafId = null;
    let lastTime = 0;
    let elapsed = 0;
    const isHybridAmbient = HYBRID_AMBIENT_VARIANTS.has(variant);
    const isInteractive = INTERACTIVE_VARIANTS.has(variant);
    const lastPointer = { x: Number.NaN, y: Number.NaN, ts: 0 };

    const pushInteractiveParticles = (batch) => {
      if (!batch?.length) return;
      interactiveParticles.push(...batch);
      if (interactiveParticles.length > MAX_INTERACTIVE_PARTICLES) {
        interactiveParticles = interactiveParticles.slice(
          interactiveParticles.length - MAX_INTERACTIVE_PARTICLES,
        );
      }
    };

    const targetCount = (w) => {
      const mobile = w < MOBILE_BREAKPOINT;
      const map = mobile ? MOBILE_COUNTS : DESKTOP_COUNTS;
      return map[variant] ?? (mobile ? MOBILE_COUNTS.snow : DESKTOP_COUNTS.snow);
    };

    const syncDimensions = (seedInitial) => {
      const prevWidth = width;
      const prevHeight = height;
      const nextWidth = Math.max(1, Math.round(window.innerWidth || 1280));
      const nextHeight = Math.max(1, Math.round(window.innerHeight || 720));
      const nextDpr = isConstrainedViewport(nextWidth)
        ? 1
        : Math.min(window.devicePixelRatio || 1, MAX_DPR);

      if (!seedInitial && nextWidth === prevWidth && nextHeight === prevHeight && nextDpr === dpr) {
        return;
      }

      width = nextWidth;
      height = nextHeight;
      dpr = nextDpr;

      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      if (!seedInitial && prevWidth > 0 && prevHeight > 0) {
        const sx = width / prevWidth;
        const sy = height / prevHeight;
        const isPerimeter = variant === 'midas' || variant === 'royal_purple';
        for (const p of particles) {
          p.x = isPerimeter ? Math.max(2, Math.min(width - 2, p.x * sx)) : p.x * sx;
          p.y = isPerimeter ? Math.max(2, Math.min(height - 2, p.y * sy)) : p.y * sy;
        }
      }

      const desired = targetCount(width);
      if (particles.length < desired) {
        while (particles.length < desired) {
          particles.push(createParticle(variant, width, height, true));
        }
      } else if (particles.length > desired) {
        particles = particles.slice(0, desired);
      }
    };

    syncDimensions(true);

    const tick = (now) => {
      if (typeof document !== 'undefined' && document.hidden) {
        rafId = null;
        return;
      }

      const rawDt = lastTime ? (now - lastTime) / 1000 : 1 / 60;
      const dt = Math.max(0, Math.min(rawDt, 0.05));
      lastTime = now;
      elapsed += dt;

      ctx.clearRect(0, 0, width, height);

      if (isHybridAmbient) {
        tickHybridThemeEffects({
          ctx,
          variant,
          ambientParticles: particles,
          interactiveParticles,
          width,
          height,
          dt,
          elapsed,
        });
        rafId = window.requestAnimationFrame(tick);
        return;
      }

      if (variant === 'midas' || variant === 'royal_purple') {
        for (const p of particles) {
          p.age += dt;
          if (p.age >= p.duration) {
            const nextPos = pickPerimeterPosition(width, height);
            p.x = nextPos.x;
            p.y = nextPos.y;
            p.duration = 1.6 + Math.random() * 1.4;
            p.age = -(0.5 + Math.random() * 3.4);
            p.radius = 7 + Math.random() * 8;
            p.rot = Math.random() * Math.PI * 2;
            p.tint = variant === 'royal_purple' && Math.random() < 0.35 ? 'amethyst' : 'gold';
            continue;
          }
          if (p.age <= 0) continue;

          const t = p.age / p.duration;
          const phase = Math.sin(t * Math.PI);
          const intensity = p.alpha * Math.pow(phase, 1.35);
          const scale = 0.45 + 0.65 * phase;
          const currentRot = p.rot + (t - 0.5) * p.rotSpin;
          drawDiamondGlint(ctx, p.x, p.y, p.radius, currentRot, intensity, scale, p.tint);
        }

        if (isInteractive && interactiveParticles.length > 0) {
          tickInteractiveParticles({ ctx, variant, interactiveParticles, dt });
        }

        rafId = window.requestAnimationFrame(tick);
        return;
      }

      const isSakuraVariant = variant === 'sakura' || variant === 'sakura_night';
      for (const p of particles) {
        p.y += p.vy * dt;
        p.x += (p.vx + Math.sin(elapsed * p.swayFreq + p.phase) * p.swayAmp) * dt;
        if (isSakuraVariant && !p.isPollen) {
          p.rot += p.vRot * dt;
          p.flipPhase += p.flipSpeed * dt;
        } else if (p.isCrystal) {
          p.rot += p.vRot * dt;
        }

        if (p.y > height + MARGIN) {
          p.y = -MARGIN;
          p.x = Math.random() * (width + MARGIN * 2) - MARGIN;
        }
        if (p.x > width + MARGIN) {
          p.x = -MARGIN;
        } else if (p.x < -MARGIN) {
          p.x = width + MARGIN;
        }

        const effectiveAlpha = p.alpha * getReadingBandOpacity(p.x, width);
        if (isSakuraVariant) {
          if (p.isPollen) {
            drawSoftOrb(ctx, p.x, p.y, p.radius, p.color, effectiveAlpha);
          } else {
            drawSakuraPetal(ctx, p, effectiveAlpha);
          }
        } else if (p.isCrystal) {
          drawCrystalFlake(ctx, p.x, p.y, p.radius, p.rot, effectiveAlpha);
        } else {
          ctx.fillStyle = `rgba(244, 250, 248, ${(effectiveAlpha * 0.24).toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.radius * 2.1, 0, Math.PI * 2);
          ctx.fill();

          ctx.fillStyle = `rgba(255, 255, 255, ${(effectiveAlpha * 0.9).toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      if (isInteractive && interactiveParticles.length > 0) {
        tickInteractiveParticles({ ctx, variant, interactiveParticles, dt });
      }

      rafId = window.requestAnimationFrame(tick);
    };

    const scheduleTick = () => {
      if (rafId !== null || (typeof document !== 'undefined' && document.hidden)) return;
      lastTime = 0;
      rafId = window.requestAnimationFrame(tick);
    };

    const onResize = () => syncDimensions(false);
    const onPointerMove = (e) => {
      if (e.pointerType === 'touch') return;
      if (!Number.isFinite(e.clientX) || !Number.isFinite(e.clientY)) return;
      const now = typeof performance !== 'undefined' ? performance.now() : Date.now();
      if (Number.isFinite(lastPointer.x)) {
        const dx = e.clientX - lastPointer.x;
        const dy = e.clientY - lastPointer.y;
        if (Math.hypot(dx, dy) < 12 || now - lastPointer.ts < 24) return;
      }
      lastPointer.x = e.clientX;
      lastPointer.y = e.clientY;
      lastPointer.ts = now;
      pushInteractiveParticles(createPointerMoveParticles(variant, e.clientX, e.clientY));
    };
    const onPointerDown = (e) => {
      if (!Number.isFinite(e.clientX) || !Number.isFinite(e.clientY)) return;
      pushInteractiveParticles(createPointerDownParticles(variant, e.clientX, e.clientY));
    };
    const onVisibilityChange = () => {
      if (typeof document !== 'undefined' && document.hidden) {
        if (rafId !== null) {
          window.cancelAnimationFrame(rafId);
          rafId = null;
        }
        interactiveParticles = [];
        lastTime = 0;
      } else {
        scheduleTick();
      }
    };

    window.addEventListener('resize', onResize);
    if (isInteractive) {
      window.addEventListener('pointermove', onPointerMove, { passive: true });
      window.addEventListener('pointerdown', onPointerDown, { passive: true });
    }
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', onVisibilityChange);
    }

    scheduleTick();

    return () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      window.removeEventListener('resize', onResize);
      if (isInteractive) {
        window.removeEventListener('pointermove', onPointerMove);
        window.removeEventListener('pointerdown', onPointerDown);
      }
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', onVisibilityChange);
      }
    };
  }, [reducedMotion, variant]);

  if (reducedMotion) return null;

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="fixed inset-0 z-30 pointer-events-none select-none"
    />
  );
};

export default ThemeParticlesOverlay;
