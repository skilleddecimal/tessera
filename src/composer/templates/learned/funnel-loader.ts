/**
 * Funnel Loader - Runtime loader for learned funnel styles.
 *
 * This module:
 * 1. Loads learned funnel styles from JSON config
 * 2. Provides style selection that prioritizes learned styles
 * 3. Renders learned funnels using extracted layout rules
 */

import type { SlideElement, SlideNarrative, PresentationMetadata, TextProps } from '../../../types/index.js';
import { SLIDE } from '../../../design-system/spacing.js';
import { interpolateColor } from '../../../utils/color.js';
import type {
  LearnedStyle,
  LearnedFunnelStyle,
  LearnedComponent,
  LayoutRules,
  ComponentRole,
  ShapeSelectionResult,
} from './learned-style-types.js';
import {
  selectShapeForTemplate,
  loadLearnedShapes,
  pointsToSvgPath,
  TEMPLATE_DEFAULT_SHAPES,
} from './shape-selector.js';

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Styles Cache
// ═══════════════════════════════════════════════════════════════════════════════

let learnedFunnelStyles: LearnedFunnelStyle[] = [];
let stylesLoaded = false;

/**
 * Load learned funnel styles from the API or JSON file.
 */
export async function loadLearnedFunnelStyles(): Promise<LearnedFunnelStyle[]> {
  if (stylesLoaded && learnedFunnelStyles.length > 0) {
    return learnedFunnelStyles;
  }

  try {
    const apiUrl = process.env.API_URL || 'http://localhost:8000';
    const response = await fetch(`${apiUrl}/api/learned-templates/funnel/styles`);

    if (!response.ok) {
      console.warn(`[FunnelLoader] Failed to load learned styles: ${response.status}`);
      return [];
    }

    const styles = await response.json() as LearnedFunnelStyle[];
    learnedFunnelStyles = styles;
    stylesLoaded = true;
    return styles;
  } catch (error) {
    console.warn('[FunnelLoader] Error loading learned styles:', error);
    return [];
  }
}

/**
 * Get cached learned funnel styles (synchronous).
 * Call loadLearnedFunnelStyles() first to populate the cache.
 */
export function getLearnedFunnelStyles(): LearnedFunnelStyle[] {
  return learnedFunnelStyles;
}

/**
 * Clear the learned styles cache.
 */
export function clearLearnedStylesCache(): void {
  learnedFunnelStyles = [];
  stylesLoaded = false;
}

/**
 * Register a learned style directly (for testing or manual loading).
 */
export function registerLearnedStyle(style: LearnedFunnelStyle): void {
  const existingIndex = learnedFunnelStyles.findIndex(s => s.id === style.id);
  if (existingIndex >= 0) {
    learnedFunnelStyles[existingIndex] = style;
  } else {
    learnedFunnelStyles.push(style);
  }
  stylesLoaded = true;
}

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Style Selection
// ═══════════════════════════════════════════════════════════════════════════════

interface ParsedStage {
  label: string;
  value: string;
  numericValue: number;
  isPercentage: boolean;
}

/**
 * Find the best learned style for a given context.
 *
 * @param title - Slide title
 * @param stages - Parsed stages
 * @returns Best matching learned style, or undefined if none suitable
 */
export function findBestLearnedStyle(
  title: string,
  subtitle: string | undefined,
  stages: ParsedStage[]
): LearnedFunnelStyle | undefined {
  const styles = getLearnedFunnelStyles();

  if (styles.length === 0) {
    return undefined;
  }

  // Combine text for keyword matching
  const text = [
    title,
    subtitle || '',
    ...stages.map(s => s.label),
  ].join(' ').toLowerCase();

  // Check if data is primarily percentages
  const percentageCount = stages.filter(s => s.isPercentage).length;
  const hasPercentages = percentageCount > stages.length / 2;

  // Score each style
  const scored: Array<{ style: LearnedFunnelStyle; score: number }> = [];

  for (const style of styles) {
    let score = 0;

    // Keyword matching (3 points per exact word, 1 point per partial match)
    for (const keyword of style.keywords) {
      const regex = new RegExp(`\\b${keyword}\\b`, 'i');
      if (regex.test(text)) {
        score += 3;
      } else if (text.includes(keyword.toLowerCase())) {
        score += 1;
      }
    }

    // Stage count preference (2 points if in ideal range)
    if (stages.length >= style.idealStages.min && stages.length <= style.idealStages.max) {
      score += 2;
    } else if (stages.length < style.idealStages.min || stages.length > style.idealStages.max) {
      // Penalize if stage count is far off
      const diff = Math.abs(stages.length - (style.idealStages.min + style.idealStages.max) / 2);
      score -= diff * 0.5;
    }

    // Percentage preference match (2 points)
    if (style.prefersPercentages === hasPercentages) {
      score += 2;
    }

    // Boost for higher source confidence
    if (style.sourceInfo?.confidence) {
      score += style.sourceInfo.confidence * 2;
    }

    scored.push({ style, score });
  }

  // Sort by score descending
  scored.sort((a, b) => b.score - a.score);

  // Return best match if score is positive
  return scored[0]?.score > 0 ? scored[0].style : undefined;
}

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Style Rendering
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Render a funnel using a learned style configuration.
 */
