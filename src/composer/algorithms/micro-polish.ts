/**
 * Micro-Polish Elements
 *
 * Subtle visual enhancements that add professional polish:
 * - Pill badges and tags
 * - Progress indicators
 * - Status dots
 * - Decorative accents
 * - Subtle animations hints
 */

import type { SlideElement } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;

/**
 * Build a pill-shaped badge
 */
export function buildPillBadge(
  x: number,
  y: number,
  text: string,
  options: {
    bgColor?: string;
    textColor?: string;
    fontSize?: number;
    padding?: number;
  } = {},
  baseId: string = 'badge'
): SlideElement[] {
  const {
    bgColor = '6366F1',
    textColor = 'FFFFFF',
    fontSize = 10,
    padding = 0.08,
  } = options;

  // Estimate width based on text length
  const charWidth = fontSize / 72 * 0.5; // Approximate character width
  const textWidth = text.length * charWidth;
  const w = textWidth + (padding * 2);
  const h = (fontSize / 72) + (padding * 2);
  const cornerRadius = h / 2; // Full pill shape

  return [
    // Background pill
    {
      id: id(`${baseId}_bg`),
      type: 'shape',
      x, y, w, h,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: bgColor,
        rectRadius: cornerRadius,
      },
      fill: bgColor,
      shapeType: 'ROUNDED_RECTANGLE',
      cornerRadius,
      semantic: { role: 'badge', weight: 'secondary' },
    },
    // Text label
    {
      id: id(`${baseId}_text`),
      type: 'text',
      x: x + padding,
      y: y + padding,
      w: textWidth,
      h: fontSize / 72,
      props: {
        content: text,
        fontSize,
        fontFace: 'Inter',
        color: textColor,
        align: 'center',
        valign: 'middle',
        bold: true,
      },
      content: text,
      fontSize,
      color: textColor,
      align: 'center',
      semantic: { role: 'badge_text', weight: 'secondary' },
    },
  ];
}

/**
 * Build a status dot indicator
 */
