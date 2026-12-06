export const MOBILE_BREAKPOINT = 768;
export const MAX_INTERACTIVE_PARTICLES = 72;

const MARGIN = 28;

export const HYBRID_AMBIENT_COUNTS = {
  halloween: { desktop: 22, mobile: 11 },
  cny: { desktop: 24, mobile: 12 },
};

const HALLOWEEN_WISP_COLORS = [
  [249, 115, 22],
  [168, 85, 247],
  [244, 232, 255],
];

const CNY_SPARK_COLORS = [
  [255, 214, 92],
  [255, 243, 176],
  [249, 115, 22],
  [239, 68, 68],
];

export const getReadingBandOpacity = (x, width) => {
  if (width < MOBILE_BREAKPOINT) return 0.82;
  const dist = Math.min(1, Math.abs(x - width * 0.5) / (width * 0.34));
  const smooth = dist * dist * (3 - 2 * dist);
  return 0.42 + 0.58 * smooth;
};

const pickEdgeX = (width) => {
  const isMobile = width < MOBILE_BREAKPOINT;
  if (isMobile) {
    return Math.random() < 0.5
      ? (0.02 + Math.random() * 0.16) * width
      : (0.82 + Math.random() * 0.16) * width;
  }
  return Math.random() < 0.5
    ? (0.02 + Math.random() * 0.24) * width
    : (0.74 + Math.random() * 0.24) * width;
};

export const createHybridAmbientParticle = (variant, width, height, staggered = false) => {
  if (variant === 'halloween') {
    const isBat = Math.random() < 0.26;
    if (isBat) {
      const fromLeft = Math.random() < 0.5;
      return {
        kind: 'bat',
        x: staggered ? Math.random() * width : (fromLeft ? -MARGIN : width + MARGIN),
        y: (0.08 + Math.random() * 0.56) * height,
        vx: (fromLeft ? 1 : -1) * (34 + Math.random() * 28),
        vy: (Math.random() - 0.5) * 8,
        bobAmp: 8 + Math.random() * 10,
        bobFreq: 1.3 + Math.random() * 0.9,
        phase: Math.random() * Math.PI * 2,
        wingPhase: Math.random() * Math.PI * 2,
        wingSpeed: 9 + Math.random() * 4,
        size: 7 + Math.random() * 4.5,
        alpha: 0.44 + Math.random() * 0.26,
      };
    }

    return {
      kind: 'wisp',
      x: Math.random() < 0.72 ? pickEdgeX(width) : Math.random() * width,
      y: staggered ? Math.random() * (height + MARGIN) : height + Math.random() * MARGIN,
      vx: (Math.random() - 0.5) * 10,
      vy: -(14 + Math.random() * 20),
      swayAmp: 8 + Math.random() * 14,
      swayFreq: 0.6 + Math.random() * 0.8,
      phase: Math.random() * Math.PI * 2,
      radius: 2.2 + Math.random() * 3.4,
      alpha: 0.34 + Math.random() * 0.34,
      color: HALLOWEEN_WISP_COLORS[Math.floor(Math.random() * HALLOWEEN_WISP_COLORS.length)],
    };
  }

  const isLantern = Math.random() < 0.34;
  if (isLantern) {
    return {
      kind: 'lantern',
      x: pickEdgeX(width),
      y: staggered ? Math.random() * (height + MARGIN) : height + Math.random() * MARGIN * 1.4,
      vx: (Math.random() - 0.5) * 7,
      vy: -(18 + Math.random() * 16),
      swayAmp: 6 + Math.random() * 10,
      swayFreq: 0.5 + Math.random() * 0.55,
      phase: Math.random() * Math.PI * 2,
      tilt: (Math.random() - 0.5) * 0.14,
      scale: 0.72 + Math.random() * 0.5,
      alpha: 0.54 + Math.random() * 0.28,
    };
  }

  return {
    kind: 'goldDust',
    x: Math.random() * width,
    y: staggered ? Math.random() * (height + MARGIN) : height + Math.random() * MARGIN,
    vx: (Math.random() - 0.5) * 12,
    vy: -(12 + Math.random() * 18),
    swayAmp: 6 + Math.random() * 10,
    swayFreq: 0.8 + Math.random() * 0.9,
    phase: Math.random() * Math.PI * 2,
    radius: 1.4 + Math.random() * 2.2,
    alpha: 0.38 + Math.random() * 0.42,
    twinkleSpeed: 2.4 + Math.random() * 2.4,
  };
};

