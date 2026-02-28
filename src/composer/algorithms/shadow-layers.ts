/**
 * Shadow System - Multi-layer shadows via backing rectangles
 *
 * pptxgenjs only supports one shadow per shape. We fake layered shadows
 * (Apple/Google-style) by placing invisible backing rects behind the content
 * element, each carrying its own shadow pass.
 *
 * THREE ELEVATION LEVELS:
 *   E1 - Cards, tags           (tight crisp + wide diffuse)
 *   E2 - Hero cards, stat blocks (tight + medium + ambient)
 *   E3 - CTA buttons, floating  (tight + wide + colored glow)
 */

import type { SlideElement } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;

/**
 * Shadow layer configuration
 */
export interface ShadowLayer {
  blur: number;     // blur radius in points
  offsetX: number;  // horizontal offset in inches
  offsetY: number;  // vertical offset in inches
  opacity: number;  // 0-1
  spread?: number;  // size increase in inches
  color?: string;   // hex color without # (default: 000000)
}

/**
 * Shadow elevation type
 */
export type ShadowElevation = 1 | 2 | 3;

/**
 * Predefined shadow presets for different elevation levels
 */
export const SHADOW_LAYERS = {
  /** Flat element, no shadow */
  E0: [],

  /** Subtle elevation (cards resting on surface) */
  E1: [
    { blur: 4, offsetX: 0, offsetY: 0.01, opacity: 0.06, spread: 0, color: '000000' },
    { blur: 10, offsetX: 0.02, offsetY: 0.03, opacity: 0.04, spread: 0, color: '000000' },
  ],

  /** Standard elevation (raised cards, stat blocks) */
  E2: [
    { blur: 3, offsetX: 0, offsetY: 0.01, opacity: 0.08, spread: 0, color: '000000' },
    { blur: 8, offsetX: 0.01, offsetY: 0.04, opacity: 0.05, spread: 0, color: '000000' },
    { blur: 14, offsetX: 0.02, offsetY: 0.06, opacity: 0.03, spread: 0, color: '000000' },
  ],

  /** High elevation (floating panels, CTA buttons) */
  E3: [
    { blur: 4, offsetX: 0, offsetY: 0.02, opacity: 0.10, spread: 0, color: '000000' },
    { blur: 12, offsetX: 0.02, offsetY: 0.05, opacity: 0.04, spread: 0, color: '000000' },
    { blur: 15, offsetX: 0, offsetY: 0.04, opacity: 0.15, spread: 0, color: 'ACCENT' },
  ],

  /** Dramatic elevation (hero elements) */
  E4: [
    { blur: 6, offsetX: 0, offsetY: 0.02, opacity: 0.12, spread: 0, color: '000000' },
    { blur: 16, offsetX: 0.02, offsetY: 0.06, opacity: 0.06, spread: 0, color: '000000' },
    { blur: 24, offsetX: 0.03, offsetY: 0.08, opacity: 0.04, spread: 0, color: '000000' },
  ],

  /** Glow effect (positive highlight) */
  GLOW: [
    { blur: 8, offsetX: 0, offsetY: 0, opacity: 0.20, spread: 0.02, color: '4F46E5' },
    { blur: 16, offsetX: 0, offsetY: 0, opacity: 0.15, spread: 0.04, color: '4F46E5' },
    { blur: 24, offsetX: 0, offsetY: 0, opacity: 0.10, spread: 0.06, color: '4F46E5' },
  ],

  /** Inset shadow (pressed state) */
  INSET: [
    { blur: 4, offsetX: 0, offsetY: -0.01, opacity: 0.10, spread: 0, color: '000000' },
  ],
} as const;

// Elevation presets mapping
export const ELEVATION_PRESETS: Record<ShadowElevation, readonly ShadowLayer[]> = {
  1: SHADOW_LAYERS.E1,
  2: SHADOW_LAYERS.E2,
  3: SHADOW_LAYERS.E3,
};

// Legacy alias
export const SHADOW_PRESETS = SHADOW_LAYERS;

export type ShadowPresetName = keyof typeof SHADOW_LAYERS;

/**
 * Apply a shadow elevation to an element.
 *
 * Returns the original element PLUS backing rectangles that carry
 * the additional shadow layers. The backing rects are invisible
 * (fill matches slide background) — only their shadows are visible.
 *
 * @param element      The content element (card, button, etc.)
 * @param level        1 | 2 | 3
 * @param slideBgColor Hex of the slide background — backing rects get this fill
 * @param accentColor  Hex accent for elevation-3 colored glow (optional)
 * @returns Array: [backing rects..., original element]
 */
