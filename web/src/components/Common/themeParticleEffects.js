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

export const SAKURA_PALETTE = [
  [245, 168, 198],
  [236, 134, 174],
  [252, 204, 222],
];

const SAKURA_TRAIL_PALETTE = [
  [232, 114, 160],
  [242, 148, 184],
  [216, 94, 144],
];

const SAKURA_POLLEN_COLORS = [
  [226, 108, 156],
  [244, 152, 188],
];

export const SAKURA_NIGHT_PALETTE = [
  [252, 186, 214],
  [242, 126, 178],
  [255, 218, 234],
];

const SAKURA_NIGHT_TRAIL_PALETTE = [
  [248, 152, 196],
  [255, 196, 222],
  [232, 118, 174],
];

export const SAKURA_NIGHT_POLLEN_COLORS = [
  [250, 220, 152],
  [255, 236, 182],
  [246, 156, 198],
];

const ROYAL_PURPLE_GLINT_COLORS = [
  [255, 224, 125],
  [255, 244, 196],
  [206, 154, 255],
  [182, 120, 248],
];

const ROYAL_PURPLE_DUST_COLORS = [
  [245, 197, 66],
  [255, 236, 168],
  [204, 148, 255],
];

const FROST_TRAIL_COLORS = [
  [224, 244, 255],
  [248, 252, 255],
  [196, 232, 252],
];

const STARLIGHT_COLORS = [
  [255, 232, 152],
  [255, 248, 224],
];

// Preserves 'frost' (Frost Crystal & Starlight) in code; set to 'frost' to reactivate.
export const CHRISTMAS_INTERACTIVE_PRESET = 'cozy';

const CHRISTMAS_FAIRY_COLORS = [
  [255, 214, 102],
  [244, 72, 88],
  [52, 211, 134],
  [255, 240, 184],
];

const CHRISTMAS_GOLD_STAR_COLORS = [
  [255, 215, 96],
  [255, 242, 186],
];

const pickRandom = (items) => items[Math.floor(Math.random() * items.length)];

export const traceFourPointStar = (ctx, arm, waist) => {
  ctx.beginPath();
  ctx.moveTo(0, -arm);
  ctx.lineTo(waist, -waist);
  ctx.lineTo(arm, 0);
  ctx.lineTo(waist, waist);
  ctx.lineTo(0, arm);
  ctx.lineTo(-waist, waist);
  ctx.lineTo(-arm, 0);
  ctx.lineTo(-waist, -waist);
  ctx.closePath();
};

export const drawCrystalFlake = (ctx, x, y, radius, rot, alpha, rgb = [248, 252, 250]) => {
  const [r, g, b] = rgb;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(rot);
  ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
  ctx.lineWidth = 1;
  ctx.lineCap = 'round';
  const arm = radius;
  const barbPos = arm * 0.58;
  const barbLen = arm * 0.34;
  ctx.beginPath();
  for (let i = 0; i < 3; i += 1) {
    const angle = (i * Math.PI) / 3;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    ctx.moveTo(-cos * arm, -sin * arm);
    ctx.lineTo(cos * arm, sin * arm);

    for (const sign of [-1, 1]) {
      const bx = cos * barbPos * sign;
      const by = sin * barbPos * sign;
      const leftAngle = angle + Math.PI / 4;
      const rightAngle = angle - Math.PI / 4;
      ctx.moveTo(bx, by);
      ctx.lineTo(bx - Math.cos(leftAngle) * barbLen * sign, by - Math.sin(leftAngle) * barbLen * sign);
      ctx.moveTo(bx, by);
      ctx.lineTo(bx - Math.cos(rightAngle) * barbLen * sign, by - Math.sin(rightAngle) * barbLen * sign);
    }
  }
  ctx.stroke();
  ctx.restore();
};

