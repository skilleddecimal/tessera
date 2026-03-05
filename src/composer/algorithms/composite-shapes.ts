/**
 * Composite Shape Helpers
 *
 * Creates custom composite shapes for templates by combining
 * multiple primitive shapes into reusable visual components.
 */

import type { SlideElement, ShapeType } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;

// ============================================================================
// INTERFACES
// ============================================================================

/**
 * Base configuration for all composite shapes
 */
export interface BaseCompositeConfig {
  x: number;
  y: number;
  w: number;
  h: number;
  fill: string;
  idPrefix?: string;
}

/**
 * Configuration for badge composites
 */
export interface BadgeConfig extends BaseCompositeConfig {
  shape: ShapeType;
  content?: string;        // Number or short text
  fontSize?: number;
  textColor?: string;
  label?: string;          // Optional label below
  labelColor?: string;
}

/**
 * Configuration for labeled shape composites
 */
export interface LabeledShapeConfig extends BaseCompositeConfig {
  shape: ShapeType;
  label: string;
  labelPosition: 'inside' | 'below' | 'right';
  fontSize?: number;
  textColor?: string;
  cornerRadius?: number;
}

/**
 * Configuration for arrow connector composites
 */
export interface ArrowConnectorConfig {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  color: string;
  width?: number;
  style?: 'solid' | 'dashed' | 'dotted';
  startArrow?: boolean;
  endArrow?: boolean;
  label?: string;
  labelColor?: string;
  idPrefix?: string;
}

/**
 * Configuration for card composites
 */
export interface CardConfig extends BaseCompositeConfig {
  headerText?: string;
  headerColor?: string;
  headerBgColor?: string;
  headerHeight?: number;
  bodyText?: string;
  bodyColor?: string;
  cornerRadius?: number;
  shadow?: boolean;
}

/**
 * Configuration for step indicator composites
 */
export interface StepIndicatorConfig extends BaseCompositeConfig {
  stepNumber: number;
  label?: string;
  circleColor: string;
  numberColor?: string;
  labelColor?: string;
}

/**
 * Configuration for custom polygon shapes
 */
export interface PolygonConfig {
  points: Array<{ x: number; y: number }>;
  fill: string;
  stroke?: string;
  strokeWidth?: number;
  idPrefix?: string;
}

// ============================================================================
// PRESETS
// ============================================================================

/**
 * Predefined composite configurations for common use cases
 */
export const COMPOSITE_PRESETS = {
  // Process diagram components
  processStep: { shape: 'FLOWCHART_PROCESS' as ShapeType, hasNumber: true, hasLabel: true },
  decisionNode: { shape: 'FLOWCHART_DECISION' as ShapeType, hasLabel: true },

  // Badge styles
  starBadge: { shape: 'STAR_5' as ShapeType, hasIcon: false, hasNumber: true },
  sealBadge: { shape: 'SEAL_1' as ShapeType, hasIcon: false, hasNumber: true },

  // Connectors
  rightArrow: { shape: 'ARROW_RIGHT' as ShapeType, hasLabel: false },
  bentConnector: { shape: 'BENT_ARROW' as ShapeType, hasLabel: true },
} as const;

// ============================================================================
// BUILDER FUNCTIONS
// ============================================================================

/**
 * Build a badge with icon/number and optional label
 *
 * Creates a shape with centered text content and an optional
 * label positioned below the badge.
 *
 * @example
 * buildBadge({
 *   x: 1.0, y: 1.0, w: 0.8, h: 0.8,
 *   shape: 'STAR_5',
 *   fill: 'F59E0B',
 *   content: '1',
 *   textColor: 'FFFFFF',
 *   label: 'First Place',
 * })
 */
