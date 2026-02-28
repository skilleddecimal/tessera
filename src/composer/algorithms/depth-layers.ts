/**
 * Depth Layering System (Z-Layers)
 *
 * Manages visual depth and element ordering for consistent
 * layering across all slide compositions.
 *
 * Z-Layer hierarchy:
 * - 0: Background (patterns, watermarks)
 * - 1: Surface (cards, containers)
 * - 2: Content (text, icons, data)
 * - 3: Floating (tooltips, badges, emphasis)
 * - 4: Overlay (modals, overlays)
 */

import type { SlideElement, SemanticRole } from '../../types/index.js';
import { SHADOW_LAYERS, buildShadowLayers, type ShadowPresetName } from './shadow-layers.js';

/**
 * Z-layer levels
 */
export const Z_LAYER = {
  BACKGROUND: 0,
  SURFACE: 1,
  CONTENT: 2,
  FLOATING: 3,
  OVERLAY: 4,
} as const;

export type ZLayerLevel = typeof Z_LAYER[keyof typeof Z_LAYER];

/**
 * Layer configuration for each z-level
 */
export interface LayerConfig {
  /** Z-layer level */
  zLevel: ZLayerLevel;
  /** Shadow preset to apply */
  shadow: ShadowPresetName;
  /** Scale factor (for floating/overlay) */
  scale?: number;
  /** Blur amount for background */
  blur?: number;
}

/**
 * Default layer configurations
 */
export const LAYER_CONFIGS: Record<ZLayerLevel, LayerConfig> = {
  [Z_LAYER.BACKGROUND]: {
    zLevel: Z_LAYER.BACKGROUND,
    shadow: 'E0',
    blur: 0,
  },
  [Z_LAYER.SURFACE]: {
    zLevel: Z_LAYER.SURFACE,
    shadow: 'E1',
  },
  [Z_LAYER.CONTENT]: {
    zLevel: Z_LAYER.CONTENT,
    shadow: 'E2',
  },
  [Z_LAYER.FLOATING]: {
    zLevel: Z_LAYER.FLOATING,
    shadow: 'E3',
    scale: 1.02,
  },
  [Z_LAYER.OVERLAY]: {
    zLevel: Z_LAYER.OVERLAY,
    shadow: 'E4',
    scale: 1.05,
  },
};

/**
 * Map semantic roles to z-layers
 */
const ROLE_TO_ZLAYER: Partial<Record<SemanticRole, ZLayerLevel>> = {
  // Background layer
  'background': Z_LAYER.BACKGROUND,
  'background_shape': Z_LAYER.BACKGROUND,
  'decorative': Z_LAYER.BACKGROUND,
  'grid_background': Z_LAYER.BACKGROUND,
  'decorative_line': Z_LAYER.BACKGROUND,

  // Surface layer
  'container': Z_LAYER.SURFACE,
  'content_card': Z_LAYER.SURFACE,
  'card_title': Z_LAYER.SURFACE,
  'card_body': Z_LAYER.SURFACE,
  'section_divider': Z_LAYER.SURFACE,
  'table_background': Z_LAYER.SURFACE,
  'chart_background': Z_LAYER.SURFACE,

  // Content layer
  'slide_title': Z_LAYER.CONTENT,
  'subtitle': Z_LAYER.CONTENT,
  'body_text': Z_LAYER.CONTENT,
  'hero_stat': Z_LAYER.CONTENT,
  'feature': Z_LAYER.CONTENT,
  'process_step': Z_LAYER.CONTENT,
  'quote': Z_LAYER.CONTENT,
  'icon': Z_LAYER.CONTENT,
  'data_bar': Z_LAYER.CONTENT,
  'data_point': Z_LAYER.CONTENT,

  // Floating layer
  'badge': Z_LAYER.FLOATING,
  'tag_pill': Z_LAYER.FLOATING,
  'kpi_card': Z_LAYER.FLOATING,
  'cta_button': Z_LAYER.FLOATING,
  'milestone_marker': Z_LAYER.FLOATING,
  'trend_indicator': Z_LAYER.FLOATING,

  // Overlay layer
  'overlay': Z_LAYER.OVERLAY,
};

/**
 * Get the z-layer for an element based on its semantic role
 */
export function getZLayer(element: SlideElement): ZLayerLevel {
  if (element.semantic?.role && element.semantic.role in ROLE_TO_ZLAYER) {
    return ROLE_TO_ZLAYER[element.semantic.role] || Z_LAYER.CONTENT;
  }

  // Default based on element type
  switch (element.type) {
    case 'shape':
      return Z_LAYER.SURFACE;
    case 'text':
      return Z_LAYER.CONTENT;
    case 'icon':
      return Z_LAYER.CONTENT;
    case 'card':
      return Z_LAYER.SURFACE;
    case 'badge':
      return Z_LAYER.FLOATING;
    default:
      return Z_LAYER.CONTENT;
  }
}

/**
 * Sort elements by z-layer for proper rendering order
 */
