/**
 * Line & Connector Style Library
 *
 * Provides consistent line styles for:
 * - Connectors between elements
 * - Dividers and separators
 * - Flow arrows and process lines
 * - Decorative accent lines
 */

import type { SlideElement } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;

/**
 * Line end cap styles
 */
export type LineCap = 'flat' | 'round' | 'square';

/**
 * Arrow head styles
 */
export type ArrowStyle = 'none' | 'triangle' | 'stealth' | 'diamond' | 'oval' | 'open';

/**
 * Line dash patterns
 */
export type DashPattern = 'solid' | 'dashed' | 'dotted' | 'dash-dot' | 'long-dash';

/**
 * Line configuration
 */
export interface LineConfig {
  color: string;          // hex without #
  width: number;          // in points
  dashPattern?: DashPattern;
  startArrow?: ArrowStyle;
  endArrow?: ArrowStyle;
  opacity?: number;       // 0-1
  cap?: LineCap;
}

/**
 * Predefined line style presets
 */
export const LINE_PRESETS: Record<string, LineConfig> = {
  /** Standard connector line */
  connector: {
    color: '6B7280',
    width: 1.5,
    dashPattern: 'solid',
    endArrow: 'triangle',
    opacity: 1,
  },

  /** Dashed dependency line */
  dependency: {
    color: '9CA3AF',
    width: 1,
    dashPattern: 'dashed',
    endArrow: 'open',
    opacity: 0.8,
  },

  /** Dotted optional connection */
  optional: {
    color: 'D1D5DB',
    width: 1,
    dashPattern: 'dotted',
    endArrow: 'none',
    opacity: 0.6,
  },

  /** Bold critical path */
  critical: {
    color: 'EF4444',
    width: 2.5,
    dashPattern: 'solid',
    endArrow: 'stealth',
    opacity: 1,
  },

  /** Success/completion flow */
  success: {
    color: '10B981',
    width: 2,
    dashPattern: 'solid',
    endArrow: 'triangle',
    opacity: 1,
  },

  /** Subtle divider */
  divider: {
    color: 'E5E7EB',
    width: 0.75,
    dashPattern: 'solid',
    opacity: 0.5,
  },

  /** Accent underline */
  accent: {
    color: '6366F1',
    width: 3,
    dashPattern: 'solid',
    opacity: 1,
  },

  /** Thin hairline */
  hairline: {
    color: 'D1D5DB',
    width: 0.5,
    dashPattern: 'solid',
    opacity: 0.4,
  },

  /** Double line (formal) */
  formal: {
    color: '374151',
    width: 1.5,
    dashPattern: 'solid',
    opacity: 1,
  },

  /** Gradient line (simulated) */
  gradient: {
    color: '6366F1',
    width: 2,
    dashPattern: 'solid',
    opacity: 0.8,
  },
};

/**
 * Map dash pattern to pptxgenjs dash type
 */
export function mapDashPattern(pattern: DashPattern): string {
  const map: Record<DashPattern, string> = {
    'solid': 'solid',
    'dashed': 'dash',
    'dotted': 'sysDot',
    'dash-dot': 'dashDot',
    'long-dash': 'lgDash',
  };
  return map[pattern] || 'solid';
}

/**
 * Build a horizontal line element
 */
export function buildHorizontalLine(
  x: number,
  y: number,
  length: number,
  config: LineConfig | keyof typeof LINE_PRESETS = 'connector',
  baseId: string = 'line'
): SlideElement {
  const cfg = typeof config === 'string' ? LINE_PRESETS[config] : config;

  return {
    id: id(baseId),
    type: 'shape',
    x,
    y,
    w: length,
    h: 0,
    props: {
      shape: 'LINE',
      line: {
        color: cfg.color,
        width: cfg.width,
        dashType: mapDashPattern(cfg.dashPattern || 'solid'),
      },
    },
    shapeType: 'LINE',
    stroke: cfg.color,
    strokeWidth: cfg.width / 72, // Convert points to inches
    opacity: cfg.opacity,
    semantic: { role: 'connector', weight: 'structural' },
  };
}

/**
 * Build a vertical line element
 */