export function buildBadge(config: BadgeConfig): SlideElement[] {
  const {
    x, y, w, h, fill, shape,
    content,
    fontSize = Math.min(w, h) * 36,
    textColor = 'FFFFFF',
    label,
    labelColor = '374151',
    idPrefix = 'badge',
  } = config;

  const elements: SlideElement[] = [];

  // Badge shape
  elements.push({
    id: id(`${idPrefix}_shape`),
    type: 'shape',
    x, y, w, h,
    props: {
      shape,
      fill,
    },
    fill,
    shapeType: shape,
    semantic: { role: 'badge', weight: 'primary' },
  });

  // Badge content (number or text)
  if (content) {
    elements.push({
      id: id(`${idPrefix}_content`),
      type: 'text',
      x,
      y: y + (h / 2) - (fontSize / 72 / 2),
      w,
      h: fontSize / 72,
      props: {
        content,
        fontSize,
        fontFace: 'Inter',
        color: textColor,
        bold: true,
        align: 'center',
        valign: 'middle',
      },
      content,
      fontSize,
      fontWeight: 'bold',
      color: textColor,
      align: 'center',
      semantic: { role: 'badge_text', weight: 'primary' },
    });
  }

  // Optional label below badge
  if (label) {
    const labelFontSize = fontSize * 0.5;
    elements.push({
      id: id(`${idPrefix}_label`),
      type: 'text',
      x: x - w * 0.25,
      y: y + h + 0.05,
      w: w * 1.5,
      h: labelFontSize / 72 + 0.1,
      props: {
        content: label,
        fontSize: labelFontSize,
        fontFace: 'Inter',
        color: labelColor,
        align: 'center',
        valign: 'top',
      },
      content: label,
      fontSize: labelFontSize,
      color: labelColor,
      align: 'center',
      semantic: { role: 'badge_text', weight: 'secondary' },
    });
  }

  return elements;
}

/**
 * Build a labeled shape (shape + text overlay)
 *
 * Creates a shape with a text label positioned inside, below, or to the right.
 *
 * @example
 * buildLabeledShape({
 *   x: 2.0, y: 1.5, w: 1.5, h: 1.5,
 *   shape: 'FLOWCHART_DECISION',
 *   fill: 'EF4444',
 *   label: 'Approved?',
 *   labelPosition: 'inside',
 *   textColor: 'FFFFFF',
 * })
 */
export function buildLabeledShape(config: LabeledShapeConfig): SlideElement[] {
  const {
    x, y, w, h, fill, shape, label, labelPosition,
    fontSize = 14,
    textColor = '1F2937',
    cornerRadius,
    idPrefix = 'labeled',
  } = config;

  const elements: SlideElement[] = [];

  // Main shape
  const shapeProps: any = {
    shape,
    fill,
  };
  if (cornerRadius !== undefined) {
    shapeProps.rectRadius = cornerRadius;
  }

  elements.push({
    id: id(`${idPrefix}_shape`),
    type: 'shape',
    x, y, w, h,
    props: shapeProps,
    fill,
    shapeType: shape,
    cornerRadius,
    semantic: { role: 'diagram_shape', weight: 'primary' },
  });

  // Label text based on position
  let textX = x;
  let textY = y;
  let textW = w;
  let textH = h;
  let textAlign: 'left' | 'center' | 'right' = 'center';

  switch (labelPosition) {
    case 'inside':
      // Center text inside shape
      textX = x;
      textY = y + (h / 2) - (fontSize / 72 / 2);
      textW = w;
      textH = fontSize / 72;
      textAlign = 'center';
      break;

    case 'below':
      // Text below shape
      textX = x;
      textY = y + h + 0.08;
      textW = w;
      textH = fontSize / 72 + 0.1;
      textAlign = 'center';
      break;

    case 'right':
      // Text to the right of shape
      textX = x + w + 0.12;
      textY = y + (h / 2) - (fontSize / 72 / 2);
      textW = w * 1.5;
      textH = fontSize / 72;
      textAlign = 'left';
      break;
  }

  elements.push({
    id: id(`${idPrefix}_label`),
    type: 'text',
    x: textX,
    y: textY,
    w: textW,
    h: textH,
    props: {
      content: label,
      fontSize,
      fontFace: 'Inter',
      color: textColor,
      align: textAlign,
      valign: 'middle',
    },
    content: label,
    fontSize,
    color: textColor,
    align: textAlign,
    semantic: { role: 'diagram_node', weight: 'primary' },
  });

  return elements;
}

