/**
 * Gradient Fill Simulation
 *
 * Creates gradient effects using layered semi-transparent rectangles.
 * pptxgenjs doesn't support native gradient fills, so we simulate them
 * with 8-12 overlapping shapes with interpolated colors.
 */

import type { SlideElement } from '../../types/index.js';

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
  | 'radial';       // center outward (approximated)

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
 * Parse hex color to RGB components
 */
function hexToRgb(hex: string): { r: number; g: number; b: number } {
  const clean = hex.replace('#', '');
  const bigint = parseInt(clean, 16);
  return {
    r: (bigint >> 16) & 255,
    g: (bigint >> 8) & 255,
    b: bigint & 255,
  };
}

/**
 * Convert RGB to hex string
 */
function rgbToHex(r: number, g: number, b: number): string {
  return [r, g, b]
    .map(x => Math.round(x).toString(16).padStart(2, '0'))
    .join('')
    .toUpperCase();
}

/**
 * Interpolate between two colors
 * @param colorA - Start color (hex without #)
 * @param colorB - End color (hex without #)
 * @param t - Interpolation factor (0-1)
 * @returns Interpolated color (hex without #)
 */
export function interpolateColor(colorA: string, colorB: string, t: number): string {
  const a = hexToRgb(colorA);
  const b = hexToRgb(colorB);

  return rgbToHex(
    a.r + (b.r - a.r) * t,
    a.g + (b.g - a.g) * t,
    a.b + (b.b - a.b) * t
  );
}

/**
 * Get color at a specific position along gradient stops
 */
function getColorAtPosition(stops: GradientStop[], position: number): string {
  // Find surrounding stops
  let startStop = stops[0];
  let endStop = stops[stops.length - 1];

  for (let i = 0; i < stops.length - 1; i++) {
    if (position >= stops[i].position && position <= stops[i + 1].position) {
      startStop = stops[i];
      endStop = stops[i + 1];
      break;
    }
  }

  // Calculate interpolation factor
  const range = endStop.position - startStop.position;
  const t = range === 0 ? 0 : (position - startStop.position) / range;

  return interpolateColor(startStop.color, endStop.color, t);
}

/**
 * Build a stack of gradient slices for a shape
 * Creates multiple overlapping rectangles with interpolated colors
 *
 * @param x - X position of shape
 * @param y - Y position of shape
 * @param w - Width of shape
 * @param h - Height of shape
 * @param config - Gradient configuration
 * @param baseId - Base ID prefix for elements
 * @returns Array of SlideElements forming the gradient
 */
