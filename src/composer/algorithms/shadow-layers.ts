/**
 * Multi-Layer Shadow System
 *
 * Creates realistic depth with multiple shadow layers:
 * - Ambient shadow (soft, wide blur)
 * - Direct shadow (harder, offset)
 * - Contact shadow (tight, at base)
 */

import type { SlideElement } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;

/**
 * Shadow layer configuration
 */
export interface ShadowLayer {
  blur: number;     // blur radius in inches
  offsetX: number;  // horizontal offset
  offsetY: number;  // vertical offset
  opacity: number;  // 0-1
  spread?: number;  // size increase (can be negative)
  color?: string;   // hex color (default: 000000)
}

/**
 * Predefined shadow presets for different elevation levels
 */
export const SHADOW_LAYERS = {
  /** Flat element, no shadow */
  E0: [],

  /** Subtle elevation (cards resting on surface) */
  E1: [
    { blur: 0.02, offsetX: 0, offsetY: 0.01, opacity: 0.08, spread: 0 },
    { blur: 0.04, offsetX: 0, offsetY: 0.02, opacity: 0.12, spread: 0.01 },
  ],

  /** Standard elevation (raised cards, buttons) */
  E2: [
    { blur: 0.03, offsetX: 0, offsetY: 0.01, opacity: 0.06, spread: 0 },
    { blur: 0.06, offsetX: 0, offsetY: 0.03, opacity: 0.10, spread: 0.01 },
    { blur: 0.12, offsetX: 0, offsetY: 0.06, opacity: 0.08, spread: 0.02 },
  ],

  /** High elevation (floating panels, modals) */
  E3: [
    { blur: 0.02, offsetX: 0, offsetY: 0.01, opacity: 0.04, spread: 0 },
    { blur: 0.08, offsetX: 0, offsetY: 0.04, opacity: 0.08, spread: 0.01 },
    { blur: 0.16, offsetX: 0, offsetY: 0.08, opacity: 0.10, spread: 0.02 },
    { blur: 0.24, offsetX: 0, offsetY: 0.12, opacity: 0.06, spread: 0.03 },
  ],

  /** Dramatic elevation (hero elements) */
  E4: [
    { blur: 0.03, offsetX: 0, offsetY: 0.015, opacity: 0.05, spread: 0 },
    { blur: 0.10, offsetX: 0, offsetY: 0.05, opacity: 0.08, spread: 0.02 },
    { blur: 0.20, offsetX: 0, offsetY: 0.10, opacity: 0.10, spread: 0.03 },
    { blur: 0.32, offsetX: 0, offsetY: 0.16, opacity: 0.08, spread: 0.04 },
    { blur: 0.48, offsetX: 0, offsetY: 0.24, opacity: 0.05, spread: 0.06 },
  ],

  /** Glow effect (positive highlight) */
  GLOW: [
    { blur: 0.08, offsetX: 0, offsetY: 0, opacity: 0.20, spread: 0.02, color: '4F46E5' },
    { blur: 0.16, offsetX: 0, offsetY: 0, opacity: 0.15, spread: 0.04, color: '4F46E5' },
    { blur: 0.24, offsetX: 0, offsetY: 0, opacity: 0.10, spread: 0.06, color: '4F46E5' },
  ],

  /** Inset shadow (pressed state) */
  INSET: [
    { blur: 0.02, offsetX: 0, offsetY: -0.01, opacity: 0.10, spread: -0.01 },
    { blur: 0.04, offsetX: 0, offsetY: -0.02, opacity: 0.08, spread: -0.02 },
  ],
} as const;

export type ShadowPresetName = keyof typeof SHADOW_LAYERS;

/**
 * Build shadow elements for a shape
 * Creates multiple semi-transparent shapes behind the main element
 *
 * @param x - X position of main shape
 * @param y - Y position of main shape
 * @param w - Width of main shape
 * @param h - Height of main shape
 * @param preset - Shadow preset name or custom layers
 * @param cornerRadius - Corner radius of shape
 * @param baseId - Base ID prefix
 * @returns Array of shadow SlideElements (render these BEFORE the main shape)
 */