export const drawSakuraPetal = (ctx, p, effectiveAlpha) => {
  const [r, g, b] = p.color;
  const halfL = p.length * 0.5;
  const halfW = p.petalWidth * 0.5;

  ctx.save();
  ctx.translate(p.x, p.y);
  ctx.rotate(p.rot);
  ctx.scale(1, Math.cos(p.flipPhase));

  ctx.beginPath();
  ctx.moveTo(-halfL, 0);
  ctx.bezierCurveTo(-halfL * 0.35, -halfW * 1.05, halfL * 0.55, -halfW * 1.12, halfL, -halfW * 0.44);
  ctx.lineTo(halfL * 0.68, 0);
  ctx.lineTo(halfL, halfW * 0.44);
  ctx.bezierCurveTo(halfL * 0.55, halfW * 1.12, -halfL * 0.35, halfW * 1.05, -halfL, 0);
  ctx.closePath();

  ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${effectiveAlpha.toFixed(3)})`;
  ctx.fill();
  ctx.strokeStyle = `rgba(204, 96, 140, ${(effectiveAlpha * 0.45).toFixed(3)})`;
  ctx.lineWidth = 0.65;
  ctx.stroke();
  ctx.restore();
};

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

const makeTrailPetal = ({ x, y, vx, vy, drag, gravity, length, petalWidth, life, alpha, color }) => ({
  kind: 'trailPetal',
  x,
  y,
  vx,
  vy,
  drag,
  gravity,
  length,
  petalWidth,
  swayAmp: 12 + Math.random() * 12,
  swayFreq: 3.5 + Math.random() * 2.0,
  phase: Math.random() * Math.PI * 2,
  rot: Math.random() * Math.PI * 2,
  vRot: (Math.random() - 0.5) * 3.2,
  flipPhase: Math.random() * Math.PI * 2,
  flipSpeed: 3.2 + Math.random() * 2.6,
  age: 0,
  life,
  alpha,
  color: color ?? pickRandom(SAKURA_TRAIL_PALETTE),
});

const makeFrostFlake = ({ x, y, vx, vy, drag, gravity, radius, life, alpha }) => ({
  kind: 'frostFlake',
  x,
  y,
  vx,
  vy,
  drag,
  gravity,
  age: 0,
  life,
  radius,
  rot: Math.random() * Math.PI * 2,
  vRot: (Math.random() - 0.5) * 2.6,
  alpha,
  color: pickRandom(FROST_TRAIL_COLORS),
});

const makeStarGlint = ({ x, y, vx, vy, drag, gravity, radius, life, alpha, color }) => ({
  kind: 'starGlint',
  x,
  y,
  vx,
  vy,
  drag,
  gravity,
  age: 0,
  life,
  radius,
  rot: Math.random() * Math.PI * 2,
  vRot: (Math.random() - 0.5) * 1.4,
  twinkleSpeed: 10 + Math.random() * 6,
  phase: Math.random() * Math.PI * 2,
  alpha,
  color: color ?? pickRandom(STARLIGHT_COLORS),
});

const makeFairySparkle = ({ x, y, vx, vy, drag, gravity, radius, life, alpha, color }) => ({
  kind: 'fairySparkle',
  x,
  y,
  vx,
  vy,
  drag,
  gravity,
  age: 0,
  life,
  radius,
  rot: Math.random() * Math.PI * 2,
  vRot: (Math.random() - 0.5) * 1.2,
  twinkleSpeed: 10 + Math.random() * 6,
  phase: Math.random() * Math.PI * 2,
  alpha,
  color: color ?? pickRandom(CHRISTMAS_FAIRY_COLORS),
});

const createFrostPointerMoveParticles = (x, y) => {
  const primary = Math.random() < 0.55
    ? makeFrostFlake({
        x: x + (Math.random() - 0.5) * 8,
        y: y + (Math.random() - 0.5) * 8,
        vx: (Math.random() - 0.5) * 20,
        vy: 10 + Math.random() * 22,
        drag: 1.7,
        gravity: 24,
        radius: 2.8 + Math.random() * 2.2,
        life: 0.62 + Math.random() * 0.32,
        alpha: 0.72 + Math.random() * 0.22,
      })
    : makeStarGlint({
        x: x + (Math.random() - 0.5) * 8,
        y: y + (Math.random() - 0.5) * 8,
        vx: (Math.random() - 0.5) * 18,
        vy: 4 + Math.random() * 14,
        drag: 2.0,
        gravity: 14,
        radius: 3.2 + Math.random() * 2.4,
        life: 0.52 + Math.random() * 0.26,
        alpha: 0.78 + Math.random() * 0.2,
      });

  return [
    primary,
    {
      kind: 'frostDust',
      x: x + (Math.random() - 0.5) * 10,
      y: y + (Math.random() - 0.5) * 10,
      vx: (Math.random() - 0.5) * 24,
      vy: 8 + Math.random() * 18,
      drag: 1.8,
      gravity: 20,
      age: 0,
      life: 0.44 + Math.random() * 0.24,
      radius: 1.3 + Math.random() * 1.2,
      alpha: 0.60 + Math.random() * 0.25,
      color: pickRandom(FROST_TRAIL_COLORS),
    },
  ];
};

const createCozyChristmasPointerMoveParticles = (x, y) => [
  makeFairySparkle({
    x: x + (Math.random() - 0.5) * 8,
    y: y + (Math.random() - 0.5) * 8,
    vx: (Math.random() - 0.5) * 22,
    vy: -(4 + Math.random() * 14),
    drag: 2.1,
    gravity: 16,
    radius: 3.0 + Math.random() * 2.2,
    life: 0.56 + Math.random() * 0.3,
    alpha: 0.8 + Math.random() * 0.18,
    color: pickRandom(CHRISTMAS_FAIRY_COLORS),
  }),
  {
    kind: 'fairyGlow',
    x: x + (Math.random() - 0.5) * 10,
    y: y + (Math.random() - 0.5) * 10,
    vx: (Math.random() - 0.5) * 24,
    vy: 4 + Math.random() * 14,
    drag: 1.9,
    gravity: 14,
    age: 0,
    life: 0.44 + Math.random() * 0.24,
    radius: 1.5 + Math.random() * 1.3,
    twinkleSpeed: 8 + Math.random() * 6,
    phase: Math.random() * Math.PI * 2,
    alpha: 0.62 + Math.random() * 0.24,
    color: pickRandom(CHRISTMAS_FAIRY_COLORS),
  },
];

const createFrostPointerDownParticles = (x, y) => {
  const particles = [
    {
      kind: 'ring',
      x,
      y,
      age: 0,
      life: 0.46,
      maxRadius: 38,
      color: [212, 238, 255],
      alpha: 0.55,
      lineWidth: 1.4,
    },
  ];
  for (let i = 0; i < 7; i += 1) {
    const angle = (Math.PI * 2 * i) / 7 + (Math.random() - 0.5) * 0.35;
    const speed = 48 + Math.random() * 52;
    particles.push(
      makeFrostFlake({
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 10,
        drag: 2.9,
        gravity: 34,
        radius: 3.4 + Math.random() * 2.4,
        life: 0.74 + Math.random() * 0.34,
        alpha: 0.86,
      })
    );
  }
  for (let i = 0; i < 5; i += 1) {
    const angle = (Math.PI * 2 * i) / 5 + Math.PI / 7 + (Math.random() - 0.5) * 0.35;
    const speed = 36 + Math.random() * 44;
    particles.push(
      makeStarGlint({
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 12,
        drag: 2.5,
        gravity: 22,
        radius: 3.6 + Math.random() * 2.4,
        life: 0.58 + Math.random() * 0.28,
        alpha: 0.9,
      })
    );
  }
  return particles;
};

const createCozyChristmasPointerDownParticles = (x, y) => {
  const particles = [
    {
      kind: 'ring',
      x,
      y,
      age: 0,
      life: 0.46,
      maxRadius: 40,
      color: [255, 214, 102],
      alpha: 0.58,
      lineWidth: 1.6,
    },
  ];
  for (let i = 0; i < 8; i += 1) {
    const angle = (Math.PI * 2 * i) / 8 + (Math.random() - 0.5) * 0.32;
    const speed = 48 + Math.random() * 48;
    particles.push(
      makeStarGlint({
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 12,
        drag: 2.7,
        gravity: 24,
        radius: 4.2 + Math.random() * 2.6,
        life: 0.68 + Math.random() * 0.32,
        alpha: 0.94,
        color: CHRISTMAS_GOLD_STAR_COLORS[i % CHRISTMAS_GOLD_STAR_COLORS.length],
      })
    );
  }
  for (let i = 0; i < 6; i += 1) {
    const angle = (Math.PI * 2 * i) / 6 + Math.PI / 8 + (Math.random() - 0.5) * 0.35;
    const speed = 32 + Math.random() * 38;
    particles.push(
      makeFairySparkle({
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 10,
        drag: 2.4,
        gravity: 20,
        radius: 3.0 + Math.random() * 1.8,
        life: 0.54 + Math.random() * 0.28,
        alpha: 0.88,
        color: CHRISTMAS_FAIRY_COLORS[i % 3],
      })
    );
  }
  return particles;
};

export const createPointerMoveParticles = (variant, x, y, christmasPreset = CHRISTMAS_INTERACTIVE_PRESET) => {
  if (variant === 'halloween') {
    const particles = [];
    for (let i = 0; i < 2; i += 1) {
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
        color: pickRandom(HALLOWEEN_WISP_COLORS),
      });
    }
    return particles;
  }

  if (variant === 'cny') {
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
  }

  if (variant === 'sakura') {
    return [
      makeTrailPetal({
        x: x + (Math.random() - 0.5) * 8,
        y: y + (Math.random() - 0.5) * 8,
        vx: (Math.random() - 0.3) * 32,
        vy: 6 + Math.random() * 18,
        drag: 1.5,
        gravity: 22,
        length: 6.2 + Math.random() * 3.8,
        petalWidth: 3.8 + Math.random() * 2.2,
        life: 0.72 + Math.random() * 0.36,
        alpha: 0.72 + Math.random() * 0.2,
      }),
      {
        kind: 'pollen',
        x: x + (Math.random() - 0.5) * 10,
        y: y + (Math.random() - 0.5) * 10,
        vx: (Math.random() - 0.4) * 24,
        vy: -(8 + Math.random() * 14),
        drag: 2.0,
        gravity: 12,
        age: 0,
        life: 0.46 + Math.random() * 0.24,
        radius: 1.4 + Math.random() * 1.3,
        alpha: 0.52 + Math.random() * 0.22,
        color: pickRandom(SAKURA_POLLEN_COLORS),
      },
    ];
  }

  if (variant === 'sakura_night') {
    return [
      makeTrailPetal({
        x: x + (Math.random() - 0.5) * 8,
        y: y + (Math.random() - 0.5) * 8,
        vx: (Math.random() - 0.3) * 32,
        vy: 6 + Math.random() * 18,
        drag: 1.5,
        gravity: 22,
        length: 6.2 + Math.random() * 3.8,
        petalWidth: 3.8 + Math.random() * 2.2,
        life: 0.72 + Math.random() * 0.36,
        alpha: 0.74 + Math.random() * 0.2,
        color: pickRandom(SAKURA_NIGHT_TRAIL_PALETTE),
      }),
      {
        kind: 'pollen',
        x: x + (Math.random() - 0.5) * 10,
        y: y + (Math.random() - 0.5) * 10,
        vx: (Math.random() - 0.4) * 24,
        vy: -(8 + Math.random() * 14),
        drag: 2.0,
        gravity: 12,
        age: 0,
        life: 0.48 + Math.random() * 0.24,
        radius: 1.4 + Math.random() * 1.3,
        alpha: 0.58 + Math.random() * 0.22,
        color: pickRandom(SAKURA_NIGHT_POLLEN_COLORS),
      },
    ];
  }

  if (variant === 'royal_purple') {
    return [
      makeStarGlint({
        x: x + (Math.random() - 0.5) * 8,
        y: y + (Math.random() - 0.5) * 8,
        vx: (Math.random() - 0.5) * 18,
        vy: 4 + Math.random() * 12,
        drag: 2.0,
        gravity: 12,
        radius: 2.8 + Math.random() * 2.0,
        life: 0.50 + Math.random() * 0.24,
        alpha: 0.72 + Math.random() * 0.18,
        color: pickRandom(ROYAL_PURPLE_GLINT_COLORS),
      }),
      {
        kind: 'pollen',
        x: x + (Math.random() - 0.5) * 10,
        y: y + (Math.random() - 0.5) * 10,
        vx: (Math.random() - 0.5) * 22,
        vy: 6 + Math.random() * 14,
        drag: 1.9,
        gravity: 12,
        age: 0,
        life: 0.42 + Math.random() * 0.22,
        radius: 1.2 + Math.random() * 1.1,
        alpha: 0.56 + Math.random() * 0.22,
        color: pickRandom(ROYAL_PURPLE_DUST_COLORS),
      },
    ];
  }

  if (variant === 'snow') {
    return christmasPreset === 'frost'
      ? createFrostPointerMoveParticles(x, y)
      : createCozyChristmasPointerMoveParticles(x, y);
  }

  return [];
};

export const createPointerDownParticles = (variant, x, y, christmasPreset = CHRISTMAS_INTERACTIVE_PRESET) => {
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

  if (variant === 'cny') {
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
  }

  if (variant === 'sakura') {
    particles.push({
      kind: 'ring',
      x,
      y,
      age: 0,
      life: 0.52,
      maxRadius: 36,
      color: [224, 102, 152],
      alpha: 0.52,
      lineWidth: 1.5,
    });
    for (let i = 0; i < 9; i += 1) {
      const angle = (Math.PI * 2 * i) / 9 + (Math.random() - 0.5) * 0.35;
      const speed = 42 + Math.random() * 48;
      particles.push(
        makeTrailPetal({
          x,
          y,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed - 16,
          drag: 2.6,
          gravity: 34,
          length: 6.5 + Math.random() * 3.5,
          petalWidth: 4.0 + Math.random() * 2.0,
          life: 0.85 + Math.random() * 0.35,
          alpha: 0.82,
        })
      );
    }
    for (let i = 0; i < 4; i += 1) {
      const angle = (Math.PI * 2 * i) / 4 + Math.random() * 0.8;
      const speed = 32 + Math.random() * 36;
      particles.push({
        kind: 'pollen',
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 10,
        drag: 2.2,
        gravity: 14,
        age: 0,
        life: 0.48 + Math.random() * 0.24,
        radius: 1.6 + Math.random() * 1.2,
        alpha: 0.62,
        color: pickRandom(SAKURA_POLLEN_COLORS),
      });
    }
    return particles;
  }

  if (variant === 'sakura_night') {
    particles.push({
      kind: 'ring',
      x,
      y,
      age: 0,
      life: 0.52,
      maxRadius: 36,
      color: [244, 138, 184],
      alpha: 0.52,
      lineWidth: 1.5,
    });
    for (let i = 0; i < 9; i += 1) {
      const angle = (Math.PI * 2 * i) / 9 + (Math.random() - 0.5) * 0.35;
      const speed = 42 + Math.random() * 48;
      particles.push(
        makeTrailPetal({
          x,
          y,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed - 16,
          drag: 2.6,
          gravity: 34,
          length: 6.5 + Math.random() * 3.5,
          petalWidth: 4.0 + Math.random() * 2.0,
          life: 0.85 + Math.random() * 0.35,
          alpha: 0.84,
          color: SAKURA_NIGHT_TRAIL_PALETTE[i % SAKURA_NIGHT_TRAIL_PALETTE.length],
        })
      );
    }
    for (let i = 0; i < 5; i += 1) {
      const angle = (Math.PI * 2 * i) / 5 + Math.random() * 0.7;
      const speed = 32 + Math.random() * 36;
      particles.push({
        kind: 'pollen',
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 10,
        drag: 2.2,
        gravity: 14,
        age: 0,
        life: 0.52 + Math.random() * 0.24,
        radius: 1.6 + Math.random() * 1.2,
        alpha: 0.68,
        color: SAKURA_NIGHT_POLLEN_COLORS[i % SAKURA_NIGHT_POLLEN_COLORS.length],
      });
    }
    return particles;
  }

  if (variant === 'royal_purple') {
    particles.push({
      kind: 'ring',
      x,
      y,
      age: 0,
      life: 0.46,
      maxRadius: 36,
      color: [245, 197, 66],
      alpha: 0.52,
      lineWidth: 1.5,
    });
    for (let i = 0; i < 7; i += 1) {
      const angle = (Math.PI * 2 * i) / 7 + (Math.random() - 0.5) * 0.32;
      const speed = 44 + Math.random() * 46;
      particles.push(
        makeStarGlint({
          x,
          y,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed - 12,
          drag: 2.6,
          gravity: 22,
          radius: 3.8 + Math.random() * 2.4,
          life: 0.64 + Math.random() * 0.28,
          alpha: 0.90,
          color: ROYAL_PURPLE_GLINT_COLORS[i % ROYAL_PURPLE_GLINT_COLORS.length],
        })
      );
    }
    for (let i = 0; i < 5; i += 1) {
      const angle = (Math.PI * 2 * i) / 5 + Math.PI / 7 + (Math.random() - 0.5) * 0.35;
      const speed = 28 + Math.random() * 34;
      particles.push({
        kind: 'pollen',
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 8,
        drag: 2.2,
        gravity: 16,
        age: 0,
        life: 0.48 + Math.random() * 0.24,
        radius: 1.5 + Math.random() * 1.1,
        alpha: 0.64,
        color: ROYAL_PURPLE_DUST_COLORS[i % ROYAL_PURPLE_DUST_COLORS.length],
      });
    }
    return particles;
  }

  if (variant === 'snow') {
    return christmasPreset === 'frost'
      ? createFrostPointerDownParticles(x, y)
      : createCozyChristmasPointerDownParticles(x, y);
  }

  return [];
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

export const drawSoftOrb = (ctx, x, y, radius, rgb, alpha) => {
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

const drawSparkleStar = (ctx, x, y, starR, rot, rgb, alpha, haloScale, fillRgba, waistRatio, coreRgba, coreRatio) => {
  const [r, g, b] = rgb;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(rot);

  ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${(alpha * haloScale).toFixed(3)})`;
  ctx.beginPath();
  ctx.arc(0, 0, starR * 1.15, 0, Math.PI * 2);
  ctx.fill();

  traceFourPointStar(ctx, starR, starR * waistRatio);
  ctx.fillStyle = fillRgba;
  ctx.fill();

  ctx.fillStyle = coreRgba;
  ctx.beginPath();
  ctx.arc(0, 0, starR * coreRatio, 0, Math.PI * 2);
  ctx.fill();

  ctx.restore();
};

