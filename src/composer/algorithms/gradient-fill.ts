/**
 * Gradient Simulation Engine
 *
 * LEGACY: The buildGradientStack/buildGradientCard functions fake gradients with
 * 8-12 stacked semi-transparent rectangles. This causes:
 * - Visible seams between slices
 * - Gradient slices don't clip to rounded corners
 * - Inflated element count and z-order issues
 *
 * PREFERRED: Use buildNativeGradient / buildNativeGradientCard (at bottom of file)
 * which leverage pptxgenjs 4.x native gradient fills:
 *   fill: { type: 'gradient', stops: [...], direction: '...' }
 *
 * The legacy functions are retained for backwards compatibility only.
 */

import type { SlideElement } from '../../types/index.js';
import { interpolateColor } from '../../utils/color.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;

/**
 * Gradient direction options
 */
export type GradientDirection =
  | 'horizontal'    // left to right
  | 'vertical'      // top to bottom
  | 'diagonal-down' // top-left to bottom-right
  | 'diagonal-up'   // bottom-left to top-right
  | 'radial';       // center outward

/**
 * Gradient stop definition
 */
export interface GradientStop {
  color: string;    // hex color without #
  position: number; // 0-100
}

/**
 * Gradient configuration
 */
export interface GradientConfig {
  stops: GradientStop[];
  direction: GradientDirection;
  slices?: number;  // number of layers (default: 10)
}

/**
 * Build an array of thin RECTANGLE elements that visually simulate a gradient.
 *
 * @param x       Left edge (inches)
 * @param y       Top edge (inches)
 * @param w       Total width (inches)
 * @param h       Total height (inches)
 * @param colorA  Start hex color (no #)
 * @param colorB  End hex color (no #)
 * @param direction  horizontal | vertical | radial | diagonal-down | diagonal-up
 * @param slices  Number of bands (10 is invisible to the eye)
 * @returns Array of SlideElements — add them ALL to the slide in order
 */
export function buildGradientStack(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: GradientDirection = 'vertical',
  slices: number = 10,
  baseId: string = 'grad'
): SlideElement[] {
  if (direction === 'radial') {
    return buildRadialGradient(x, y, w, h, colorA, colorB, slices, baseId);
  }

  if (direction === 'diagonal-down' || direction === 'diagonal-up') {
    return buildDiagonalGradient(x, y, w, h, colorA, colorB, direction, slices, baseId);
  }

  const elements: SlideElement[] = [];
  const isHorizontal = direction === 'horizontal';

  for (let i = 0; i < slices; i++) {
    const t = i / (slices - 1);
    const color = interpolateColor(colorA, colorB, t);

    if (isHorizontal) {
      const sliceW = w / slices;
      elements.push({
        id: id(`${baseId}_${i}`),
        type: 'shape',
        x: x + i * sliceW,
        y,
        w: sliceW + 0.01, // tiny overlap to prevent hairline gaps
        h,
        props: {
          shape: 'RECTANGLE',
          fill: color,
        },
        fill: color,
        shapeType: 'RECTANGLE',
        semantic: { role: 'decorative', weight: 'decorative' },
        hierarchy: { depth: 0, visual_priority: 0.1, reading_order: 0 },
      });
    } else {
      const sliceH = h / slices;
      elements.push({
        id: id(`${baseId}_${i}`),
        type: 'shape',
        x,
        y: y + i * sliceH,
        w,
        h: sliceH + 0.01,
        props: {
          shape: 'RECTANGLE',
          fill: color,
        },
        fill: color,
        shapeType: 'RECTANGLE',
        semantic: { role: 'decorative', weight: 'decorative' },
        hierarchy: { depth: 0, visual_priority: 0.1, reading_order: 0 },
      });
    }
  }

  return elements;
}

/**
 * Radial gradient — concentric ovals stepping from outer (colorA) to inner (colorB).
 */