export function buildShadowLayers(
  x: number,
  y: number,
  w: number,
  h: number,
  preset: ShadowPresetName | ShadowLayer[],
  cornerRadius: number = 0,
  baseId: string = 'shadow'
): SlideElement[] {
  const layers = typeof preset === 'string' ? SHADOW_LAYERS[preset] : preset;

  if (!layers || layers.length === 0) {
    return [];
  }

  const elements: SlideElement[] = [];

  // Render shadows from outermost (largest blur) to innermost
  // Sort by blur descending so outer shadows render first
  // Cast to ShadowLayer[] to handle readonly arrays from presets
  const sortedLayers = ([...layers] as ShadowLayer[]).sort((a, b) => b.blur - a.blur);

  sortedLayers.forEach((layer, index) => {
    const spread = layer.spread || 0;
    const shadowColor = layer.color || '000000';

    const shadowX = x + layer.offsetX - spread;
    const shadowY = y + layer.offsetY - spread;
    const shadowW = w + (spread * 2);
    const shadowH = h + (spread * 2);

    // Adjust corner radius proportionally
    const shadowRadius = cornerRadius > 0
      ? cornerRadius + spread
      : 0;

    elements.push({
      id: id(`${baseId}_${index}`),
      type: 'shape',
      x: shadowX,
      y: shadowY,
      w: shadowW,
      h: shadowH,
      props: {
        shape: cornerRadius > 0 ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
        fill: shadowColor,
        opacity: layer.opacity,
        rectRadius: shadowRadius,
      },
      fill: shadowColor,
      opacity: layer.opacity,
      shapeType: cornerRadius > 0 ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
      cornerRadius: shadowRadius,
      semantic: { role: 'decorative', weight: 'decorative' },
      hierarchy: { depth: 0, visual_priority: 0, reading_order: 0 },
    });
  });

  return elements;
}

/**
 * Build a colored glow around an element
 *
 * @param x - X position
 * @param y - Y position
 * @param w - Width
 * @param h - Height
 * @param color - Glow color (hex without #)
 * @param intensity - Glow intensity (0.5 = subtle, 1 = normal, 2 = strong)
 * @param cornerRadius - Corner radius
 * @param baseId - Base ID prefix
 */
export function buildGlow(
  x: number,
  y: number,
  w: number,
  h: number,
  color: string,
  intensity: number = 1,
  cornerRadius: number = 0,
  baseId: string = 'glow'
): SlideElement[] {
  const layers: ShadowLayer[] = [
    { blur: 0.06 * intensity, offsetX: 0, offsetY: 0, opacity: 0.25 * intensity, spread: 0.02 * intensity, color },
    { blur: 0.12 * intensity, offsetX: 0, offsetY: 0, opacity: 0.18 * intensity, spread: 0.04 * intensity, color },
    { blur: 0.20 * intensity, offsetX: 0, offsetY: 0, opacity: 0.12 * intensity, spread: 0.06 * intensity, color },
  ];

  return buildShadowLayers(x, y, w, h, layers, cornerRadius, baseId);
}

/**
 * Build a directional shadow (light source from specific angle)
 *
 * @param x - X position
 * @param y - Y position
 * @param w - Width
 * @param h - Height
 * @param angle - Light source angle in degrees (0 = top, 90 = right, 180 = bottom, 270 = left)
 * @param elevation - Shadow intensity (1-4)
 * @param cornerRadius - Corner radius
 * @param baseId - Base ID prefix
 */
export function buildDirectionalShadow(
  x: number,
  y: number,
  w: number,
  h: number,
  angle: number = 135, // Default: light from top-left
  elevation: number = 2,
  cornerRadius: number = 0,
  baseId: string = 'shadow'
): SlideElement[] {
  // Convert angle to radians and calculate offset direction
  const radians = (angle - 90) * (Math.PI / 180); // Adjust so 0 = top
  const baseOffset = 0.03 * elevation;

  const offsetX = Math.cos(radians) * baseOffset;
  const offsetY = Math.sin(radians) * baseOffset;

  const layers: ShadowLayer[] = [];

  // Create layers based on elevation
  for (let i = 1; i <= elevation + 1; i++) {
    const scale = i / (elevation + 1);
    layers.push({
      blur: 0.04 * i * elevation,
      offsetX: offsetX * scale * 2,
      offsetY: offsetY * scale * 2,
      opacity: 0.15 / i,
      spread: 0.01 * i,
    });
  }

  return buildShadowLayers(x, y, w, h, layers, cornerRadius, baseId);
}

/**
 * Build contact shadow (tight shadow at base of element)
 * Creates grounding effect
 */
export function buildContactShadow(
  x: number,
  y: number,
  w: number,
  h: number,
  baseId: string = 'contact'
): SlideElement[] {
  // Ellipse at base of element
  const shadowW = w * 0.9;
  const shadowH = 0.04;
  const shadowX = x + (w - shadowW) / 2;
  const shadowY = y + h - 0.01;

  return [{
    id: id(`${baseId}_contact`),
    type: 'shape',
    x: shadowX,
    y: shadowY,
    w: shadowW,
    h: shadowH,
    props: {
      shape: 'OVAL',
      fill: '000000',
      opacity: 0.15,
    },
    fill: '000000',
    opacity: 0.15,
    shapeType: 'OVAL',
    semantic: { role: 'decorative', weight: 'decorative' },
  }];
}
