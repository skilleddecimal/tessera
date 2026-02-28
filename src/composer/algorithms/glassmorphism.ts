/**
 * Glassmorphism / Frosted Glass Effects
 *
 * Creates modern glass-like card effects with:
 * - Semi-transparent backgrounds
 * - Subtle borders
 * - Backdrop blur simulation (via layered shapes)
 */

import type { SlideElement } from '../../types/index.js';
import { isDark } from '../../utils/color.js';
import { applyShadowElevation, type ShadowElevation } from './shadow-layers.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;
import { interpolateColor } from './gradient-fill.js';

/**
 * Card options for building cards
 */
export interface CardOptions {
  x: number;
  y: number;
  w: number;
  h: number;
  variant?: 'solid' | 'glass' | 'gradient';
  radius?: number;
  borderColor?: string;
  borderWidth?: number;
  shadowLevel?: ShadowElevation;
}

/**
 * Palette interface for card building
 */
export interface CardPalette {
  background: string;
  accent: string;
}

/**
 * Glass effect configuration
 */
export interface GlassConfig {
  /** Base tint color (hex without #) */
  tint?: string;
  /** Tint opacity (0-1, default: 0.15) */
  tintOpacity?: number;
  /** Border color (hex without #) */
  borderColor?: string;
  /** Border opacity (0-1, default: 0.3) */
  borderOpacity?: number;
  /** Border width in inches (default: 0.01) */
  borderWidth?: number;
  /** Corner radius in inches (default: 0.12) */
  cornerRadius?: number;
  /** Enable blur simulation layers (default: true) */
  blurLayers?: boolean;
  /** Glass style preset */
  style?: 'light' | 'dark' | 'colored' | 'subtle';
}

/**
 * Predefined glass presets
 */
export const GLASS_PRESETS: Record<string, GlassConfig> = {
  /** Light frosted glass (for dark backgrounds) */
  light: {
    tint: 'FFFFFF',
    tintOpacity: 0.12,
    borderColor: 'FFFFFF',
    borderOpacity: 0.25,
    borderWidth: 0.01,
    cornerRadius: 0.12,
    blurLayers: true,
  },

  /** Dark frosted glass (for light backgrounds) */
  dark: {
    tint: '000000',
    tintOpacity: 0.08,
    borderColor: '000000',
    borderOpacity: 0.15,
    borderWidth: 0.01,
    cornerRadius: 0.12,
    blurLayers: true,
  },

  /** Colored glass with brand tint */
  colored: {
    tint: '6366F1', // Indigo
    tintOpacity: 0.15,
    borderColor: '6366F1',
    borderOpacity: 0.30,
    borderWidth: 0.01,
    cornerRadius: 0.12,
    blurLayers: true,
  },

  /** Subtle, barely-there glass */
  subtle: {
    tint: 'FFFFFF',
    tintOpacity: 0.05,
    borderColor: 'FFFFFF',
    borderOpacity: 0.10,
    borderWidth: 0.005,
    cornerRadius: 0.08,
    blurLayers: false,
  },
};

/**
 * Build a glassmorphism card
 * Creates multiple layered elements to simulate frosted glass effect
 *
 * @param x - X position
 * @param y - Y position
 * @param w - Width
 * @param h - Height
 * @param config - Glass configuration or preset name
 * @param baseId - Base ID prefix
 * @returns Array of SlideElements forming the glass card
 */