export function buildGradientStack(
  x: number,
  y: number,
  w: number,
  h: number,
  config: GradientConfig,
  baseId: string = 'grad'
): SlideElement[] {
  const slices = config.slices || 10;
  const elements: SlideElement[] = [];
  const { direction, stops } = config;

  // Ensure we have at least 2 stops
  if (stops.length < 2) {
    // Single color, just return one rectangle
    return [{
      id: id(baseId),
      type: 'shape',
      x, y, w, h,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: stops[0]?.color || 'CCCCCC',
        rectRadius: 0.08,
      },
      fill: stops[0]?.color || 'CCCCCC',
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius: 0.08,
      semantic: { role: 'decorative', weight: 'structural' },
    }];
  }

  for (let i = 0; i < slices; i++) {
    const t = i / (slices - 1); // 0 to 1
    const position = t * 100; // 0 to 100
    const color = getColorAtPosition(stops, position);

    let sliceX = x;
    let sliceY = y;
    let sliceW = w;
    let sliceH = h;

    switch (direction) {
      case 'horizontal':
        // Each slice is a vertical strip
        sliceW = w / slices;
        sliceX = x + (w * t) - (sliceW / 2);
        // Clamp to bounds
        sliceX = Math.max(x, Math.min(sliceX, x + w - sliceW));
        break;

      case 'vertical':
        // Each slice is a horizontal strip
        sliceH = h / slices;
        sliceY = y + (h * t) - (sliceH / 2);
        sliceY = Math.max(y, Math.min(sliceY, y + h - sliceH));
        break;

      case 'diagonal-down':
        // Diagonal strips (approximated with overlapping rectangles)
        sliceW = w * 0.7;
        sliceH = h * 0.7;
        sliceX = x + (w - sliceW) * t;
        sliceY = y + (h - sliceH) * t;
        break;

      case 'diagonal-up':
        sliceW = w * 0.7;
        sliceH = h * 0.7;
        sliceX = x + (w - sliceW) * t;
        sliceY = y + h - sliceH - (h - sliceH) * t;
        break;

      case 'radial':
        // Concentric rectangles from outside in
        const scale = 1 - (t * 0.8); // 1.0 down to 0.2
        sliceW = w * scale;
        sliceH = h * scale;
        sliceX = x + (w - sliceW) / 2;
        sliceY = y + (h - sliceH) / 2;
        break;
    }

    // Calculate opacity for smooth blending
    // Outer slices more transparent, inner slices more opaque
    let opacity = 1;
    if (direction === 'radial') {
      opacity = 0.3 + (t * 0.7); // Inner rings more opaque
    } else {
      opacity = 0.8 + (Math.sin(t * Math.PI) * 0.2); // Slightly boost middle
    }

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: sliceX,
      y: sliceY,
      w: sliceW,
      h: sliceH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: color,
        opacity,
        rectRadius: direction === 'radial' ? 0.04 : 0,
      },
      fill: color,
      opacity,
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius: direction === 'radial' ? 0.04 : 0,
      semantic: { role: 'decorative', weight: 'structural' },
      hierarchy: { depth: 0, visual_priority: 0.1, reading_order: 0 },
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
  return buildGradientStack(x, y, w, h, {
    stops: [
      { color: colorA, position: 0 },
      { color: colorB, position: 100 },
    ],
    direction,
    slices: 10,
  }, baseId);
}

/**
 * Create a three-color gradient (useful for glow effects)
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
  return buildGradientStack(x, y, w, h, {
    stops: [
      { color: colorA, position: 0 },
      { color: colorB, position: 50 },
      { color: colorC, position: 100 },
    ],
    direction,
    slices: 12,
  }, baseId);
}

/**
 * Create a gradient card background
 * Combines gradient fill with rounded corners simulation
 */
export function buildGradientCard(
  x: number,
  y: number,
  w: number,
  h: number,
  colorA: string,
  colorB: string,
  direction: GradientDirection = 'diagonal-down',
  cornerRadius: number = 0.12,
  baseId: string = 'card'
): SlideElement[] {
  const elements: SlideElement[] = [];

  // Background shape with rounded corners (solid color as base)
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

  // Overlay gradient slices (slightly inset to not overflow rounded corners)
  const inset = 0.02;
  const gradientElements = buildGradientStack(
    x + inset,
    y + inset,
    w - (inset * 2),
    h - (inset * 2),
    {
      stops: [
        { color: colorA, position: 0 },
        { color: colorB, position: 100 },
      ],
      direction,
      slices: 8,
    },
    `${baseId}_grad`
  );

  // Reduce opacity of gradient overlays
  gradientElements.forEach(el => {
    el.opacity = (el.opacity || 1) * 0.6;
  });

  elements.push(...gradientElements);

  return elements;
}

/**
 * Create a glossy/sheen effect overlay
 * Adds a subtle highlight across the top portion of a shape
 */
export function buildGlossOverlay(
  x: number,
  y: number,
  w: number,
  h: number,
  baseId: string = 'gloss'
): SlideElement[] {
  // Top highlight (white, low opacity)
  return [{
    id: id(`${baseId}_highlight`),
    type: 'shape',
    x,
    y,
    w,
    h: h * 0.4, // Top 40%
    props: {
      shape: 'RECTANGLE',
      fill: 'FFFFFF',
      opacity: 0.15,
    },
    fill: 'FFFFFF',
    opacity: 0.15,
    shapeType: 'RECTANGLE',
    semantic: { role: 'decorative', weight: 'decorative' },
  }];
}