/**
 * Build a connector with arrow endpoints
 *
 * Creates a line connecting two points with optional arrows and label.
 *
 * @example
 * buildArrowConnector({
 *   x1: 1.0, y1: 1.5,
 *   x2: 3.0, y2: 1.5,
 *   color: '6B7280',
 *   endArrow: true,
 *   label: 'Next Step',
 * })
 */
export function buildArrowConnector(config: ArrowConnectorConfig): SlideElement[] {
  const {
    x1, y1, x2, y2, color,
    width = 1.5,
    style = 'solid',
    startArrow = false,
    endArrow = true,
    label,
    labelColor = '6B7280',
    idPrefix = 'connector',
  } = config;

  const elements: SlideElement[] = [];

  // Calculate line properties
  const dx = x2 - x1;
  const dy = y2 - y1;
  const length = Math.sqrt(dx * dx + dy * dy);
  const angle = Math.atan2(dy, dx) * (180 / Math.PI);

  // Connector line (using LINE shape)
  elements.push({
    id: id(`${idPrefix}_line`),
    type: 'connector',
    x: Math.min(x1, x2),
    y: Math.min(y1, y2),
    w: Math.abs(dx) || 0.01,
    h: Math.abs(dy) || 0.01,
    props: {
      style,
      color,
      weight: width,
      arrowEnd: endArrow,
      arrowStart: startArrow,
      flipH: dx < 0,
      flipV: dy < 0,
    },
    stroke: color,
    strokeWidth: width,
    semantic: { role: 'connector', weight: 'secondary' },
  });

  // Optional label at midpoint
  if (label) {
    const midX = (x1 + x2) / 2;
    const midY = (y1 + y2) / 2;
    const labelFontSize = 10;
    const labelWidth = label.length * 0.08;

    elements.push({
      id: id(`${idPrefix}_label`),
      type: 'text',
      x: midX - labelWidth / 2,
      y: midY - 0.15,
      w: labelWidth,
      h: 0.2,
      props: {
        content: label,
        fontSize: labelFontSize,
        fontFace: 'Inter',
        color: labelColor,
        align: 'center',
        valign: 'middle',
      },
      content: label,
      fontSize: labelFontSize,
      color: labelColor,
      align: 'center',
      semantic: { role: 'connector', weight: 'tertiary' },
    });
  }

  return elements;
}

/**
 * Build a card with header bar and body
 *
 * Creates a card component with an optional colored header strip
 * and body content area.
 *
 * @example
 * buildCard({
 *   x: 1.0, y: 1.0, w: 2.5, h: 2.0,
 *   fill: 'FFFFFF',
 *   headerText: 'Feature',
 *   headerBgColor: '6366F1',
 *   bodyText: 'Description here',
 *   shadow: true,
 * })
 */
export function buildCard(config: CardConfig): SlideElement[] {
  const {
    x, y, w, h, fill,
    headerText,
    headerColor = 'FFFFFF',
    headerBgColor = '6366F1',
    headerHeight = 0.35,
    bodyText,
    bodyColor = '374151',
    cornerRadius = 0.08,
    shadow = false,
    idPrefix = 'card',
  } = config;

  const elements: SlideElement[] = [];

  // Card background
  const bgProps: any = {
    shape: 'ROUNDED_RECTANGLE',
    fill,
    rectRadius: cornerRadius,
  };

  if (shadow) {
    bgProps.shadow = {
      type: 'outer',
      blur: 8,
      offset: 3,
      opacity: 0.15,
      color: '000000',
      angle: 270,
    };
  }

  elements.push({
    id: id(`${idPrefix}_bg`),
    type: 'shape',
    x, y, w, h,
    props: bgProps,
    fill,
    shapeType: 'ROUNDED_RECTANGLE',
    cornerRadius,
    shadow: shadow,
    semantic: { role: 'content_card', weight: 'structural' },
  });

  // Header bar (if header text provided)
  if (headerText) {
    // Header background
    elements.push({
      id: id(`${idPrefix}_header_bg`),
      type: 'shape',
      x,
      y,
      w,
      h: headerHeight,
      props: {
        shape: 'RECTANGLE',
        fill: headerBgColor,
      },
      fill: headerBgColor,
      shapeType: 'RECTANGLE',
      semantic: { role: 'title_bar', weight: 'secondary' },
    });

    // Header text
    elements.push({
      id: id(`${idPrefix}_header_text`),
      type: 'text',
      x: x + 0.12,
      y: y + (headerHeight / 2) - 0.1,
      w: w - 0.24,
      h: 0.2,
      props: {
        content: headerText,
        fontSize: 13,
        fontFace: 'Inter',
        color: headerColor,
        bold: true,
        align: 'left',
        valign: 'middle',
      },
      content: headerText,
      fontSize: 13,
      fontWeight: 'bold',
      color: headerColor,
      align: 'left',
      semantic: { role: 'card_title', weight: 'primary' },
    });
  }

  // Body text (if provided)
  if (bodyText) {
    const bodyY = headerText ? y + headerHeight + 0.1 : y + 0.12;
    const bodyH = headerText ? h - headerHeight - 0.2 : h - 0.24;

    elements.push({
      id: id(`${idPrefix}_body`),
      type: 'text',
      x: x + 0.12,
      y: bodyY,
      w: w - 0.24,
      h: bodyH,
      props: {
        content: bodyText,
        fontSize: 12,
        fontFace: 'Inter',
        color: bodyColor,
        align: 'left',
        valign: 'top',
        lineSpacingMultiple: 1.3,
      },
      content: bodyText,
      fontSize: 12,
      color: bodyColor,
      align: 'left',
      semantic: { role: 'card_body', weight: 'secondary' },
    });
  }

  return elements;
}