export function buildGlassCard(
  x: number,
  y: number,
  w: number,
  h: number,
  config: GlassConfig | keyof typeof GLASS_PRESETS = 'light',
  baseId: string = 'glass'
): SlideElement[] {
  const cfg: GlassConfig = typeof config === 'string'
    ? GLASS_PRESETS[config]
    : { ...GLASS_PRESETS.light, ...config };

  const elements: SlideElement[] = [];
  const radius = cfg.cornerRadius || 0.12;

  // Layer 1: Blur simulation (if enabled)
  // Creates subtle color noise to simulate backdrop blur
  if (cfg.blurLayers) {
    const blurElements = buildBlurSimulation(x, y, w, h, cfg.tint || 'FFFFFF', radius, `${baseId}_blur`);
    elements.push(...blurElements);
  }

  // Layer 2: Main glass fill
  elements.push({
    id: id(`${baseId}_fill`),
    type: 'shape',
    x, y, w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: cfg.tint || 'FFFFFF',
      opacity: cfg.tintOpacity || 0.12,
      rectRadius: radius,
    },
    fill: cfg.tint || 'FFFFFF',
    opacity: cfg.tintOpacity || 0.12,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: radius,
    semantic: { role: 'container', weight: 'structural' },
  });

  // Layer 3: Inner highlight (top edge shimmer)
  elements.push({
    id: id(`${baseId}_highlight`),
    type: 'shape',
    x: x + 0.02,
    y: y + 0.01,
    w: w - 0.04,
    h: 0.02,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: 'FFFFFF',
      opacity: 0.20,
      rectRadius: 0.01,
    },
    fill: 'FFFFFF',
    opacity: 0.20,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: 0.01,
    semantic: { role: 'decorative', weight: 'decorative' },
  });

  // Layer 4: Border
  if (cfg.borderWidth && cfg.borderWidth > 0) {
    elements.push({
      id: id(`${baseId}_border`),
      type: 'shape',
      x, y, w, h,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: undefined,
        rectRadius: radius,
        line: {
          color: cfg.borderColor || 'FFFFFF',
          width: cfg.borderWidth * 72, // Convert to points
          dashType: 'solid',
        },
        opacity: cfg.borderOpacity || 0.25,
      },
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius: radius,
      stroke: cfg.borderColor || 'FFFFFF',
      strokeWidth: cfg.borderWidth,
      opacity: cfg.borderOpacity || 0.25,
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build blur simulation layers
 * Creates subtle overlapping shapes to approximate backdrop blur
 */
function buildBlurSimulation(
  x: number,
  y: number,
  w: number,
  h: number,
  tint: string,
  radius: number,
  baseId: string
): SlideElement[] {
  const elements: SlideElement[] = [];
  const layers = 3;

  for (let i = 0; i < layers; i++) {
    const offset = (i + 1) * 0.008;
    const opacity = 0.03 / (i + 1);

    // Offset shape in different directions
    const directions = [
      { dx: -offset, dy: -offset },
      { dx: offset, dy: -offset },
      { dx: 0, dy: offset },
    ];

    const dir = directions[i];

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: x + dir.dx,
      y: y + dir.dy,
      w, h,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: tint,
        opacity,
        rectRadius: radius,
      },
      fill: tint,
      opacity,
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius: radius,
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build a glass panel with gradient tint
 */
export function buildGradientGlassCard(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  config: Partial<GlassConfig> = {},
  baseId: string = 'gradglass'
): SlideElement[] {
  const elements: SlideElement[] = [];
  const radius = config.cornerRadius || 0.12;
  const opacity = config.tintOpacity || 0.15;

  // Base layer
  elements.push({
    id: id(`${baseId}_base`),
    type: 'shape',
    x, y, w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: colorA,
      opacity: opacity * 0.5,
      rectRadius: radius,
    },
    fill: colorA,
    opacity: opacity * 0.5,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: radius,
    semantic: { role: 'container', weight: 'structural' },
  });

  // Gradient overlay slices
  const slices = 5;
  for (let i = 0; i < slices; i++) {
    const t = i / (slices - 1);
    const color = interpolateColor(colorA, colorB, t);
    const sliceH = h / slices;

    elements.push({
      id: id(`${baseId}_slice_${i}`),
      type: 'shape',
      x,
      y: y + (sliceH * i),
      w,
      h: sliceH + 0.01, // Slight overlap to prevent gaps
      props: {
        shape: 'RECTANGLE',
        fill: color,
        opacity: opacity * 0.6,
      },
      fill: color,
      opacity: opacity * 0.6,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  // Top highlight
  elements.push({
    id: id(`${baseId}_highlight`),
    type: 'shape',
    x: x + 0.03,
    y: y + 0.015,
    w: w - 0.06,
    h: 0.015,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: 'FFFFFF',
      opacity: 0.25,
      rectRadius: 0.008,
    },
    fill: 'FFFFFF',
    opacity: 0.25,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: 0.008,
    semantic: { role: 'decorative', weight: 'decorative' },
  });

  // Border
  elements.push({
    id: id(`${baseId}_border`),
    type: 'shape',
    x, y, w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: undefined,
      rectRadius: radius,
      line: {
        color: 'FFFFFF',
        width: 0.75,
        dashType: 'solid',
      },
      opacity: 0.20,
    },
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: radius,
    stroke: 'FFFFFF',
    strokeWidth: 0.01,
    opacity: 0.20,
    semantic: { role: 'decorative', weight: 'decorative' },
  });

  return elements;
}

/**
 * Build a neumorphism-style card (soft UI)
 * Creates raised appearance with light/dark shadows
 */
export function buildNeumorphCard(
  x: number,
  y: number,
  w: number,
  h: number,
  baseColor: string,
  cornerRadius: number = 0.12,
  baseId: string = 'neumorph'
): SlideElement[] {
  const elements: SlideElement[] = [];

  // Dark shadow (bottom-right)
  elements.push({
    id: id(`${baseId}_dark`),
    type: 'shape',
    x: x + 0.02,
    y: y + 0.02,
    w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: '000000',
      opacity: 0.15,
      rectRadius: cornerRadius,
    },
    fill: '000000',
    opacity: 0.15,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius,
    semantic: { role: 'decorative', weight: 'decorative' },
  });

  // Light shadow (top-left)
  elements.push({
    id: id(`${baseId}_light`),
    type: 'shape',
    x: x - 0.02,
    y: y - 0.02,
    w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: 'FFFFFF',
      opacity: 0.30,
      rectRadius: cornerRadius,
    },
    fill: 'FFFFFF',
    opacity: 0.30,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius,
    semantic: { role: 'decorative', weight: 'decorative' },
  });

  // Main surface
  elements.push({
    id: id(`${baseId}_surface`),
    type: 'shape',
    x, y, w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: baseColor,
      opacity: 1,
      rectRadius: cornerRadius,
    },
    fill: baseColor,
    opacity: 1,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius,
    semantic: { role: 'container', weight: 'structural' },
  });

  return elements;
}