export function renderLearnedFunnelStyle(
  learnedStyle: LearnedFunnelStyle,
  slide: SlideNarrative,
  meta: PresentationMetadata,
  stages: ParsedStage[]
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `funnel_${String(nextId++).padStart(3, '0')}`;

  const layout = learnedStyle.layout;
  const n = stages.length;

  // Calculate scaling factors based on original vs current stage count
  const originalStageCount = layout.stageCount || n;
  const stageCountRatio = n / originalStageCount;

  // Extract color palette
  const colorPalette = layout.colorPalette || [
    P.accent.replace('#', ''),
    P.primary.replace('#', ''),
  ];
  const startColor = colorPalette[0];
  const endColor = colorPalette[colorPalette.length - 1];

  // ─────────────────────────────────────────────────────────────────────────────
  // Title & Subtitle
  // ─────────────────────────────────────────────────────────────────────────────

  const titleComponent = learnedStyle.components.find(c => c.role === 'title');
  const subtitleComponent = learnedStyle.components.find(c => c.role === 'subtitle');

  if (slide.title) {
    const titleX = titleComponent?.absoluteX ?? SLIDE.MARGIN;
    const titleY = titleComponent?.absoluteY ?? 0.35;
    const titleW = titleComponent?.absoluteW ?? SLIDE.CONTENT_W;
    const titleH = titleComponent?.absoluteH ?? 0.5;
    const titleFontSize = titleComponent?.fontSize ?? 22;
    const titleColor = titleComponent?.fontColor ?? P.text;
    const titleAlign = titleComponent?.textAlign ?? 'center';

    elements.push({
      id: id(),
      type: 'text',
      x: titleX,
      y: titleY,
      w: titleW,
      h: titleH,
      props: {
        content: slide.title,
        fontSize: titleFontSize,
        fontFace: F.header,
        color: titleColor,
        bold: titleComponent?.bold ?? true,
        align: titleAlign,
        valign: titleComponent?.textValign ?? 'middle',
      } as TextProps,
      semantic: { role: 'slide_title', weight: 'primary' },
    });
  }

  if (slide.subtitle) {
    const subY = subtitleComponent?.absoluteY ?? (titleComponent?.absoluteY ?? 0.35) + (titleComponent?.absoluteH ?? 0.5) + 0.05;
    const subH = subtitleComponent?.absoluteH ?? 0.35;

    elements.push({
      id: id(),
      type: 'text',
      x: subtitleComponent?.absoluteX ?? SLIDE.MARGIN,
      y: subY,
      w: subtitleComponent?.absoluteW ?? SLIDE.CONTENT_W,
      h: subH,
      props: {
        content: slide.subtitle,
        fontSize: subtitleComponent?.fontSize ?? 11,
        fontFace: F.body,
        color: subtitleComponent?.fontColor ?? P.textMuted,
        align: subtitleComponent?.textAlign ?? 'center',
        valign: subtitleComponent?.textValign ?? 'middle',
      } as TextProps,
      semantic: { role: 'subtitle', weight: 'secondary' },
    });
  }

  // ─────────────────────────────────────────────────────────────────────────────
  // Stage Shapes
  // ─────────────────────────────────────────────────────────────────────────────

  // Get stage shape components from learned style (sorted by stageIndex)
  const stageShapes = learnedStyle.components
    .filter(c => c.role === 'stage_shape')
    .sort((a, b) => a.stageIndex - b.stageIndex);

  const stageLabels = learnedStyle.components
    .filter(c => c.role === 'stage_label')
    .sort((a, b) => a.stageIndex - b.stageIndex);

  // Calculate stage positions based on layout rules
  for (let i = 0; i < n; i++) {
    const stage = stages[i];
    const t = n > 1 ? i / (n - 1) : 0;

    // Get color for this stage
    const stageColor = getStageColor(layout, colorPalette, t, P);

    // Calculate position based on learned layout
    const position = calculateStagePosition(layout, i, n, stageShapes[i] || stageShapes[0]);

    // Render stage shape
    renderStageShape(
      elements,
      id,
      learnedStyle,
      stageShapes[i] || stageShapes[0],
      position,
      stageColor,
      F
    );

    // Render stage label
    const labelComponent = stageLabels[i] || stageLabels[0];
    renderStageLabel(
      elements,
      id,
      layout,
      labelComponent,
      position,
      stage,
      stageColor,
      F,
      P
    );
  }

  // ─────────────────────────────────────────────────────────────────────────────
  // Background (if defined)
  // ─────────────────────────────────────────────────────────────────────────────

  const bgComponent = learnedStyle.components.find(c => c.role === 'background');
  if (bgComponent) {
    const bgElement: SlideElement = {
      id: id(),
      type: 'shape',
      x: bgComponent.absoluteX,
      y: bgComponent.absoluteY,
      w: bgComponent.absoluteW,
      h: bgComponent.absoluteH,
      props: {
        shape: bgComponent.autoShapeType || 'RECTANGLE',
        fill: bgComponent.fillColor || P.bg,
      },
      fill: bgComponent.fillColor || P.bg,
      shapeType: bgComponent.autoShapeType || 'RECTANGLE',
      semantic: { role: 'background', weight: 'decorative' },
    };
    // Insert background at the beginning (behind other elements)
    elements.unshift(bgElement);
  }

  return elements;
}