function buildRadialGradient(
  x: number,
  y: number,
  w: number,
  h: number,
  colorOuter: string,
  colorInner: string,
  rings: number,
  baseId: string
): SlideElement[] {
  const elements: SlideElement[] = [];
  const cx = x + w / 2;
  const cy = y + h / 2;

  for (let i = 0; i < rings; i++) {
    const t = i / (rings - 1);
    const scale = 1 - t * 0.85; // outer ring = 100%, inner = 15%
    const ringW = w * scale;
    const ringH = h * scale;
    const color = interpolateColor(colorOuter, colorInner, t);

    elements.push({
      id: id(`${baseId}_ring_${i}`),
      type: 'shape',
      x: cx - ringW / 2,
      y: cy - ringH / 2,
      w: ringW,
      h: ringH,
      props: {
        shape: 'OVAL',
        fill: color,
      },
      fill: color,
      shapeType: 'OVAL',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Diagonal gradient using overlapping rectangles
 */
function buildDiagonalGradient(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: 'diagonal-down' | 'diagonal-up',
  slices: number,
  baseId: string
): SlideElement[] {
  const elements: SlideElement[] = [];

  for (let i = 0; i < slices; i++) {
    const t = i / (slices - 1);
    const color = interpolateColor(colorA, colorB, t);

    const sliceW = w * 0.7;
    const sliceH = h * 0.7;
    const sliceX = x + (w - sliceW) * t;
    const sliceY = direction === 'diagonal-down'
      ? y + (h - sliceH) * t
      : y + h - sliceH - (h - sliceH) * t;

    // Opacity creates smooth blending
    const opacity = 0.8 + (Math.sin(t * Math.PI) * 0.2);

    elements.push({
      id: id(`${baseId}_diag_${i}`),
      type: 'shape',
      x: sliceX,
      y: sliceY,
      w: sliceW,
      h: sliceH,
      props: {
        shape: 'RECTANGLE',
        fill: color,
        opacity,
      },
      fill: color,
      opacity,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Create a simple two-color gradient
 */
export function buildSimpleGradient(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: GradientDirection = 'vertical',
  baseId: string = 'grad'
): SlideElement[] {
  return buildGradientStack(x, y, w, h, colorA, colorB, direction, 10, baseId);
}

/**
 * Gradient accent bar — a small horizontal bar that fades left→right.
 * Use instead of a solid accent line under titles.
 */
export function gradientAccentBar(
  x: number,
  y: number,
  w: number,
  colorA: string,
  colorB: string,
  barHeight: number = 0.06,
  baseId: string = 'accentbar'
): SlideElement[] {
  return buildGradientStack(x, y, w, barHeight, colorA, colorB, 'horizontal', 8, baseId);
}

/**
 * Gradient card background with rounded corners.
 * Returns gradient slices PLUS a base shape.
 */
export function buildGradientCard(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: GradientDirection = 'horizontal',
  cornerRadius: number = 0.12,
  baseId: string = 'card'
): SlideElement[] {
  const elements: SlideElement[] = [];

  // Base card shape for rounded corners
  elements.push({
    id: id(`${baseId}_base`),
    type: 'shape',
    x, y, w, h,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: colorA,
      rectRadius: cornerRadius,
    },
    fill: colorA,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius,
    semantic: { role: 'container', weight: 'structural' },
  });

  // Gradient slices (slightly inset)
  const inset = 0.02;
  const gradientElements = buildGradientStack(
    x + inset,
    y + inset,
    w - (inset * 2),
    h - (inset * 2),
    colorA,
    colorB,
    direction,
    8,
    `${baseId}_grad`
  );

  // Reduce opacity of gradient overlays for smooth blend
  gradientElements.forEach(el => {
    el.opacity = (el.opacity || 1) * 0.6;
    if (el.props) {
      (el.props as any).opacity = el.opacity;
    }
  });

  elements.push(...gradientElements);

  return elements;
}

/**
 * Decorative gradient circle — place behind content at low opacity
 * for the "radial wash" background effect.
 */
export function gradientGlowCircle(
  cx: number,
  cy: number,
  diameter: number,
  color: string,
  opacity: number = 0.05,
  baseId: string = 'glow'
): SlideElement[] {
  return [{
    id: id(`${baseId}_circle`),
    type: 'shape',
    x: cx - diameter / 2,
    y: cy - diameter / 2,
    w: diameter,
    h: diameter,
    props: {
      shape: 'OVAL',
      fill: color,
      opacity,
    },
    fill: color,
    opacity,
    shapeType: 'OVAL',
    semantic: { role: 'decorative', weight: 'decorative' },
  }];
}

/**
 * Create a three-color gradient (useful for complex backgrounds)
 */
export function buildTripleGradient(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  colorC: string,
  direction: GradientDirection = 'vertical',
  baseId: string = 'grad'
): SlideElement[] {
  const elements: SlideElement[] = [];
  const slices = 12;

  for (let i = 0; i < slices; i++) {
    const t = i / (slices - 1);
    // Interpolate through three colors
    const color = t < 0.5
      ? interpolateColor(colorA, colorB, t * 2)
      : interpolateColor(colorB, colorC, (t - 0.5) * 2);

    const isHorizontal = direction === 'horizontal';

    if (isHorizontal) {
      const sliceW = w / slices;
      elements.push({
        id: id(`${baseId}_${i}`),
        type: 'shape',
        x: x + i * sliceW,
        y,
        w: sliceW + 0.01,
        h,
        props: { shape: 'RECTANGLE', fill: color },
        fill: color,
        shapeType: 'RECTANGLE',
        semantic: { role: 'decorative', weight: 'decorative' },
      });
    } else {
      const sliceH = h / slices;
      elements.push({
        id: id(`${baseId}_${i}`),
        type: 'shape',
        x,
        y: y + i * sliceH,
        w,
        h: sliceH + 0.01,
        props: { shape: 'RECTANGLE', fill: color },
        fill: color,
        shapeType: 'RECTANGLE',
        semantic: { role: 'decorative', weight: 'decorative' },
      });
    }
  }

  return elements;
}

// Re-export interpolateColor for convenience
export { interpolateColor } from '../../utils/color.js';

/**
 * Build a SINGLE shape element with native pptxgenjs gradient fill.
 *
 * pptxgenjs 4.x supports `fill: { type: 'gradient', stops: [...], direction: '...' }`
 * which maps to PowerPoint's native GradientFill. This produces seamless gradients
 * that clip properly to shape boundaries (including rounded corners) and don't
 * create z-order or seam issues.
 *
 * PREFER THIS over buildGradientStack for all new code.
 */
export function buildNativeGradient(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: GradientDirection = 'vertical',
  shapeType: 'RECTANGLE' | 'ROUNDED_RECTANGLE' | 'OVAL' = 'RECTANGLE',
  cornerRadius: number = 0,
  baseId: string = 'ngrad'
): SlideElement {
  // Map our direction names to pptxgenjs direction values
  type GradDir = 'up' | 'down' | 'left' | 'right' | 'diagonal-down' | 'diagonal-up';
  const directionMap: Record<GradientDirection, GradDir> = {
    vertical: 'down',
    horizontal: 'right',
    'diagonal-down': 'diagonal-down',
    'diagonal-up': 'diagonal-up',
    radial: 'down',           // radial falls back to vertical; use buildRadialGradient for true radial
  };

  const stops = [
    { position: 0, color: colorA },
    { position: 100, color: colorB },
  ];

  return {
    id: `${baseId}_native`,
    type: 'shape',
    x, y, w, h,
    props: {
      shape: shapeType,
      gradient: {
        stops,
        direction: directionMap[direction] || 'down',
      },
      rectRadius: cornerRadius,
    },
    fill: colorA,  // fallback for systems that don't read gradient
    shapeType,
    cornerRadius,
    semantic: { role: 'decorative', weight: 'decorative' },
    hierarchy: { depth: 0, visual_priority: 0.1, reading_order: 0 },
  };
}

/**
 * Build a native gradient card — single rounded-rect shape with gradient fill.
 * Replaces buildGradientCard which used 8+ stacked rectangles.
 */
export function buildNativeGradientCard(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: GradientDirection = 'horizontal',
  cornerRadius: number = 0.12,
  baseId: string = 'ncard'
): SlideElement[] {
  return [buildNativeGradient(
    x, y, w, h,
    colorA, colorB,
    direction,
    'ROUNDED_RECTANGLE',
    cornerRadius,
    baseId,
  )];
}

/**
 * Build a native three-stop gradient (single shape)
 */
export function buildNativeTripleGradient(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  colorC: string,
  direction: GradientDirection = 'vertical',
  baseId: string = 'ntrigrad'
): SlideElement {
  type GradDir = 'up' | 'down' | 'left' | 'right' | 'diagonal-down' | 'diagonal-up';
  const directionMap: Record<GradientDirection, GradDir> = {
    vertical: 'down',
    horizontal: 'right',
    'diagonal-down': 'diagonal-down',
    'diagonal-up': 'diagonal-up',
    radial: 'down',
  };

  return {
    id: `${baseId}_native`,
    type: 'shape',
    x, y, w, h,
    props: {
      shape: 'RECTANGLE',
      gradient: {
        stops: [
          { position: 0, color: colorA },
          { position: 50, color: colorB },
          { position: 100, color: colorC },
        ],
        direction: directionMap[direction] || 'down',
      },
    },
    fill: colorA,
    shapeType: 'RECTANGLE',
    semantic: { role: 'decorative', weight: 'decorative' },
  };
}