export const createPointerMoveParticles = (variant, x, y) => {
  if (variant === 'halloween') {
    const particles = [];
    const count = 2;
    for (let i = 0; i < count; i += 1) {
      const color = HALLOWEEN_WISP_COLORS[Math.floor(Math.random() * HALLOWEEN_WISP_COLORS.length)];
      particles.push({
        kind: 'spectralTrail',
        x: x + (Math.random() - 0.5) * 8,
        y: y + (Math.random() - 0.5) * 8,
        vx: (Math.random() - 0.5) * 26,
        vy: -(18 + Math.random() * 26),
        drag: 1.6,
        gravity: -8,
        age: 0,
        life: 0.48 + Math.random() * 0.28,
        radius: 2.6 + Math.random() * 2.4,
        alpha: 0.48 + Math.random() * 0.2,
        color,
      });
    }
    return particles;
  }

  const particles = [];
  for (let i = 0; i < 2; i += 1) {
    const angle = Math.random() * Math.PI * 2;
    const speed = 16 + Math.random() * 28;
    particles.push({
      kind: 'spark',
      x: x + (Math.random() - 0.5) * 6,
      y: y + (Math.random() - 0.5) * 6,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed - 12,
      drag: 2.2,
      gravity: 70,
      age: 0,
      life: 0.38 + Math.random() * 0.24,
      radius: 1.5 + Math.random() * 1.4,
      alpha: 0.72 + Math.random() * 0.24,
      color: CNY_SPARK_COLORS[i === 0 ? 0 : Math.floor(Math.random() * 3)],
    });
  }
  return particles;
};

export const createPointerDownParticles = (variant, x, y) => {
  const particles = [];
  if (variant === 'halloween') {
    particles.push({
      kind: 'ring',
      x,
      y,
      age: 0,
      life: 0.52,
      maxRadius: 34,
      color: [168, 85, 247],
      alpha: 0.48,
    });
    for (let i = 0; i < 8; i += 1) {
      const angle = (Math.PI * 2 * i) / 8 + (Math.random() - 0.5) * 0.35;
      const speed = 28 + Math.random() * 36;
      particles.push({
        kind: 'spectralTrail',
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 14,
        drag: 2.4,
        gravity: -18,
        age: 0,
        life: 0.55 + Math.random() * 0.3,
        radius: 3 + Math.random() * 2.8,
        alpha: 0.56,
        color: HALLOWEEN_WISP_COLORS[i % HALLOWEEN_WISP_COLORS.length],
      });
    }
    return particles;
  }

  particles.push({
    kind: 'ring',
    x,
    y,
    age: 0,
    life: 0.36,
    maxRadius: 38,
    color: [255, 224, 118],
    alpha: 0.55,
  });
  for (let i = 0; i < 14; i += 1) {
    const angle = (Math.PI * 2 * i) / 14 + (Math.random() - 0.5) * 0.25;
    const speed = 75 + Math.random() * 95;
    particles.push({
      kind: 'spark',
      x,
      y,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed - 20,
      drag: 2.8,
      gravity: 130,
      age: 0,
      life: 0.45 + Math.random() * 0.32,
      radius: 1.8 + Math.random() * 1.6,
      alpha: 0.9,
      color: CNY_SPARK_COLORS[i % CNY_SPARK_COLORS.length],
    });
  }
  return particles;
};