const drawStarGlint = (ctx, x, y, starR, rot, rgb, alpha) => {
  drawSparkleStar(
    ctx,
    x,
    y,
    starR,
    rot,
    rgb,
    alpha,
    0.25,
    `rgba(255, 252, 236, ${alpha.toFixed(3)})`,
    0.16,
    `rgba(255, 255, 255, ${alpha.toFixed(3)})`,
    0.18
  );
};

const drawFairySparkle = (ctx, x, y, starR, rot, rgb, alpha) => {
  const [r, g, b] = rgb;
  drawSparkleStar(
    ctx,
    x,
    y,
    starR,
    rot,
    rgb,
    alpha,
    0.34,
    `rgba(${r}, ${g}, ${b}, ${(alpha * 0.92).toFixed(3)})`,
    0.2,
    `rgba(255, 250, 230, ${alpha.toFixed(3)})`,
    0.32
  );
};

export const tickInteractiveParticles = ({ ctx, variant, interactiveParticles, dt }) => {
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
      ctx.lineWidth = p.lineWidth ?? (variant === 'cny' ? 1.6 : 1.4);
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
    } else if (p.kind === 'trailPetal') {
      p.rot += p.vRot * dt;
      p.flipPhase += p.flipSpeed * dt;
      p.x += Math.sin(p.age * p.swayFreq + p.phase) * p.swayAmp * dt;
      drawSakuraPetal(ctx, p, p.alpha * easeFade);
    } else if (p.kind === 'frostFlake') {
      p.rot += p.vRot * dt;
      drawCrystalFlake(ctx, p.x, p.y, p.radius * (0.6 + 0.4 * lifeRatio), p.rot, p.alpha * easeFade, p.color);
    } else if (p.kind === 'starGlint') {
      p.rot += p.vRot * dt;
      const twinkle = 0.65 + 0.35 * Math.sin(p.age * p.twinkleSpeed + p.phase);
      const starR = p.radius * (0.6 + 0.4 * lifeRatio) * twinkle;
      drawStarGlint(ctx, p.x, p.y, starR, p.rot, p.color, p.alpha * easeFade * twinkle);
    } else if (p.kind === 'fairySparkle') {
      p.rot += p.vRot * dt;
      const twinkle = 0.65 + 0.35 * Math.sin(p.age * p.twinkleSpeed + p.phase);
      const starR = p.radius * (0.6 + 0.4 * lifeRatio) * twinkle;
      drawFairySparkle(ctx, p.x, p.y, starR, p.rot, p.color, p.alpha * easeFade * twinkle);
    } else if (p.kind === 'fairyGlow') {
      const twinkle = 0.6 + 0.4 * Math.sin(p.age * p.twinkleSpeed + p.phase);
      drawSoftOrb(
        ctx,
        p.x,
        p.y,
        p.radius * (0.55 + 0.45 * lifeRatio),
        p.color,
        p.alpha * easeFade * twinkle
      );
    } else if (p.kind === 'pollen' || p.kind === 'frostDust') {
      drawSoftOrb(ctx, p.x, p.y, p.radius * (0.52 + 0.48 * lifeRatio), p.color, p.alpha * easeFade);
    } else {
      const rNow = p.radius * (0.7 + 0.65 * (1 - lifeRatio));
      drawSoftOrb(ctx, p.x, p.y, rNow, p.color, p.alpha * easeFade);
    }
  }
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

  tickInteractiveParticles({ ctx, variant, interactiveParticles, dt });
};
