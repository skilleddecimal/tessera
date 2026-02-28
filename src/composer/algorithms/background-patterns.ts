/**
 * Background Visual System
 *
 * Creates decorative background patterns and visual elements:
 * - Grid patterns
 * - Geometric shapes
 * - Gradient meshes
 * - Subtle textures
 * - Corner decorations
 */

import type { SlideElement } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;
import { SLIDE } from '../../design-system/spacing.js';

/**
 * Build a subtle grid pattern background
 */
export function buildGridPattern(
  options: {
    cellSize?: number;
    lineColor?: string;
    lineOpacity?: number;
    lineWidth?: number;
    style?: 'solid' | 'dashed' | 'dotted';
  } = {},
  baseId: string = 'grid'
): SlideElement[] {
  const {
    cellSize = 0.5,
    lineColor = 'E5E7EB',
    lineOpacity = 0.3,
    lineWidth = 0.003,
  } = options;

  const elements: SlideElement[] = [];
  const cols = Math.ceil(SLIDE.WIDTH / cellSize);
  const rows = Math.ceil(SLIDE.HEIGHT / cellSize);

  // Vertical lines
  for (let i = 0; i <= cols; i++) {
    const x = i * cellSize;
    elements.push({
      id: id(`${baseId}_v_${i}`),
      type: 'shape',
      x,
      y: 0,
      w: lineWidth,
      h: SLIDE.HEIGHT,
      props: {
        shape: 'RECTANGLE',
        fill: lineColor,
        opacity: lineOpacity,
      },
      fill: lineColor,
      opacity: lineOpacity,
      shapeType: 'RECTANGLE',
      semantic: { role: 'grid_line', weight: 'decorative' },
    });
  }

  // Horizontal lines
  for (let i = 0; i <= rows; i++) {
    const y = i * cellSize;
    elements.push({
      id: id(`${baseId}_h_${i}`),
      type: 'shape',
      x: 0,
      y,
      w: SLIDE.WIDTH,
      h: lineWidth,
      props: {
        shape: 'RECTANGLE',
        fill: lineColor,
        opacity: lineOpacity,
      },
      fill: lineColor,
      opacity: lineOpacity,
      shapeType: 'RECTANGLE',
      semantic: { role: 'grid_line', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build a dot grid pattern
 */
export function buildDotGrid(
  options: {
    spacing?: number;
    dotSize?: number;
    dotColor?: string;
    opacity?: number;
  } = {},
  baseId: string = 'dotgrid'
): SlideElement[] {
  const {
    spacing = 0.3,
    dotSize = 0.015,
    dotColor = 'D1D5DB',
    opacity = 0.4,
  } = options;

  const elements: SlideElement[] = [];
  const cols = Math.ceil(SLIDE.WIDTH / spacing);
  const rows = Math.ceil(SLIDE.HEIGHT / spacing);

  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) {
      elements.push({
        id: id(`${baseId}_${row}_${col}`),
        type: 'shape',
        x: (col * spacing) + (spacing / 2) - (dotSize / 2),
        y: (row * spacing) + (spacing / 2) - (dotSize / 2),
        w: dotSize,
        h: dotSize,
        props: {
          shape: 'OVAL',
          fill: dotColor,
          opacity,
        },
        fill: dotColor,
        opacity,
        shapeType: 'OVAL',
        semantic: { role: 'decorative', weight: 'decorative' },
      });
    }
  }

  return elements;
}

/**
 * Build decorative corner shapes
 */
export function buildCornerDecorations(
  options: {
    color?: string;
    opacity?: number;
    size?: number;
    corners?: ('top-left' | 'top-right' | 'bottom-left' | 'bottom-right')[];
    style?: 'arc' | 'triangle' | 'rectangle' | 'gradient';
  } = {},
  baseId: string = 'corner'
): SlideElement[] {
  const {
    color = '6366F1',
    opacity = 0.15,
    size = 2,
    corners = ['top-right', 'bottom-left'],
    style = 'arc',
  } = options;

  const elements: SlideElement[] = [];

  for (const corner of corners) {
    let x = 0;
    let y = 0;

    switch (corner) {
      case 'top-left':
        x = 0;
        y = 0;
        break;
      case 'top-right':
        x = SLIDE.WIDTH - size;
        y = 0;
        break;
      case 'bottom-left':
        x = 0;
        y = SLIDE.HEIGHT - size;
        break;
      case 'bottom-right':
        x = SLIDE.WIDTH - size;
        y = SLIDE.HEIGHT - size;
        break;
    }

    if (style === 'arc') {
      // Quadrant arc shape
      elements.push({
        id: id(`${baseId}_${corner}`),
        type: 'shape',
        x,
        y,
        w: size,
        h: size,
        props: {
          shape: 'OVAL',
          fill: color,
          opacity,
        },
        fill: color,
        opacity,
        shapeType: 'OVAL',
        semantic: { role: 'decorative_element', weight: 'decorative' },
      });
    } else if (style === 'triangle') {
      // Triangle pointing into corner
      elements.push({
        id: id(`${baseId}_${corner}`),
        type: 'shape',
        x,
        y,
        w: size,
        h: size,
        props: {
          shape: 'TRIANGLE',
          fill: color,
          opacity,
        },
        fill: color,
        opacity,
        shapeType: 'TRIANGLE',
        semantic: { role: 'decorative_element', weight: 'decorative' },
      });
    } else {
      // Rectangle
      elements.push({
        id: id(`${baseId}_${corner}`),
        type: 'shape',
        x,
        y,
        w: size,
        h: size,
        props: {
          shape: 'RECTANGLE',
          fill: color,
          opacity,
        },
        fill: color,
        opacity,
        shapeType: 'RECTANGLE',
        semantic: { role: 'decorative_element', weight: 'decorative' },
      });
    }
  }

  return elements;
}

/**
 * Build a gradient mesh background (simulated)
 */
export function buildGradientMesh(
  colors: string[], // 4 colors for corners [TL, TR, BL, BR]
  options: {
    segments?: number;
    opacity?: number;
  } = {},
  baseId: string = 'mesh'
): SlideElement[] {
  const {
    segments = 6,
    opacity = 0.3,
  } = options;

  const elements: SlideElement[] = [];
  const [colorTL, colorTR, colorBL, colorBR] = colors;

  const cellW = SLIDE.WIDTH / segments;
  const cellH = SLIDE.HEIGHT / segments;

  for (let row = 0; row < segments; row++) {
    for (let col = 0; col < segments; col++) {
      // Bilinear interpolation for mesh color
      const tx = col / (segments - 1);
      const ty = row / (segments - 1);

      // Interpolate horizontally at top and bottom
      const topColor = interpolateColor(colorTL, colorTR, tx);
      const bottomColor = interpolateColor(colorBL, colorBR, tx);

      // Interpolate vertically
      const cellColor = interpolateColor(topColor, bottomColor, ty);

      elements.push({
        id: id(`${baseId}_${row}_${col}`),
        type: 'shape',
        x: col * cellW,
        y: row * cellH,
        w: cellW + 0.01, // Slight overlap to prevent gaps
        h: cellH + 0.01,
        props: {
          shape: 'RECTANGLE',
          fill: cellColor,
          opacity,
        },
        fill: cellColor,
        opacity,
        shapeType: 'RECTANGLE',
        semantic: { role: 'background', weight: 'decorative' },
      });
    }
  }

  return elements;
}

/**
 * Build abstract blob shapes
 */
export function buildBlobDecoration(
  x: number,
  y: number,
  size: number,
  color: string,
  options: {
    opacity?: number;
    blur?: boolean;
  } = {},
  baseId: string = 'blob'
): SlideElement[] {
  const { opacity = 0.2, blur = true } = options;
  const elements: SlideElement[] = [];

  // Main blob (large oval)
  elements.push({
    id: id(`${baseId}_main`),
    type: 'shape',
    x,
    y,
    w: size,
    h: size * 0.8,
    props: {
      shape: 'OVAL',
      fill: color,
      opacity: opacity * 0.8,
    },
    fill: color,
    opacity: opacity * 0.8,
    shapeType: 'OVAL',
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  if (blur) {
    // Blur layers (larger, more transparent ovals)
    for (let i = 1; i <= 3; i++) {
      const scale = 1 + (i * 0.15);
      const layerOpacity = opacity * (0.3 / i);

      elements.push({
        id: id(`${baseId}_blur_${i}`),
        type: 'shape',
        x: x - (size * (scale - 1) / 2),
        y: y - (size * 0.8 * (scale - 1) / 2),
        w: size * scale,
        h: size * 0.8 * scale,
        props: {
          shape: 'OVAL',
          fill: color,
          opacity: layerOpacity,
        },
        fill: color,
        opacity: layerOpacity,
        shapeType: 'OVAL',
        semantic: { role: 'decorative_element', weight: 'decorative' },
      });
    }
  }

  return elements;
}

/**
 * Build a wave pattern along bottom edge
 */
export function buildWavePattern(
  options: {
    color?: string;
    opacity?: number;
    amplitude?: number;
    frequency?: number;
    yOffset?: number;
  } = {},
  baseId: string = 'wave'
): SlideElement[] {
  const {
    color = '6366F1',
    opacity = 0.1,
    amplitude = 0.3,
    frequency = 3,
    yOffset = SLIDE.HEIGHT - 1,
  } = options;

  const elements: SlideElement[] = [];
  const segments = 30;
  const segmentWidth = SLIDE.WIDTH / segments;

  for (let i = 0; i < segments; i++) {
    const x = i * segmentWidth;
    const phase = (i / segments) * frequency * Math.PI * 2;
    const waveY = yOffset + Math.sin(phase) * amplitude;
    const height = SLIDE.HEIGHT - waveY;

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x,
      y: waveY,
      w: segmentWidth + 0.01,
      h: height,
      props: {
        shape: 'RECTANGLE',
        fill: color,
        opacity,
      },
      fill: color,
      opacity,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative_element', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build diagonal stripes pattern
 */
export function buildDiagonalStripes(
  options: {
    color?: string;
    opacity?: number;
    stripeWidth?: number;
    gap?: number;
    angle?: number;
  } = {},
  baseId: string = 'stripes'
): SlideElement[] {
  const {
    color = 'E5E7EB',
    opacity = 0.15,
    stripeWidth = 0.05,
    gap = 0.4,
    angle = 45,
  } = options;

  const elements: SlideElement[] = [];

  // Calculate diagonal length
  const diagonal = Math.sqrt(SLIDE.WIDTH ** 2 + SLIDE.HEIGHT ** 2);
  const stripeCount = Math.ceil(diagonal / (stripeWidth + gap)) + 5;

  for (let i = -stripeCount; i < stripeCount; i++) {
    const offset = i * (stripeWidth + gap);

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: offset - 2,
      y: 0,
      w: stripeWidth,
      h: diagonal,
      props: {
        shape: 'RECTANGLE',
        fill: color,
        opacity,
        rotation: angle,
      },
      fill: color,
      opacity,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative_element', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build a subtle noise/grain texture (dot-based)
 */
export function buildNoiseTexture(
  options: {
    density?: number; // dots per inch
    color?: string;
    opacity?: number;
    maxSize?: number;
    minSize?: number;
  } = {},
  baseId: string = 'noise'
): SlideElement[] {
  const {
    density = 8,
    color = '808080',
    opacity = 0.05,
    maxSize = 0.015,
    minSize = 0.005,
  } = options;

  const elements: SlideElement[] = [];
  const totalDots = Math.floor(SLIDE.WIDTH * SLIDE.HEIGHT * density);

  // Use deterministic "random" based on position
  for (let i = 0; i < Math.min(totalDots, 200); i++) {
    // Pseudo-random distribution
    const seed = i * 1.618033988749;
    const x = (seed * 7.919) % SLIDE.WIDTH;
    const y = (seed * 6.283) % SLIDE.HEIGHT;
    const size = minSize + ((seed * 3.141) % 1) * (maxSize - minSize);
    const dotOpacity = opacity * (0.5 + ((seed * 2.718) % 1) * 0.5);

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: x - size / 2,
      y: y - size / 2,
      w: size,
      h: size,
      props: {
        shape: 'OVAL',
        fill: color,
        opacity: dotOpacity,
      },
      fill: color,
      opacity: dotOpacity,
      shapeType: 'OVAL',
      semantic: { role: 'decorative', weight: 'decorative' },
    });
  }

  return elements;
}

/**
 * Build a vignette effect (dark edges)
 */
export function buildVignette(
  options: {
    color?: string;
    intensity?: number;
    innerRadius?: number;
  } = {},
  baseId: string = 'vignette'
): SlideElement[] {
  const {
    color = '000000',
    intensity = 0.3,
    innerRadius = 0.6,
  } = options;

  const elements: SlideElement[] = [];
  const layers = 8;
  const centerX = SLIDE.WIDTH / 2;
  const centerY = SLIDE.HEIGHT / 2;

  for (let i = layers; i > 0; i--) {
    const t = i / layers;
    const scale = innerRadius + (1 - innerRadius) * t;
    const w = SLIDE.WIDTH * scale * 1.2;
    const h = SLIDE.HEIGHT * scale * 1.2;
    const layerOpacity = intensity * (1 - (i / layers)) * 0.8;

    elements.push({
      id: id(`${baseId}_${i}`),
      type: 'shape',
      x: centerX - w / 2,
      y: centerY - h / 2,
      w,
      h,
      props: {
        shape: 'OVAL',
        fill: color,
        opacity: layerOpacity,
      },
      fill: color,
      opacity: layerOpacity,
      shapeType: 'OVAL',
      semantic: { role: 'overlay', weight: 'decorative' },
    });
  }

  return elements;
}

// Helper function
function interpolateColor(colorA: string, colorB: string, t: number): string {
  const a = hexToRgb(colorA);
  const b = hexToRgb(colorB);

  return rgbToHex(
    a.r + (b.r - a.r) * t,
    a.g + (b.g - a.g) * t,
    a.b + (b.b - a.b) * t
  );
}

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