const drawBat = (ctx, p, alpha) => {
  const flap = Math.sin(p.wingPhase) * 0.45;
  const s = p.size;
  const dir = p.vx >= 0 ? 1 : -1;

  ctx.save();
  ctx.translate(p.x, p.y);
  ctx.scale(dir, 1);

  ctx.fillStyle = `rgba(18, 12, 30, ${(alpha * 0.85).toFixed(3)})`;
  ctx.strokeStyle = `rgba(192, 132, 252, ${(alpha * 0.65).toFixed(3)})`;
  ctx.lineWidth = 1;

  ctx.beginPath();
  ctx.moveTo(0, -s * 0.22);
  ctx.quadraticCurveTo(-s * 0.65, -s * (0.95 - flap), -s * 1.35, -s * (0.1 - flap * 0.8));
  ctx.quadraticCurveTo(-s * 0.75, s * 0.2, -s * 0.35, s * 0.18);
  ctx.lineTo(0, s * 0.38);
  ctx.lineTo(s * 0.35, s * 0.18);
  ctx.quadraticCurveTo(s * 0.75, s * 0.2, s * 1.35, -s * (0.1 - flap * 0.8));
  ctx.quadraticCurveTo(s * 0.65, -s * (0.95 - flap), 0, -s * 0.22);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = `rgba(249, 115, 22, ${(alpha * 0.9).toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(s * 0.16, -s * 0.08, 1, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
};

const drawSkyLantern = (ctx, p, alpha, elapsed) => {
  const w = 13 * p.scale;
  const h = 17 * p.scale;
  const pulse = 0.88 + 0.12 * Math.sin(elapsed * 2.6 + p.phase);

  ctx.save();
  ctx.translate(p.x, p.y);
  ctx.rotate(p.tilt + Math.sin(elapsed * p.swayFreq + p.phase) * 0.05);

  const halo = ctx.createRadialGradient(0, 2, 1, 0, 2, h * 1.15);
  halo.addColorStop(0, `rgba(255, 224, 130, ${(alpha * 0.28 * pulse).toFixed(3)})`);
  halo.addColorStop(1, 'rgba(255, 140, 40, 0)');
  ctx.fillStyle = halo;
  ctx.beginPath();
  ctx.arc(0, 2, h * 1.15, 0, Math.PI * 2);
  ctx.fill();

  const bodyGrad = ctx.createLinearGradient(0, -h * 0.5, 0, h * 0.5);
  bodyGrad.addColorStop(0, `rgba(214, 52, 34, ${(alpha * 0.82).toFixed(3)})`);
  bodyGrad.addColorStop(0.65, `rgba(245, 138, 42, ${(alpha * 0.86).toFixed(3)})`);
  bodyGrad.addColorStop(1, `rgba(255, 226, 132, ${(alpha * 0.92).toFixed(3)})`);

  ctx.fillStyle = bodyGrad;
  ctx.strokeStyle = `rgba(255, 232, 160, ${(alpha * 0.68).toFixed(3)})`;
  ctx.lineWidth = 0.9;
  ctx.beginPath();
  ctx.moveTo(-w * 0.42, -h * 0.5);
  ctx.lineTo(w * 0.42, -h * 0.5);
  ctx.quadraticCurveTo(w * 0.58, -h * 0.05, w * 0.34, h * 0.5);
  ctx.lineTo(-w * 0.34, h * 0.5);
  ctx.quadraticCurveTo(-w * 0.58, -h * 0.05, -w * 0.42, -h * 0.5);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = `rgba(255, 248, 210, ${(alpha * 0.95 * pulse).toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(0, h * 0.42, 1.8 * p.scale, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
};

const drawSoftOrb = (ctx, x, y, radius, rgb, alpha) => {
  const [r, g, b] = rgb;
  ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${(alpha * 0.24).toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(x, y, radius * 2.2, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${(alpha * 0.88).toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.fill();
};

export const tickHybridThemeEffects = ({
  ctx,
  variant,
  ambientParticles,
  interactiveParticles,
  width,
  height,
  dt,
  elapsed,
}) => {
  for (const p of ambientParticles) {
    if (p.kind === 'bat') {
      p.x += p.vx * dt;
      p.y += (p.vy + Math.cos(elapsed * p.bobFreq + p.phase) * p.bobAmp) * dt;
      p.wingPhase += p.wingSpeed * dt;

      if (p.vx > 0 && p.x > width + MARGIN * 1.5) {
        p.x = -MARGIN;
        p.y = (0.08 + Math.random() * 0.56) * height;
      } else if (p.vx < 0 && p.x < -MARGIN * 1.5) {
        p.x = width + MARGIN;
        p.y = (0.08 + Math.random() * 0.56) * height;
      }
      if (p.y < MARGIN) p.y = MARGIN;
      if (p.y > height * 0.78) p.y = height * 0.78;

      drawBat(ctx, p, p.alpha * getReadingBandOpacity(p.x, width));
      continue;
    }

    p.y += p.vy * dt;
    p.x += (p.vx + Math.sin(elapsed * p.swayFreq + p.phase) * p.swayAmp) * dt;

    if (p.y < -MARGIN) {
      p.y = height + MARGIN;
      p.x = p.kind === 'lantern' ? pickEdgeX(width) : Math.random() * width;
    }
    if (p.x > width + MARGIN) p.x = -MARGIN;
    if (p.x < -MARGIN) p.x = width + MARGIN;

    const bandAlpha = p.alpha * getReadingBandOpacity(p.x, width);
    if (p.kind === 'lantern') {
      drawSkyLantern(ctx, p, bandAlpha, elapsed);
    } else if (p.kind === 'goldDust') {
      const twinkle = 0.55 + 0.45 * Math.sin(elapsed * p.twinkleSpeed + p.phase);
      drawSoftOrb(ctx, p.x, p.y, p.radius, [255, 220, 108], bandAlpha * twinkle);
    } else {
      drawSoftOrb(ctx, p.x, p.y, p.radius, p.color, bandAlpha);
    }
  }

  for (let i = interactiveParticles.length - 1; i >= 0; i -= 1) {
    const p = interactiveParticles[i];
    p.age += dt;
    if (p.age >= p.life) {
      interactiveParticles.splice(i, 1);
      continue;
    }

    const lifeRatio = 1 - p.age / p.life;
    const easeFade = lifeRatio * lifeRatio;
    const [r, g, b] = p.color;

    if (p.kind === 'ring') {
      const progress = p.age / p.life;
      const radius = 5 + p.maxRadius * (1 - Math.pow(1 - progress, 2));
      ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${(p.alpha * lifeRatio).toFixed(3)})`;
      ctx.lineWidth = variant === 'cny' ? 1.6 : 1.4;
      ctx.beginPath();
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
      ctx.stroke();
      continue;
    }

    const prevX = p.x;
    const prevY = p.y;
    const damp = Math.max(0, 1 - p.drag * dt);
    p.vx = p.vx * damp;
    p.vy = p.vy * damp + p.gravity * dt;
    p.x += p.vx * dt;
    p.y += p.vy * dt;

    if (p.kind === 'spark') {
      ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${(p.alpha * easeFade * 0.85).toFixed(3)})`;
      ctx.lineWidth = Math.max(1, p.radius * 0.9);
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(prevX, prevY);
      ctx.lineTo(p.x, p.y);
      ctx.stroke();

      ctx.fillStyle = `rgba(255, 250, 224, ${(p.alpha * easeFade).toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.radius * (0.45 + 0.55 * lifeRatio), 0, Math.PI * 2);
      ctx.fill();
    } else {
      const rNow = p.radius * (0.7 + 0.65 * (1 - lifeRatio));
      drawSoftOrb(ctx, p.x, p.y, rNow, p.color, p.alpha * easeFade);
    }
  }
};