/**
 * Build a step indicator (number in circle + label)
 *
 * Creates a numbered circle with an optional label, commonly used
 * for process steps and sequential indicators.
 *
 * @example
 * buildStepIndicator({
 *   x: 0.5, y: 2.0, w: 0.6, h: 0.6,
 *   stepNumber: 1,
 *   circleColor: '3B82F6',
 *   label: 'Start',
 *   labelColor: '1F2937',
 *   fill: '3B82F6',
 * })
 */
export function buildStepIndicator(config: StepIndicatorConfig): SlideElement[] {
  const {
    x, y, w, h, fill,
    stepNumber,
    circleColor,
    numberColor = 'FFFFFF',
    label,
    labelColor = '374151',
    idPrefix = 'step',
  } = config;

  const elements: SlideElement[] = [];
  const size = Math.min(w, h);
  const circleX = x + (w - size) / 2;
  const circleY = y;

  // Circle background
  elements.push({
    id: id(`${idPrefix}_circle`),
    type: 'shape',
    x: circleX,
    y: circleY,
    w: size,
    h: size,
    props: {
      shape: 'OVAL',
      fill: circleColor || fill,
    },
    fill: circleColor || fill,
    shapeType: 'OVAL',
    semantic: { role: 'step_number_bg', weight: 'structural' },
  });

  // Step number
  const numberFontSize = size * 32;
  elements.push({
    id: id(`${idPrefix}_number`),
    type: 'text',
    x: circleX,
    y: circleY + (size / 2) - (numberFontSize / 72 / 2),
    w: size,
    h: numberFontSize / 72,
    props: {
      content: String(stepNumber),
      fontSize: numberFontSize,
      fontFace: 'Inter',
      color: numberColor,
      bold: true,
      align: 'center',
      valign: 'middle',
    },
    content: String(stepNumber),
    fontSize: numberFontSize,
    fontWeight: 'bold',
    color: numberColor,
    align: 'center',
    semantic: { role: 'step_number', weight: 'primary' },
  });

  // Optional label below
  if (label) {
    const labelFontSize = 12;
    elements.push({
      id: id(`${idPrefix}_label`),
      type: 'text',
      x: circleX - size * 0.5,
      y: circleY + size + 0.08,
      w: size * 2,
      h: labelFontSize / 72 + 0.1,
      props: {
        content: label,
        fontSize: labelFontSize,
        fontFace: 'Inter',
        color: labelColor,
        align: 'center',
        valign: 'top',
      },
      content: label,
      fontSize: labelFontSize,
      color: labelColor,
      align: 'center',
      semantic: { role: 'step_label', weight: 'secondary' },
    });
  }

  return elements;
}