/**
 * Build a solid card — white/light fill with subtle gray border.
 * Standard card for light backgrounds.
 */
export function solidCard(
  opts: CardOptions,
  slideBgColor: string
): SlideElement[] {
  const r = opts.radius ?? 0.12;

  return [{
    id: id('solid_card'),
    type: 'shape',
    x: opts.x,
    y: opts.y,
    w: opts.w,
    h: opts.h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: 'FFFFFF',
      rectRadius: r,
      line: {
        color: opts.borderColor ?? 'E2E8F0',
        width: (opts.borderWidth ?? 0.5) * 72, // Convert to points
      },
    },
    fill: 'FFFFFF',
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: r,
    semantic: { role: 'container', weight: 'structural' },
  }];
}

/**
 * Build a glass card with bleed-through blocker — proper glassmorphism.
 * Use on dark backgrounds.
 */
export function glassCard(
  opts: CardOptions,
  slideBgColor: string
): SlideElement[] {
  const r = opts.radius ?? 0.12;
  const elements: SlideElement[] = [];

  // Layer 1: Bleed-through blocker — solid bg color prevents transparency artifacts
  elements.push({
    id: id('glass_blocker'),
    type: 'shape',
    x: opts.x,
    y: opts.y,
    w: opts.w,
    h: opts.h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: slideBgColor,
      rectRadius: r,
    },
    fill: slideBgColor,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: r,
    semantic: { role: 'container', weight: 'structural' },
  });

  // Layer 2: Frosted glass surface — white at 85% transparency
  elements.push({
    id: id('glass_surface'),
    type: 'shape',
    x: opts.x,
    y: opts.y,
    w: opts.w,
    h: opts.h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: 'FFFFFF',
      opacity: 0.15,
      rectRadius: r,
      line: {
        color: opts.borderColor ?? 'FFFFFF',
        width: (opts.borderWidth ?? 0.5) * 72,
      },
    },
    fill: 'FFFFFF',
    opacity: 0.15,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius: r,
    semantic: { role: 'container', weight: 'structural' },
  });

  return elements;
}

/**
 * Auto-detect card variant based on background darkness.
 * Dark bg → glass card. Light bg → solid card.
 */
export function buildCard(
  opts: CardOptions,
  palette: CardPalette
): SlideElement[] {
  const variant = opts.variant ?? (isDark(palette.background) ? 'glass' : 'solid');
  const bg = palette.background;
  const shadowLevel = opts.shadowLevel ?? 1;

  let cardElements: SlideElement[];
  if (variant === 'glass') {
    cardElements = glassCard(opts, bg);
  } else {
    cardElements = solidCard(opts, bg);
  }

  // Apply shadow elevation to the topmost card element
  if (shadowLevel) {
    const topCard = cardElements.pop()!;
    const shadowed = applyShadowElevation(topCard, shadowLevel, bg, palette.accent);
    return [...cardElements, ...shadowed];
  }

  return cardElements;
}

/**
 * Stat card — a card with a large number and label ready for content
 */
export function statCard(
  opts: CardOptions & { value?: string; label?: string },
  palette: CardPalette
): SlideElement[] {
  return buildCard(
    { ...opts, shadowLevel: opts.shadowLevel ?? 2 },
    palette
  );
}