export function applyShadowElevation(
  element: SlideElement,
  level: ShadowElevation,
  slideBgColor: string,
  accentColor: string = '7C3AED'
): SlideElement[] {
  const layers = ELEVATION_PRESETS[level];
  const result: SlideElement[] = [];

  if (!layers || layers.length === 0) {
    return [element];
  }

  // The FIRST layer's shadow goes on the actual element
  const primaryShadow = layers[0];
  const elementWithShadow: SlideElement = {
    ...element,
    props: {
      ...(element.props || {}),
      shadow: {
        type: 'outer',
        blur: primaryShadow.blur,
        offset: primaryShadow.offsetY * 72, // inches → points
        opacity: primaryShadow.opacity,
        color: primaryShadow.color || '000000',
        angle: 270, // below
      },
    },
  };

  // Additional layers get backing rectangles
  for (let i = 1; i < layers.length; i++) {
    const layer = layers[i];
    const shadowColor = layer.color === 'ACCENT' ? accentColor : (layer.color || '000000');

    const backing: SlideElement = {
      id: id(`${element.id}_shadow_${i}`),
      type: 'shape',
      x: element.x + layer.offsetX,
      y: element.y + layer.offsetY,
      w: element.w,
      h: element.h,
      props: {
        shape: (element.props as any)?.shape || 'ROUNDED_RECTANGLE',
        fill: slideBgColor,
        rectRadius: element.cornerRadius || 0.12,
        shadow: {
          type: 'outer',
          blur: layer.blur,
          offset: layer.offsetY * 72,
          opacity: layer.opacity,
          color: shadowColor,
          angle: 270,
        },
      },
      fill: slideBgColor,
      shapeType: (element.shapeType as any) || 'ROUNDED_RECTANGLE',
      cornerRadius: element.cornerRadius || 0.12,
      semantic: { role: 'decorative', weight: 'decorative' },
    };

    result.push(backing);
  }

  // Original element (with primary shadow) goes last = on top
  result.push(elementWithShadow);
  return result;
}

/**
 * Build shadow layer elements for a shape
 * Creates multiple semi-transparent shapes behind the main element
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
  const sortedLayers = ([...layers] as ShadowLayer[]).sort((a, b) => b.blur - a.blur);

  sortedLayers.forEach((layer, index) => {
    const spread = layer.spread || 0;
    const shadowColor = layer.color || '000000';

    const shadowX = x + layer.offsetX - spread;
    const shadowY = y + layer.offsetY - spread;
    const shadowW = w + (spread * 2);
    const shadowH = h + (spread * 2);
    const shadowRadius = cornerRadius > 0 ? cornerRadius + spread : 0;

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
    { blur: 8 * intensity, offsetX: 0, offsetY: 0, opacity: 0.25 * intensity, spread: 0.02 * intensity, color },
    { blur: 16 * intensity, offsetX: 0, offsetY: 0, opacity: 0.18 * intensity, spread: 0.04 * intensity, color },
    { blur: 24 * intensity, offsetX: 0, offsetY: 0, opacity: 0.12 * intensity, spread: 0.06 * intensity, color },
  ];

  return buildShadowLayers(x, y, w, h, layers, cornerRadius, baseId);
}

/**
 * Auto-apply shadow based on an element's semantic role
 */
export function autoShadow(
  element: SlideElement,
  slideBgColor: string,
  accentColor?: string
): SlideElement[] {
  const role = element.semantic?.role;
  const weight = element.semantic?.weight;

  let elevation: ShadowElevation | null = null;

  if (role === 'cta_button' || role === 'badge' || weight === 'primary') {
    elevation = 3;
  } else if (role === 'container' || role === 'content_card' || role === 'kpi_card') {
    elevation = 2;
  } else if (element.type === 'card') {
    elevation = 1;
  }

  if (!elevation) {
    return [element];
  }

  return applyShadowElevation(element, elevation, slideBgColor, accentColor);
}

/**
 * Quick shadow for stat/hero cards — elevation 2.
 */
export function heroCardShadow(
  card: SlideElement,
  slideBgColor: string
): SlideElement[] {
  return applyShadowElevation(card, 2, slideBgColor);
}

/**
 * Build contact shadow (tight shadow at base of element)
 */
export function buildContactShadow(
  x: number,
  y: number,
  w: number,
  h: number,
  baseId: string = 'contact'
): SlideElement[] {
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