// ═══════════════════════════════════════════════════════════════════════════════
// Helper Functions
// ═══════════════════════════════════════════════════════════════════════════════

interface StagePosition {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Calculate the position for a stage based on layout rules.
 */
function calculateStagePosition(
  layout: LayoutRules,
  stageIndex: number,
  totalStages: number,
  referenceComponent?: LearnedComponent
): StagePosition {
  const isVertical = layout.orientation === 'vertical';

  // If we have a reference component, use relative positioning
  if (referenceComponent) {
    // Scale based on stage count difference
    const originalStageCount = layout.stageCount || totalStages;
    const scaleFactor = originalStageCount / totalStages;

    // Calculate width/height with progression
    const widthScale = Math.pow(layout.widthProgression, stageIndex);
    const heightScale = Math.pow(layout.heightProgression, stageIndex);

    const baseW = referenceComponent.absoluteW * widthScale;
    const baseH = referenceComponent.absoluteH * (isVertical ? scaleFactor : heightScale);

    // Calculate position
    let x: number, y: number;

    if (isVertical) {
      // Vertical funnel - stages stack vertically
      y = layout.startY + stageIndex * (baseH + layout.stageSpacingY);

      // Apply alignment
      switch (layout.alignment) {
        case 'center':
          x = (SLIDE.WIDTH - baseW) / 2;
          break;
        case 'right':
          x = SLIDE.WIDTH - SLIDE.MARGIN - baseW;
          break;
        case 'left':
        default:
          x = layout.startX;
          break;
      }
    } else {
      // Horizontal funnel - stages flow horizontally
      x = layout.startX + stageIndex * (baseW + layout.stageSpacingX);

      // Apply vertical alignment
      switch (layout.verticalAlignment) {
        case 'middle':
          y = (SLIDE.HEIGHT - baseH) / 2;
          break;
        case 'bottom':
          y = SLIDE.HEIGHT - SLIDE.MARGIN - baseH;
          break;
        case 'top':
        default:
          y = layout.startY;
          break;
      }
    }

    return { x, y, w: baseW, h: baseH };
  }

  // Fallback: calculate from scratch using layout rules
  const availableHeight = 4.8 - 1.4; // Standard content area
  const stageH = (availableHeight - (totalStages - 1) * layout.stageSpacingY) / totalStages;
  const y = layout.startY + stageIndex * (stageH + layout.stageSpacingY);

  const maxW = 6.5;
  const minW = 2.5;
  const t = totalStages > 1 ? stageIndex / (totalStages - 1) : 0;
  const w = maxW - (maxW - minW) * t;
  const x = (SLIDE.WIDTH - w) / 2;

  return { x, y, w, h: stageH };
}

/**
 * Get the color for a stage based on layout color rules.
 */
function getStageColor(
  layout: LayoutRules,
  palette: string[],
  t: number,
  P: PresentationMetadata['palette']
): string {
  switch (layout.colorProgression) {
    case 'fixed':
      // All stages same color
      return palette[0] || P.accent.replace('#', '');

    case 'alternating':
      // Alternate between colors
      const idx = Math.floor(t * (palette.length - 1) + 0.5) % palette.length;
      return palette[idx];

    case 'gradient':
    default:
      // Interpolate between start and end
      if (palette.length < 2) {
        return palette[0] || P.accent.replace('#', '');
      }
      return interpolateColor(palette[0], palette[palette.length - 1], t);
  }
}

/**
 * Render a stage shape using learned configuration.
 */
function renderStageShape(
  elements: SlideElement[],
  id: () => string,
  style: LearnedFunnelStyle,
  component: LearnedComponent | undefined,
  position: StagePosition,
  fillColor: string,
  fonts: PresentationMetadata['fonts']
): void {
  if (!component) {
    // Fallback to default shape
    elements.push({
      id: id(),
      type: 'shape',
      x: position.x,
      y: position.y,
      w: position.w,
      h: position.h,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: fillColor,
        rectRadius: 0.08,
      },
      fill: fillColor,
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius: 0.08,
      semantic: { role: 'process_step', weight: 'primary' },
    });
    return;
  }