/**
 * Build a custom polygon from points
 *
 * Creates a shape element representing a custom polygon.
 * Note: pptxgenjs has limited polygon support, this creates
 * an approximation using the closest standard shape.
 *
 * @example
 * buildCustomPolygon({
 *   points: [
 *     { x: 1.0, y: 1.0 },
 *     { x: 2.0, y: 0.5 },
 *     { x: 3.0, y: 1.0 },
 *     { x: 2.5, y: 2.0 },
 *     { x: 1.5, y: 2.0 },
 *   ],
 *   fill: '6366F1',
 *   stroke: '4F46E5',
 *   strokeWidth: 2,
 * })
 */
export function buildCustomPolygon(config: PolygonConfig): SlideElement {
  const {
    points,
    fill,
    stroke,
    strokeWidth = 1,
    idPrefix = 'polygon',
  } = config;

  // Calculate bounding box
  const xs = points.map(p => p.x);
  const ys = points.map(p => p.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);

  const w = maxX - minX;
  const h = maxY - minY;

  // Determine best approximation shape based on point count
  let shape: ShapeType = 'HEXAGON';
  switch (points.length) {
    case 3:
      shape = 'TRIANGLE';
      break;
    case 4:
      shape = 'RECTANGLE';
      break;
    case 5:
      shape = 'PENTAGON';
      break;
    case 6:
      shape = 'HEXAGON';
      break;
    case 7:
      shape = 'HEPTAGON';
      break;
    case 8:
      shape = 'OCTAGON';
      break;
    case 10:
      shape = 'DECAGON';
      break;
    case 12:
      shape = 'DODECAGON';
      break;
    default:
      shape = points.length > 8 ? 'OVAL' : 'HEXAGON';
  }

  const props: any = {
    shape,
    fill,
  };

  if (stroke) {
    props.line = {
      color: stroke,
      width: strokeWidth,
    };
  }

  return {
    id: id(idPrefix),
    type: 'shape',
    x: minX,
    y: minY,
    w,
    h,
    props,
    fill,
    stroke,
    strokeWidth,
    shapeType: shape,
    semantic: { role: 'diagram_shape', weight: 'primary' },
  };
}

/**
 * Reset the ID counter (useful for testing)
 */
export function resetIdCounter(): void {
  idCounter = 0;
}

// ============================================================================
// SMART SHAPE ROUTING
// ============================================================================

/**
 * Shape complexity tier for routing decisions
 */
export type ShapeTier = 'builtin' | 'composite' | 'custom';

/**
 * Composite type classification
 */
export type CompositeType = 'badge' | 'labeled' | 'card' | 'step' | 'connector' | 'polygon' | 'basic';

/**
 * Bounding box for composite shapes
 */
export interface CompositeBounds {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Wrapper object returned by buildShape
 * Contains all metadata needed to identify and manipulate composites as units
 */
export interface CompositeResult {
  /** Unique identifier for this composite instance */
  compositeId: string;

  /** Type of composite (badge, card, step, etc.) */
  compositeType: CompositeType;

  /** Complexity tier used (builtin, composite, custom) */
  tier: ShapeTier;

  /** The actual slide elements */
  elements: SlideElement[];

  /** Bounding box encompassing all elements */
  bounds: CompositeBounds;

  /** Number of elements in this composite */
  elementCount: number;

  /** Whether this is a single element (tier=builtin) */
  isSingleElement: boolean;
}

/**
 * Unified configuration for smart shape building.
 * The router analyzes this config to determine the simplest approach.
 */
export interface SmartShapeConfig {
  // Position & size (required)
  x: number;
  y: number;
  w: number;
  h: number;
  fill: string;

  // Shape specification
  shape?: ShapeType;
  points?: Array<{ x: number; y: number }>;  // For custom geometry

  // Text overlays (triggers composite)
  label?: string;
  labelPosition?: 'inside' | 'below' | 'right';
  content?: string;         // Badge content (number/icon)

  // Card features (triggers composite)
  headerText?: string;
  headerBgColor?: string;
  bodyText?: string;

  // Step indicator (triggers composite)
  stepNumber?: number;