export function buildVerticalLine(
  x: number,
  y: number,
  length: number,
  config: LineConfig | keyof typeof LINE_PRESETS = 'connector',
  baseId: string = 'line'
): SlideElement {
  const cfg = typeof config === 'string' ? LINE_PRESETS[config] : config;

  return {
    id: id(baseId),
    type: 'shape',
    x,
    y,
    w: 0,
    h: length,
    props: {
      shape: 'LINE',
      line: {
        color: cfg.color,
        width: cfg.width,
        dashType: mapDashPattern(cfg.dashPattern || 'solid'),
      },
    },
    shapeType: 'LINE',
    stroke: cfg.color,
    strokeWidth: cfg.width / 72,
    opacity: cfg.opacity,
    semantic: { role: 'connector', weight: 'structural' },
  };
}

/**
 * Build a diagonal line between two points
 */
export function buildDiagonalLine(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  config: LineConfig | keyof typeof LINE_PRESETS = 'connector',
  baseId: string = 'line'
): SlideElement {
  const cfg = typeof config === 'string' ? LINE_PRESETS[config] : config;

  // Calculate bounding box
  const x = Math.min(x1, x2);
  const y = Math.min(y1, y2);
  const w = Math.abs(x2 - x1);
  const h = Math.abs(y2 - y1);

  // Determine flip direction
  const flipH = x1 > x2;
  const flipV = y1 > y2;

  return {
    id: id(baseId),
    type: 'connector',
    x, y, w, h,
    props: {
      style: cfg.dashPattern === 'solid' ? 'solid' : (cfg.dashPattern === 'dotted' ? 'dotted' : 'dashed'),
      color: cfg.color,
      weight: cfg.width,
      arrowEnd: cfg.endArrow !== 'none',
      arrowStart: cfg.startArrow !== 'none' && cfg.startArrow !== undefined,
      flipH,
      flipV,
    } as import('../../types/index.js').ConnectorProps,
    stroke: cfg.color,
    strokeWidth: cfg.width / 72,
    opacity: cfg.opacity,
    semantic: { role: 'connector', weight: 'structural' },
  };
}

/**
 * Build an L-shaped elbow connector
 */
export function buildElbowConnector(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  direction: 'horizontal-first' | 'vertical-first' = 'horizontal-first',
  config: LineConfig | keyof typeof LINE_PRESETS = 'connector',
  baseId: string = 'elbow'
): SlideElement[] {
  const cfg = typeof config === 'string' ? LINE_PRESETS[config] : config;
  const elements: SlideElement[] = [];

  if (direction === 'horizontal-first') {
    // Horizontal segment
    elements.push(buildHorizontalLine(x1, y1, x2 - x1, cfg, `${baseId}_h`));
    // Vertical segment
    elements.push(buildVerticalLine(x2, y1, y2 - y1, cfg, `${baseId}_v`));
  } else {
    // Vertical segment
    elements.push(buildVerticalLine(x1, y1, y2 - y1, cfg, `${baseId}_v`));
    // Horizontal segment
    elements.push(buildHorizontalLine(x1, y2, x2 - x1, cfg, `${baseId}_h`));
  }

  return elements;
}

/**
 * Build a curved connector path (approximated with line segments)
 */
export function buildCurvedConnector(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  curvature: number = 0.3, // 0 = straight, 1 = very curved
  config: LineConfig | keyof typeof LINE_PRESETS = 'connector',
  baseId: string = 'curve'
): SlideElement[] {
  const cfg = typeof config === 'string' ? LINE_PRESETS[config] : config;
  const elements: SlideElement[] = [];
  const segments = 8;

  // Calculate control point
  const midX = (x1 + x2) / 2;
  const midY = (y1 + y2) / 2;
  const dx = x2 - x1;
  const dy = y2 - y1;

  // Perpendicular offset for curve
  const offset = Math.sqrt(dx * dx + dy * dy) * curvature;
  const cpX = midX - (dy / Math.sqrt(dx * dx + dy * dy)) * offset;
  const cpY = midY + (dx / Math.sqrt(dx * dx + dy * dy)) * offset;

  // Generate points along quadratic bezier curve
  const points: Array<{ x: number; y: number }> = [];
  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    const u = 1 - t;

    // Quadratic bezier formula
    const px = u * u * x1 + 2 * u * t * cpX + t * t * x2;
    const py = u * u * y1 + 2 * u * t * cpY + t * t * y2;
    points.push({ x: px, y: py });
  }

  // Create line segments
  for (let i = 0; i < points.length - 1; i++) {
    const p1 = points[i];
    const p2 = points[i + 1];

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: Math.min(p1.x, p2.x),
      y: Math.min(p1.y, p2.y),
      w: Math.abs(p2.x - p1.x) || 0.001,
      h: Math.abs(p2.y - p1.y) || 0.001,
      props: {
        shape: 'LINE',
        line: {
          color: cfg.color,
          width: cfg.width,
          dashType: mapDashPattern(cfg.dashPattern || 'solid'),
        },
      },
      shapeType: 'LINE',
      stroke: cfg.color,
      strokeWidth: cfg.width / 72,
      opacity: cfg.opacity,
      semantic: { role: 'connector', weight: 'structural' },
    });
  }

  return elements;
}