export function buildStatusDot(
  x: number,
  y: number,
  status: 'success' | 'warning' | 'error' | 'info' | 'neutral',
  size: number = 0.08,
  options: {
    pulse?: boolean;
    ring?: boolean;
  } = {},
  baseId: string = 'status'
): SlideElement[] {
  const colors: Record<string, string> = {
    success: '10B981',
    warning: 'F59E0B',
    error: 'EF4444',
    info: '3B82F6',
    neutral: '9CA3AF',
  };

  const color = colors[status];
  const elements: SlideElement[] = [];

  // Optional outer ring
  if (options.ring) {
    elements.push({
      id: id(`${baseId}_ring`),
      type: 'shape',
      x: x - size * 0.25,
      y: y - size * 0.25,
      w: size * 1.5,
      h: size * 1.5,
      props: {
        shape: 'OVAL',
        fill: color,
        opacity: 0.25,
      },
      fill: color,
      opacity: 0.25,
      shapeType: 'OVAL',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  // Main dot
  elements.push({
    id: id(`${baseId}_dot`),
    type: 'shape',
    x, y,
    w: size,
    h: size,
    props: {
      shape: 'OVAL',
      fill: color,
    },
    fill: color,
    shapeType: 'OVAL',
    semantic: { role: 'status_text', weight: 'secondary' },
  });

  return elements;
}

/**
 * Build a progress indicator bar
 */
export function buildProgressBar(
  x: number,
  y: number,
  w: number,
  progress: number, // 0-1
  options: {
    height?: number;
    trackColor?: string;
    fillColor?: string;
    showPercentage?: boolean;
    rounded?: boolean;
  } = {},
  baseId: string = 'progress'
): SlideElement[] {
  const {
    height = 0.08,
    trackColor = 'E5E7EB',
    fillColor = '6366F1',
    showPercentage = false,
    rounded = true,
  } = options;

  const cornerRadius = rounded ? height / 2 : 0;
  const elements: SlideElement[] = [];

  // Track (background)
  elements.push({
    id: id(`${baseId}_track`),
    type: 'shape',
    x, y, w, h: height,
    props: {
      shape: rounded ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
      fill: trackColor,
      rectRadius: cornerRadius,
    },
    fill: trackColor,
    shapeType: rounded ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
    cornerRadius,
    semantic: { role: 'progress_background', weight: 'structural' },
  });

  // Fill (progress)
  const fillWidth = Math.max(height, w * Math.min(1, Math.max(0, progress)));
  elements.push({
    id: id(`${baseId}_fill`),
    type: 'shape',
    x, y,
    w: fillWidth,
    h: height,
    props: {
      shape: rounded ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
      fill: fillColor,
      rectRadius: cornerRadius,
    },
    fill: fillColor,
    shapeType: rounded ? 'ROUNDED_RECTANGLE' : 'RECTANGLE',
    cornerRadius,
    semantic: { role: 'progress_fill', weight: 'primary' },
  });

  // Percentage label
  if (showPercentage) {
    const percentage = Math.round(progress * 100);
    elements.push({
      id: id(`${baseId}_label`),
      type: 'text',
      x: x + w + 0.08,
      y: y - 0.02,
      w: 0.4,
      h: height + 0.04,
      props: {
        content: `${percentage}%`,
        fontSize: 10,
        fontFace: 'Inter',
        color: '6B7280',
        align: 'left',
        valign: 'middle',
      },
      content: `${percentage}%`,
      fontSize: 10,
      color: '6B7280',
      semantic: { role: 'percentage', weight: 'secondary' },
    });
  }

  return elements;
}

/**
 * Build a circular progress indicator
 */
export function buildCircularProgress(
  x: number,
  y: number,
  size: number,
  progress: number, // 0-1
  options: {
    strokeWidth?: number;
    trackColor?: string;
    fillColor?: string;
    showPercentage?: boolean;
  } = {},
  baseId: string = 'circular'
): SlideElement[] {
  const {
    strokeWidth = 0.03,
    trackColor = 'E5E7EB',
    fillColor = '6366F1',
    showPercentage = true,
  } = options;

  const elements: SlideElement[] = [];

  // Track (full circle)
  elements.push({
    id: id(`${baseId}_track`),
    type: 'shape',
    x, y,
    w: size,
    h: size,
    props: {
      shape: 'OVAL',
      line: {
        color: trackColor,
        width: strokeWidth * 72,
      },
    },
    shapeType: 'OVAL',
    stroke: trackColor,
    strokeWidth,
    semantic: { role: 'progress_background', weight: 'structural' },
  });

  // Progress arc (approximated with multiple segments)
  // Since pptxgenjs doesn't support arcs, we use partial opacity overlays
  const progressAngle = progress * 360;
  const segments = Math.ceil(progressAngle / 30);

  for (let i = 0; i < segments; i++) {
    const angle = (i / segments) * progressAngle;
    const nextAngle = ((i + 1) / segments) * progressAngle;
    const midAngle = (angle + nextAngle) / 2;

    // Convert to radians
    const rad = (midAngle - 90) * (Math.PI / 180);

    // Calculate position on circle
    const r = (size / 2) - (strokeWidth / 2);
    const cx = x + size / 2;
    const cy = y + size / 2;

    const dotX = cx + Math.cos(rad) * r - strokeWidth / 2;
    const dotY = cy + Math.sin(rad) * r - strokeWidth / 2;

    elements.push({
      id: id(`${baseId}_seg_${i}`),
      type: 'shape',
      x: dotX,
      y: dotY,
      w: strokeWidth,
      h: strokeWidth,
      props: {
        shape: 'OVAL',
        fill: fillColor,
      },
      fill: fillColor,
      shapeType: 'OVAL',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  // Center percentage
  if (showPercentage) {
    const percentage = Math.round(progress * 100);
    elements.push({
      id: id(`${baseId}_label`),
      type: 'text',
      x: x,
      y: y + (size / 2) - 0.1,
      w: size,
      h: 0.2,
      props: {
        content: `${percentage}%`,
        fontSize: size * 20, // Scale with size
        fontFace: 'Inter',
        color: '1F2937',
        bold: true,
        align: 'center',
        valign: 'middle',
      },
      content: `${percentage}%`,
      fontSize: size * 20,
      fontWeight: 'bold',
      color: '1F2937',
      align: 'center',
      semantic: { role: 'percentage', weight: 'primary' },
    });
  }

  return elements;
}

/**
 * Build a decorative corner accent
 */
export function buildCornerAccent(
  x: number,
  y: number,
  w: number,
  h: number,
  corner: 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right',
  color: string = '6366F1',
  size: number = 0.15,
  baseId: string = 'corner'
): SlideElement[] {
  const elements: SlideElement[] = [];

  let lineX = x;
  let lineY = y;
  let line2X = x;
  let line2Y = y;
  let lineW = size;
  let lineH = 0.02;
  let line2W = 0.02;
  let line2H = size;

  switch (corner) {
    case 'top-left':
      lineX = x;
      lineY = y;
      line2X = x;
      line2Y = y;
      break;
    case 'top-right':
      lineX = x + w - size;
      lineY = y;
      line2X = x + w - 0.02;
      line2Y = y;
      break;
    case 'bottom-left':
      lineX = x;
      lineY = y + h - 0.02;
      line2X = x;
      line2Y = y + h - size;
      break;
    case 'bottom-right':
      lineX = x + w - size;
      lineY = y + h - 0.02;
      line2X = x + w - 0.02;
      line2Y = y + h - size;
      break;
  }

  // Horizontal line
  elements.push({
    id: id(`${baseId}_h`),
    type: 'shape',
    x: lineX,
    y: lineY,
    w: lineW,
    h: lineH,
    props: {
      shape: 'RECTANGLE',
      fill: color,
    },
    fill: color,
    shapeType: 'RECTANGLE',
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  // Vertical line
  elements.push({
    id: id(`${baseId}_v`),
    type: 'shape',
    x: line2X,
    y: line2Y,
    w: line2W,
    h: line2H,
    props: {
      shape: 'RECTANGLE',
      fill: color,
    },
    fill: color,
    shapeType: 'RECTANGLE',
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  return elements;
}

/**
 * Build a star rating indicator
 */
export function buildStarRating(
  x: number,
  y: number,
  rating: number, // 0-5
  size: number = 0.15,
  options: {
    filledColor?: string;
    emptyColor?: string;
    gap?: number;
  } = {},
  baseId: string = 'rating'
): SlideElement[] {
  const {
    filledColor = 'F59E0B',
    emptyColor = 'E5E7EB',
    gap = 0.03,
  } = options;

  const elements: SlideElement[] = [];
  const totalStars = 5;

  for (let i = 0; i < totalStars; i++) {
    const starX = x + (i * (size + gap));
    const isFilled = i < Math.floor(rating);
    const isPartial = !isFilled && i < rating;

    // Star shape (using circle as placeholder since stars are complex)
    elements.push({
      id: id(`${baseId}_star_${i}`),
      type: 'shape',
      x: starX,
      y,
      w: size,
      h: size,
      props: {
        shape: 'OVAL', // Simplified - would use star icon in real implementation
        fill: isFilled ? filledColor : (isPartial ? filledColor : emptyColor),
        opacity: isPartial ? 0.5 : 1,
      },
      fill: isFilled ? filledColor : (isPartial ? filledColor : emptyColor),
      opacity: isPartial ? 0.5 : 1,
      shapeType: 'OVAL',
      semantic: { role: 'rating', weight: 'secondary' },
    });
  }

  return elements;
}

/**
 * Build a numbered step indicator
 */
export function buildStepNumber(
  x: number,
  y: number,
  number: number,
  options: {
    size?: number;
    bgColor?: string;
    textColor?: string;
    active?: boolean;
  } = {},
  baseId: string = 'step'
): SlideElement[] {
  const {
    size = 0.25,
    bgColor = '6366F1',
    textColor = 'FFFFFF',
    active = true,
  } = options;

  return [
    // Circle background
    {
      id: id(`${baseId}_bg`),
      type: 'shape',
      x, y,
      w: size,
      h: size,
      props: {
        shape: 'OVAL',
        fill: active ? bgColor : 'E5E7EB',
      },
      fill: active ? bgColor : 'E5E7EB',
      shapeType: 'OVAL',
      semantic: { role: 'step_number_bg', weight: 'structural' },
    },
    // Number text
    {
      id: id(`${baseId}_num`),
      type: 'text',
      x,
      y: y + (size / 2) - 0.08,
      w: size,
      h: 0.16,
      props: {
        content: String(number),
        fontSize: size * 40, // Scale with size
        fontFace: 'Inter',
        color: active ? textColor : '9CA3AF',
        bold: true,
        align: 'center',
        valign: 'middle',
      },
      content: String(number),
      fontSize: size * 40,
      fontWeight: 'bold',
      color: active ? textColor : '9CA3AF',
      align: 'center',
      semantic: { role: 'step_number', weight: 'primary' },
    },
  ];
}

/**
 * Build a check mark indicator
 */
export function buildCheckMark(
  x: number,
  y: number,
  size: number = 0.15,
  color: string = '10B981',
  baseId: string = 'check'
): SlideElement[] {
  // Approximate check mark with two rectangles
  const strokeWidth = size * 0.2;

  return [
    // Short stroke (bottom-left to middle)
    {
      id: id(`${baseId}_short`),
      type: 'shape',
      x: x + size * 0.1,
      y: y + size * 0.5,
      w: size * 0.35,
      h: strokeWidth,
      props: {
        shape: 'RECTANGLE',
        fill: color,
        rotation: 45,
      },
      fill: color,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative', weight: 'decorative' },
    },
    // Long stroke (middle to top-right)
    {
      id: id(`${baseId}_long`),
      type: 'shape',
      x: x + size * 0.3,
      y: y + size * 0.25,
      w: size * 0.6,
      h: strokeWidth,
      props: {
        shape: 'RECTANGLE',
        fill: color,
        rotation: -45,
      },
      fill: color,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative', weight: 'decorative' },
    },
  ];
}

/**
 * Build a decorative dot pattern
 */
export function buildDotPattern(
  x: number,
  y: number,
  w: number,
  h: number,
  options: {
    dotSize?: number;
    gap?: number;
    color?: string;
    opacity?: number;
  } = {},
  baseId: string = 'dots'
): SlideElement[] {
  const {
    dotSize = 0.02,
    gap = 0.08,
    color = 'D1D5DB',
    opacity = 0.4,
  } = options;

  const elements: SlideElement[] = [];
  const cols = Math.floor(w / gap);
  const rows = Math.floor(h / gap);

  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) {
      elements.push({
        id: id(`${baseId}_${row}_${col}`),
        type: 'shape',
        x: x + (col * gap) + (gap - dotSize) / 2,
        y: y + (row * gap) + (gap - dotSize) / 2,
        w: dotSize,
        h: dotSize,
        props: {
          shape: 'OVAL',
          fill: color,
          opacity,
        },
        fill: color,
        opacity,
        shapeType: 'OVAL',
        semantic: { role: 'decorative', weight: 'decorative' },
      });
    }
  }

  return elements;
}