export function sortByZLayer(elements: SlideElement[]): SlideElement[] {
  return [...elements].sort((a, b) => {
    const zLayerA = getZLayer(a);
    const zLayerB = getZLayer(b);

    if (zLayerA !== zLayerB) {
      return zLayerA - zLayerB;
    }

    // Within same layer, sort by hierarchy depth
    const depthA = a.hierarchy?.depth ?? 0;
    const depthB = b.hierarchy?.depth ?? 0;

    return depthA - depthB;
  });
}

/**
 * Group elements by z-layer
 */
export function groupByZLayer(elements: SlideElement[]): Map<ZLayerLevel, SlideElement[]> {
  const groups = new Map<ZLayerLevel, SlideElement[]>();

  // Initialize all layers
  for (const level of Object.values(Z_LAYER)) {
    groups.set(level, []);
  }

  // Assign elements to layers
  for (const element of elements) {
    const zLayer = getZLayer(element);
    groups.get(zLayer)!.push(element);
  }

  return groups;
}

/**
 * Apply z-layer properties to an element
 * Sets appropriate shadow and visual properties based on layer
 */
export function applyZLayerProperties(
  element: SlideElement,
  zLayer?: ZLayerLevel
): SlideElement {
  const layer = zLayer ?? getZLayer(element);
  const config = LAYER_CONFIGS[layer];

  // Update hierarchy with z-layer info
  const updatedElement = {
    ...element,
    hierarchy: {
      ...element.hierarchy,
      depth: layer,
      visual_priority: element.hierarchy?.visual_priority ?? (1 - (layer / 4)),
      reading_order: element.hierarchy?.reading_order ?? 0,
    },
  };

  // Apply shadow based on layer
  if (config.shadow !== 'E0' && element.type === 'shape') {
    updatedElement.shadow = true;
  }

  return updatedElement;
}

/**
 * Build elements with shadow layers based on z-depth
 * Returns elements in correct render order (shadows first, then main elements)
 */
export function buildWithDepth(
  elements: SlideElement[],
  options: {
    includeShadows?: boolean;
    floatingScale?: number;
  } = {}
): SlideElement[] {
  const { includeShadows = true, floatingScale = 1.02 } = options;
  const result: SlideElement[] = [];
  const grouped = groupByZLayer(elements);

  // Process each z-layer in order
  for (const level of [Z_LAYER.BACKGROUND, Z_LAYER.SURFACE, Z_LAYER.CONTENT, Z_LAYER.FLOATING, Z_LAYER.OVERLAY]) {
    const layerElements = grouped.get(level) || [];
    const config = LAYER_CONFIGS[level];

    for (const element of layerElements) {
      // Add shadow elements first (if applicable)
      if (includeShadows && config.shadow !== 'E0' && element.type === 'shape') {
        const shadowElements = buildShadowLayers(
          element.x,
          element.y,
          element.w,
          element.h,
          config.shadow,
          element.cornerRadius || 0,
          `${element.id}_shadow`
        );
        result.push(...shadowElements);
      }

      // Apply any scale transform for floating elements
      let scaledElement = element;
      if (config.scale && config.scale !== 1) {
        const scale = config.scale;
        const centerX = element.x + element.w / 2;
        const centerY = element.y + element.h / 2;
        const newW = element.w * scale;
        const newH = element.h * scale;

        scaledElement = {
          ...element,
          x: centerX - newW / 2,
          y: centerY - newH / 2,
          w: newW,
          h: newH,
        };
      }

      // Apply z-layer properties and add to result
      result.push(applyZLayerProperties(scaledElement, level));
    }
  }

  return result;
}

/**
 * Elevate an element to a higher z-layer
 */
export function elevate(
  element: SlideElement,
  targetLayer: ZLayerLevel
): SlideElement {
  return applyZLayerProperties(element, targetLayer);
}

/**
 * Create a dimmed background overlay
 * Useful for modal/focus effects
 */
export function createDimOverlay(
  opacity: number = 0.5,
  color: string = '000000'
): SlideElement {
  return {
    id: 'dim_overlay',
    type: 'shape',
    x: 0,
    y: 0,
    w: 10, // Full slide width
    h: 5.625, // Full slide height
    props: {
      shape: 'RECTANGLE',
      fill: color,
      opacity,
    },
    fill: color,
    opacity,
    shapeType: 'RECTANGLE',
    semantic: { role: 'overlay', weight: 'structural' },
    hierarchy: { depth: Z_LAYER.OVERLAY - 0.5, visual_priority: 0.1, reading_order: 999 },
  };
}

/**
 * Calculate visual priority based on z-layer and element type
 */
export function calculateVisualPriority(element: SlideElement): number {
  const zLayer = getZLayer(element);

  // Base priority from z-layer (inverted: higher layer = lower priority number = rendered first)
  let priority = (4 - zLayer) / 4;

  // Adjust based on semantic weight
  if (element.semantic?.weight === 'primary') {
    priority += 0.15;
  } else if (element.semantic?.weight === 'secondary') {
    priority += 0.10;
  } else if (element.semantic?.weight === 'decorative') {
    priority -= 0.10;
  }

  return Math.max(0, Math.min(1, priority));
}