  // Determine shape type
  const shapeType = component.shapeType || 'auto_shape';

  if (shapeType === 'auto_shape' && component.autoShapeType) {
    // Use built-in shape from SHAPE_MAP
    elements.push({
      id: id(),
      type: 'shape',
      x: position.x,
      y: position.y,
      w: position.w,
      h: position.h,
      props: {
        shape: component.autoShapeType,
        fill: fillColor,
      },
      fill: fillColor,
      shapeType: component.autoShapeType,
      semantic: { role: 'process_step', weight: 'primary' },
    });
  } else if (shapeType === 'freeform' && component.svgPath) {
    // Render as learned_shape (handled by pptx-renderer)
    elements.push({
      id: id(),
      type: 'learned_shape',
      x: position.x,
      y: position.y,
      w: position.w,
      h: position.h,
      props: {
        svgPath: component.svgPath,
        fill: fillColor,
        stroke: component.strokeColor,
        strokeWidth: component.strokeWidth,
        component,
        style,
      },
      semantic: { role: 'process_step', weight: 'primary' },
    });
  } else if (shapeType === 'freeform' && component.points) {
    // Convert points to SVG path
    const svgPath = pointsToSvgPath(component.points);
    elements.push({
      id: id(),
      type: 'learned_shape',
      x: position.x,
      y: position.y,
      w: position.w,
      h: position.h,
      props: {
        svgPath,
        fill: fillColor,
        stroke: component.strokeColor,
        strokeWidth: component.strokeWidth,
        component,
        style,
      },
      semantic: { role: 'process_step', weight: 'primary' },
    });
  } else {
    // Fallback to rounded rectangle
    elements.push({
      id: id(),
      type: 'shape',
      x: position.x,
      y: position.y,
      w: position.w,
      h: position.h,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: fillColor,
        rectRadius: 0.06,
      },
      fill: fillColor,
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius: 0.06,
      semantic: { role: 'process_step', weight: 'primary' },
    });
  }

  // Add gradient overlay if defined
  if (component.gradientStops && component.gradientStops.length > 1) {
    // Gradient shapes would be handled by the renderer with special props
    const lastElement = elements[elements.length - 1];
    (lastElement.props as any).gradient = {
      stops: component.gradientStops,
      angle: 90, // Default to vertical gradient
    };
  }
}

/**
 * Render a stage label using learned configuration.
 */