/**
 * Build a decorative accent bar (thick colored line)
 */
export function buildAccentBar(
  x: number,
  y: number,
  length: number,
  thickness: number,
  color: string,
  direction: 'horizontal' | 'vertical' = 'horizontal',
  cornerRadius: number = 0,
  baseId: string = 'accent'
): SlideElement {
  const w = direction === 'horizontal' ? length : thickness;
  const h = direction === 'horizontal' ? thickness : length;

  return {
    id: id(baseId),
    type: 'shape',
    x, y, w, h,
    props: {
      shape: cornerRadius > 0 ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
      fill: color,
      rectRadius: cornerRadius,
    },
    fill: color,
    shapeType: cornerRadius > 0 ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
    cornerRadius,
    semantic: { role: 'accent_bar', weight: 'decorative' },
  };
}

/**
 * Build a dotted separator line
 */
export function buildDottedSeparator(
  x: number,
  y: number,
  length: number,
  direction: 'horizontal' | 'vertical' = 'horizontal',
  color: string = 'D1D5DB',
  dotSize: number = 0.04,
  gap: number = 0.08,
  baseId: string = 'dots'
): SlideElement[] {
  const elements: SlideElement[] = [];
  const totalSpacing = dotSize + gap;
  const numDots = Math.floor(length / totalSpacing);

  for (let i = 0; i < numDots; i++) {
    const pos = i * totalSpacing;
    const dotX = direction === 'horizontal' ? x + pos : x;
    const dotY = direction === 'horizontal' ? y : y + pos;

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: dotX,
      y: dotY,
      w: dotSize,
      h: dotSize,
      props: {
        shape: 'OVAL',
        fill: color,
      },
      fill: color,
      shapeType: 'OVAL',
      semantic: { role: 'divider', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build a gradient line (simulated with segments)
 */
export function buildGradientLine(
  x: number,
  y: number,
  length: number,
  colorStart: string,
  colorEnd: string,
  width: number = 2,
  direction: 'horizontal' | 'vertical' = 'horizontal',
  baseId: string = 'gradline'
): SlideElement[] {
  const elements: SlideElement[] = [];
  const segments = 10;
  const segmentLength = length / segments;

  for (let i = 0; i < segments; i++) {
    const t = i / (segments - 1);

    // Interpolate color
    const startRgb = hexToRgb(colorStart);
    const endRgb = hexToRgb(colorEnd);
    const r = Math.round(startRgb.r + (endRgb.r - startRgb.r) * t);
    const g = Math.round(startRgb.g + (endRgb.g - startRgb.g) * t);
    const b = Math.round(startRgb.b + (endRgb.b - startRgb.b) * t);
    const color = rgbToHex(r, g, b);

    const segX = direction === 'horizontal' ? x + (segmentLength * i) : x;
    const segY = direction === 'horizontal' ? y : y + (segmentLength * i);
    const segW = direction === 'horizontal' ? segmentLength + 0.01 : width / 72;
    const segH = direction === 'horizontal' ? width / 72 : segmentLength + 0.01;

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: segX,
      y: segY,
      w: segW,
      h: segH,
      props: {
        shape: 'RECTANGLE',
        fill: color,
      },
      fill: color,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  return elements;
}

// Helper functions
function hexToRgb(hex: string): { r: number; g: number; b: number } {
  const clean = hex.replace('#', '');
  const bigint = parseInt(clean, 16);
  return {
    r: (bigint >> 16) & 255,
    g: (bigint >> 8) & 255,
    b: bigint & 255,
  };
}

function rgbToHex(r: number, g: number, b: number): string {
  return [r, g, b]
    .map(x => Math.round(x).toString(16).padStart(2, '0'))
    .join('')
    .toUpperCase();
}