  // Styling
  fontSize?: number;
  textColor?: string;
  labelColor?: string;
  cornerRadius?: number;
  stroke?: string;
  strokeWidth?: number;
  shadow?: boolean;
  opacity?: number;

  // Metadata
  idPrefix?: string;
  semantic?: {
    role?: string;
    weight?: 'primary' | 'secondary' | 'tertiary' | 'decorative' | 'structural';
  };
}

// Composite ID counter
let compositeIdCounter = 0;
const compositeId = (prefix: string = 'composite') =>
  `${prefix}_${String(++compositeIdCounter).padStart(3, '0')}`;

/**
 * Reset the composite ID counter (useful for testing)
 */
export function resetCompositeIdCounter(): void {
  compositeIdCounter = 0;
}

/**
 * Calculate bounding box for a set of elements
 */
export function calculateBounds(elements: SlideElement[]): CompositeBounds {
  if (elements.length === 0) {
    return { x: 0, y: 0, w: 0, h: 0 };
  }

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  for (const el of elements) {
    minX = Math.min(minX, el.x);
    minY = Math.min(minY, el.y);
    maxX = Math.max(maxX, el.x + el.w);
    maxY = Math.max(maxY, el.y + el.h);
  }

  return {
    x: minX,
    y: minY,
    w: maxX - minX,
    h: maxY - minY,
  };
}

/**
 * Assign group_id to all elements in a composite
 */
function assignGroupId(elements: SlideElement[], groupId: string): void {
  for (const el of elements) {
    if (el.semantic) {
      el.semantic.group_id = groupId;
    } else {
      el.semantic = {
        role: 'decorative',
        group_id: groupId,
      };
    }
  }
}

/**
 * Analyze config to determine which tier/approach is needed
 */
export function detectShapeTier(config: SmartShapeConfig): ShapeTier {
  // Tier 3: Custom geometry - points array provided
  if (config.points && config.points.length >= 3) {
    return 'custom';
  }

  // Tier 2: Composite - needs multiple elements
  const needsComposite =
    config.label !== undefined ||
    config.content !== undefined ||
    config.headerText !== undefined ||
    config.bodyText !== undefined ||
    config.stepNumber !== undefined;

  if (needsComposite) {
    return 'composite';
  }

  // Tier 1: Built-in shape is sufficient
  return 'builtin';
}

/**
 * Determine the composite type based on config
 */
export function detectCompositeType(config: SmartShapeConfig): CompositeType {
  if (config.points && config.points.length >= 3) {
    return 'polygon';
  }
  if (config.stepNumber !== undefined) {
    return 'step';
  }
  if (config.headerText !== undefined || config.bodyText !== undefined) {
    return 'card';
  }
  if (config.content !== undefined) {
    return 'badge';
  }
  if (config.label !== undefined) {
    return 'labeled';
  }
  return 'basic';
}

/**
 * Create a single built-in shape element
 */
function createBuiltInShape(config: SmartShapeConfig): SlideElement {
  const {
    x, y, w, h, fill,
    shape = 'RECTANGLE',
    cornerRadius,
    stroke,
    strokeWidth,
    shadow,
    opacity,
    idPrefix = 'shape',
    semantic,
  } = config;

  const props: any = {
    shape,
    fill,
  };

  if (cornerRadius !== undefined) {
    props.rectRadius = cornerRadius;
  }

  if (stroke) {
    props.line = {
      color: stroke,
      width: strokeWidth || 1,
    };
  }

  if (shadow) {
    props.shadow = {
      type: 'outer',
      blur: 8,
      offset: 3,
      opacity: 0.15,
      color: '000000',
      angle: 270,
    };
  }

  if (opacity !== undefined) {
    props.opacity = opacity;
  }

  return {
    id: id(idPrefix),
    type: 'shape',
    x, y, w, h,
    props,
    fill,
    shapeType: shape,
    cornerRadius,
    stroke,
    strokeWidth,
    opacity,
    shadow: shadow || false,
    semantic: semantic ? {
      role: semantic.role as any,
      weight: semantic.weight,
    } : { role: 'diagram_shape', weight: 'primary' },
  };
}

/**
 * Route to appropriate composite builder
 */
function buildComposite(config: SmartShapeConfig): SlideElement[] {
  const compositeType = detectCompositeType(config);

  switch (compositeType) {
    case 'step':
      return buildStepIndicator({
        x: config.x,
        y: config.y,
        w: config.w,
        h: config.h,
        fill: config.fill,
        stepNumber: config.stepNumber!,
        circleColor: config.fill,
        numberColor: config.textColor || 'FFFFFF',
        label: config.label,
        labelColor: config.labelColor || '374151',
        idPrefix: config.idPrefix,
      });

    case 'card':
      return buildCard({
        x: config.x,
        y: config.y,
        w: config.w,
        h: config.h,
        fill: config.fill,
        headerText: config.headerText,
        headerBgColor: config.headerBgColor || '6366F1',
        headerColor: config.textColor || 'FFFFFF',
        bodyText: config.bodyText,
        bodyColor: config.labelColor || '374151',
        cornerRadius: config.cornerRadius || 0.08,
        shadow: config.shadow,
        idPrefix: config.idPrefix,
      });

    case 'badge':
      return buildBadge({
        x: config.x,
        y: config.y,
        w: config.w,
        h: config.h,
        fill: config.fill,
        shape: config.shape || 'OVAL',
        content: config.content,
        fontSize: config.fontSize,
        textColor: config.textColor || 'FFFFFF',
        label: config.label,
        labelColor: config.labelColor || '374151',
        idPrefix: config.idPrefix,
      });

    case 'labeled':
      return buildLabeledShape({
        x: config.x,
        y: config.y,
        w: config.w,
        h: config.h,
        fill: config.fill,
        shape: config.shape || 'RECTANGLE',
        label: config.label!,
        labelPosition: config.labelPosition || 'inside',
        fontSize: config.fontSize,
        textColor: config.textColor || '1F2937',
        cornerRadius: config.cornerRadius,
        idPrefix: config.idPrefix,
      });

    default:
      // Fallback to single shape
      return [createBuiltInShape(config)];
  }
}

/**
 * Smart shape builder that picks the simplest approach
 *
 * Returns a CompositeResult wrapper containing:
 * - compositeId: Unique identifier for this composite
 * - compositeType: Type of composite (badge, card, step, etc.)
 * - tier: Complexity tier (builtin, composite, custom)
 * - elements: The actual SlideElement array
 * - bounds: Bounding box of all elements
 *
 * Routing logic:
 * 1. **Built-in** - Single shape with no overlays (most efficient)
 * 2. **Composite** - Multiple shapes combined (labels, badges, cards)
 * 3. **Custom** - Polygon from points (last resort)
 *
 * @example
 * // Simple shape - uses built-in (tier 1)
 * const result = buildShape({ x: 1, y: 1, w: 2, h: 1, fill: '6366F1', shape: 'RECTANGLE' });
 * // result.tier === 'builtin'
 * // result.isSingleElement === true
 *
 * // With label - uses composite (tier 2)
 * const badge = buildShape({ x: 1, y: 1, w: 2, h: 1, fill: '6366F1', shape: 'OVAL', label: 'Step 1' });
 * // badge.tier === 'composite'
 * // badge.compositeType === 'labeled'
 *
 * // Custom points - uses polygon (tier 3)
 * const poly = buildShape({ x: 1, y: 1, w: 2, h: 1, fill: '6366F1', points: [...] });
 * // poly.tier === 'custom'
 *
 * // Spread elements into your array
 * elements.push(...result.elements);
 */
export function buildShape(config: SmartShapeConfig): CompositeResult {
  const tier = detectShapeTier(config);
  const compositeType = detectCompositeType(config);
  const cId = compositeId(config.idPrefix || 'composite');

  let elements: SlideElement[];

  switch (tier) {
    case 'builtin':
      // Tier 1: Single built-in shape
      elements = [createBuiltInShape(config)];
      break;

    case 'composite':
      // Tier 2: Compose multiple shapes
      elements = buildComposite(config);
      break;

    case 'custom':
      // Tier 3: Custom geometry
      elements = [buildCustomPolygon({
        points: config.points!,
        fill: config.fill,
        stroke: config.stroke,
        strokeWidth: config.strokeWidth,
        idPrefix: config.idPrefix,
      })];
      break;

    default:
      elements = [createBuiltInShape(config)];
  }

  // Assign group_id to all elements
  assignGroupId(elements, cId);

  // Calculate bounds
  const bounds = calculateBounds(elements);

  return {
    compositeId: cId,
    compositeType,
    tier,
    elements,
    bounds,
    elementCount: elements.length,
    isSingleElement: elements.length === 1,
  };
}

/**
 * Check if a config can use a simple built-in shape
 */
export function canUseBuiltIn(config: SmartShapeConfig): boolean {
  return detectShapeTier(config) === 'builtin';
}

/**
 * Check if a config requires composite shapes
 */
export function requiresComposite(config: SmartShapeConfig): boolean {
  return detectShapeTier(config) === 'composite';
}

/**
 * Check if a config requires custom geometry
 */
export function requiresCustomGeometry(config: SmartShapeConfig): boolean {
  return detectShapeTier(config) === 'custom';
}

// ============================================================================
// COMPOSITE UTILITIES
// ============================================================================

/**
 * Extract just the elements from a CompositeResult
 * Useful when you only need the elements array
 */
export function unwrapComposite(result: CompositeResult): SlideElement[] {
  return result.elements;
}

/**
 * Move all elements in a composite by dx, dy
 */
export function moveComposite(result: CompositeResult, dx: number, dy: number): CompositeResult {
  for (const el of result.elements) {
    el.x += dx;
    el.y += dy;
  }

  return {
    ...result,
    bounds: {
      x: result.bounds.x + dx,
      y: result.bounds.y + dy,
      w: result.bounds.w,
      h: result.bounds.h,
    },
  };
}

/**
 * Scale all elements in a composite
 * Scales from the top-left corner of the bounding box
 */
export function scaleComposite(result: CompositeResult, scale: number): CompositeResult {
  const { bounds } = result;

  for (const el of result.elements) {
    // Scale position relative to bounds origin
    el.x = bounds.x + (el.x - bounds.x) * scale;
    el.y = bounds.y + (el.y - bounds.y) * scale;
    el.w *= scale;
    el.h *= scale;

    // Scale font size if present
    if (el.fontSize) {
      el.fontSize *= scale;
    }
    if (el.props && 'fontSize' in el.props) {
      (el.props as any).fontSize *= scale;
    }
  }

  return {
    ...result,
    bounds: {
      x: bounds.x,
      y: bounds.y,
      w: bounds.w * scale,
      h: bounds.h * scale,
    },
  };
}

/**
 * Check if two composites overlap
 */
export function compositesOverlap(a: CompositeResult, b: CompositeResult): boolean {
  return !(
    a.bounds.x + a.bounds.w < b.bounds.x ||
    b.bounds.x + b.bounds.w < a.bounds.x ||
    a.bounds.y + a.bounds.h < b.bounds.y ||
    b.bounds.y + b.bounds.h < a.bounds.y
  );
}

/**
 * Find all elements belonging to a composite by group_id
 */
export function findCompositeElements(
  elements: SlideElement[],
  compositeId: string
): SlideElement[] {
  return elements.filter(el => el.semantic?.group_id === compositeId);
}

/**
 * Check if an element belongs to a composite
 */
export function isPartOfComposite(element: SlideElement): boolean {
  return element.semantic?.group_id !== undefined;
}

/**
 * Get the composite ID from an element
 */
export function getCompositeId(element: SlideElement): string | undefined {
  return element.semantic?.group_id;
}

/**
 * Clone a composite with a new ID
 */
export function cloneComposite(result: CompositeResult): CompositeResult {
  const newId = compositeId('clone');

  const clonedElements: SlideElement[] = result.elements.map(el => {
    const cloned: SlideElement = {
      ...el,
      id: id(el.id.split('_')[0] || 'el'),
    };

    if (el.semantic) {
      cloned.semantic = {
        ...el.semantic,
        group_id: newId,
      };
    } else {
      cloned.semantic = {
        role: 'decorative',
        group_id: newId,
      };
    }

    return cloned;
  });

  return {
    ...result,
    compositeId: newId,
    elements: clonedElements,
    bounds: { ...result.bounds },
  };
}