function renderStageLabel(
  elements: SlideElement[],
  id: () => string,
  layout: LayoutRules,
  component: LearnedComponent | undefined,
  shapePosition: StagePosition,
  stage: ParsedStage,
  stageColor: string,
  fonts: PresentationMetadata['fonts'],
  palette: PresentationMetadata['palette']
): void {
  const textConstraints = layout.textConstraints;

  // Calculate label position based on labelPosition rule
  let labelX: number, labelY: number, labelW: number, labelH: number;
  let labelColor: string;
  let valueX: number, valueY: number, valueW: number, valueH: number;

  const padding = 0.15;

  switch (layout.labelPosition) {
    case 'inside':
      // Labels inside the shape
      labelX = shapePosition.x + padding;
      labelY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      labelW = shapePosition.w * 0.55 - padding;
      labelH = 0.3;
      labelColor = 'FFFFFF';

      valueX = shapePosition.x + shapePosition.w * 0.55;
      valueY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      valueW = shapePosition.w * 0.45 - padding;
      valueH = 0.3;
      break;

    case 'below':
      // Labels below the shape
      labelX = shapePosition.x;
      labelY = shapePosition.y + shapePosition.h + 0.05;
      labelW = shapePosition.w;
      labelH = 0.25;
      labelColor = stageColor;

      valueX = shapePosition.x;
      valueY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      valueW = shapePosition.w;
      valueH = 0.3;
      break;

    case 'above':
      // Labels above the shape
      labelX = shapePosition.x;
      labelY = shapePosition.y - 0.3;
      labelW = shapePosition.w;
      labelH = 0.25;
      labelColor = stageColor;

      valueX = shapePosition.x;
      valueY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      valueW = shapePosition.w;
      valueH = 0.3;
      break;

    case 'left':
      // Labels to the left of shape
      labelX = shapePosition.x - 2.5;
      labelY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      labelW = 2.3;
      labelH = 0.3;
      labelColor = stageColor;

      valueX = shapePosition.x + padding;
      valueY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      valueW = shapePosition.w - padding * 2;
      valueH = 0.3;
      break;

    case 'right':
      // Labels to the right of shape
      labelX = shapePosition.x + shapePosition.w + 0.2;
      labelY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      labelW = 2.5;
      labelH = 0.3;
      labelColor = stageColor;

      valueX = shapePosition.x + padding;
      valueY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      valueW = shapePosition.w - padding * 2;
      valueH = 0.3;
      break;

    default:
      // Default to inside
      labelX = shapePosition.x + padding;
      labelY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      labelW = shapePosition.w * 0.55 - padding;
      labelH = 0.3;
      labelColor = 'FFFFFF';

      valueX = shapePosition.x + shapePosition.w * 0.55;
      valueY = shapePosition.y + (shapePosition.h - 0.3) / 2;
      valueW = shapePosition.w * 0.45 - padding;
      valueH = 0.3;
  }

  // Apply text constraints
  const maxChars = textConstraints?.maxCharsPerLine || 25;
  const minFontSize = textConstraints?.minFontSize || 8;
  const maxFontSize = textConstraints?.maxFontSize || 14;

  const labelFontSize = component?.fontSize || Math.min(maxFontSize, 10);
  const truncatedLabel = stage.label.length > maxChars
    ? stage.label.substring(0, maxChars - 3) + '...'
    : stage.label;

  // Label text
  elements.push({
    id: id(),
    type: 'text',
    x: labelX,
    y: labelY,
    w: labelW,
    h: labelH,
    props: {
      content: truncatedLabel,
      fontSize: labelFontSize,
      fontFace: fonts.body,
      color: labelColor,
      bold: component?.bold ?? true,
      align: component?.textAlign ?? (layout.labelPosition === 'inside' ? 'left' : 'center'),
      valign: component?.textValign ?? 'middle',
    } as TextProps,
    semantic: { role: 'stat_label', weight: 'secondary' },
  });

  // Value text
  const valueFontSize = component?.fontSize ? component.fontSize + 2 : 14;
  const valueColor = layout.labelPosition === 'inside' ? 'FFFFFF' : stageColor;

  elements.push({
    id: id(),
    type: 'text',
    x: valueX,
    y: valueY,
    w: valueW,
    h: valueH,
    props: {
      content: stage.value,
      fontSize: valueFontSize,
      fontFace: fonts.header,
      color: valueColor,
      bold: true,
      align: layout.labelPosition === 'inside' ? 'right' : 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'hero_stat', weight: 'primary' },
  });
}

// ═══════════════════════════════════════════════════════════════════════════════
// Integration Helper
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Check if a learned style should be used for the given context.
 * Returns the style ID if a match is found, undefined otherwise.
 */
export function selectLearnedFunnelStyle(
  title: string,
  subtitle: string | undefined,
  stages: ParsedStage[]
): string | undefined {
  const style = findBestLearnedStyle(title, subtitle, stages);
  return style?.id;
}

/**
 * Get a learned style by ID.
 */
export function getLearnedStyleById(styleId: string): LearnedFunnelStyle | undefined {
  return learnedFunnelStyles.find(s => s.id === styleId);
}

// ═══════════════════════════════════════════════════════════════════════════════
// Exports
// ═══════════════════════════════════════════════════════════════════════════════

export type { ParsedStage };
