/**
 * Base Beautification Rules
 *
 * Core rules applied to all elements: margins, spacing, grid snap,
 * contrast, and overflow detection.
 */

import type { SlideElement, ColorPalette } from '../types/index.js';
import { SLIDE, GAP, DENSITY_MULTIPLIER } from '../design-system/spacing.js';
import { contrastRatio, autoFixContrast } from './contrast.js';

type Density = 'compact' | 'comfortable' | 'spacious';

/**
 * Enforce minimum margins from slide edges
 * Skip decorative elements that intentionally extend to edges
 */
export function enforceMargins(
  elements: SlideElement[],
  minMargin: number = 0.4
): SlideElement[] {
  return elements.map(el => {
    // Skip decorative elements
    if (el.semantic?.role === 'decorative' || el.semantic?.role === 'background_shape') {
      return el;
    }

    let { x, y, w: w, h: h } = el;

    // Skip elements with already invalid dimensions (let renderer handle them)
    if (w <= 0 || h <= 0 || x < 0 || y < 0 || x > SLIDE.WIDTH || y > SLIDE.HEIGHT) {
      return el;
    }

    // Clamp left margin
    if (x < minMargin) {
      const diff = minMargin - x;
      x = minMargin;
      w = Math.max(0.1, w - diff);
    }

    // Clamp right margin
    const rightEdge = x + w;
    const maxRight = SLIDE.WIDTH - minMargin;
    if (rightEdge > maxRight) {
      w = Math.max(0.1, maxRight - x);
    }

    // Clamp top margin
    if (y < minMargin) {
      const diff = minMargin - y;
      y = minMargin;
      h = Math.max(0.1, h - diff);
    }

    // Clamp bottom margin
    const bottomEdge = y + h;
    const maxBottom = SLIDE.HEIGHT - minMargin;
    if (bottomEdge > maxBottom) {
      h = Math.max(0.1, maxBottom - y);
    }

    // Final validation: ensure dimensions stay positive
    w = Math.max(0.1, w);
    h = Math.max(0.1, h);

    return { ...el, x, y, w: w, h: h };
  });
}

/**
 * Enforce minimum gaps between elements in the same alignment group
 */
export function enforceMinGaps(
  elements: SlideElement[],
  density: Density = 'comfortable'
): SlideElement[] {
  const multiplier = DENSITY_MULTIPLIER[density];
  const minGap = GAP.SM * multiplier;

  // Group elements by alignment_group - only process elements with explicit groups
  const groups = new Map<string, SlideElement[]>();
  const ungrouped: SlideElement[] = [];

  for (const el of elements) {
    const groupId = el.spatial?.alignment_group;
    if (groupId) {
      if (!groups.has(groupId)) {
        groups.set(groupId, []);
      }
      groups.get(groupId)!.push(el);
    } else {
      ungrouped.push(el);
    }
  }

  // Start with ungrouped elements (they remain unchanged)
  const result: SlideElement[] = [...ungrouped];

  for (const [_groupId, groupElements] of groups) {
    if (groupElements.length < 2) {
      result.push(...groupElements);
      continue;
    }

    // Sort by x position for horizontal groups, y for vertical
    const isHorizontal = groupElements.every(
      (el, i, arr) => i === 0 || Math.abs(el.y - arr[0].y) < 0.5
    );

    if (isHorizontal) {
      groupElements.sort((a, b) => a.x - b.x);

      for (let i = 1; i < groupElements.length; i++) {
        const prev = groupElements[i - 1];
        const curr = groupElements[i];
        const gap = curr.x - (prev.x + prev.w);

        if (gap < minGap) {
          const shift = minGap - gap;
          groupElements[i] = { ...curr, x: curr.x + shift };

          // Shift all subsequent elements
          for (let j = i + 1; j < groupElements.length; j++) {
            groupElements[j] = {
              ...groupElements[j],
              x: groupElements[j].x + shift,
            };
          }
        }
      }
    } else {
      // Vertical alignment
      groupElements.sort((a, b) => a.y - b.y);

      for (let i = 1; i < groupElements.length; i++) {
        const prev = groupElements[i - 1];
        const curr = groupElements[i];
        const gap = curr.y - (prev.y + prev.h);

        if (gap < minGap) {
          const shift = minGap - gap;
          groupElements[i] = { ...curr, y: curr.y + shift };

          for (let j = i + 1; j < groupElements.length; j++) {
            groupElements[j] = {
              ...groupElements[j],
              y: groupElements[j].y + shift,
            };
          }
        }
      }
    }

    result.push(...groupElements);
  }

  return result;
}

/**
 * Snap element positions to a grid for visual consistency
 * Only adjust by small amounts to avoid breaking layout
 */
export function snapToGrid(
  elements: SlideElement[],
  gridSize: number = 0.1
): SlideElement[] {
  const maxAdjustment = 0.05;

  return elements.map(el => {
    // Skip decorative elements
    if (el.semantic?.role === 'decorative') {
      return el;
    }

    let { x, y } = el;

    // Snap x
    const nearestX = Math.round(x / gridSize) * gridSize;
    if (Math.abs(nearestX - x) <= maxAdjustment) {
      x = nearestX;
    }

    // Snap y
    const nearestY = Math.round(y / gridSize) * gridSize;
    if (Math.abs(nearestY - y) <= maxAdjustment) {
      y = nearestY;
    }

    return { ...el, x, y };
  });
}

/**
 * Check and fix text contrast against backgrounds
 */
export function checkTextContrast(
  elements: SlideElement[],
  palette: ColorPalette,
  slideBackground: string
): SlideElement[] {
  return elements.map(el => {
    if (el.type !== 'text') {
      return el;
    }

    const textColor = el.color || palette.textPrimary || palette.text;

    // Determine background color for this element
    // Check if it's inside a card or other container
    const bgColor = findBackgroundColor(el, elements, slideBackground);

    // Skip if we don't have a valid text color
    if (!textColor) return el;

    const ratio = contrastRatio(textColor, bgColor);

    // Check if large text (18pt+ or 14pt+ bold)
    const isLargeText = (el.fontSize || 16) >= 18 ||
      ((el.fontSize || 16) >= 14 && el.fontWeight === 'bold');

    const minRatio = isLargeText ? 3.0 : 4.5;

    if (ratio < minRatio) {
      const fixedColor = autoFixContrast(textColor, bgColor, minRatio);
      return { ...el, color: fixedColor };
    }

    return el;
  });
}

/**
 * Find the background color for an element
 */
function findBackgroundColor(
  element: SlideElement,
  allElements: SlideElement[],
  slideBackground: string
): string {
  // Check if element is inside a shape or card
  for (const other of allElements) {
    if (other.id === element.id) continue;
    if (other.type !== 'shape' && other.type !== 'node') continue;

    // Check if element is within the bounds of this shape
    const isInside =
      element.x >= other.x &&
      element.y >= other.y &&
      element.x + element.w <= other.x + other.w &&
      element.y + element.h <= other.y + other.h;

    if (isInside && other.fill) {
      return other.fill;
    }
  }

  return slideBackground;
}

/**
 * Detect and fix text overflow
 */
export function detectOverflow(elements: SlideElement[]): SlideElement[] {
  return elements.map(el => {
    if (el.type !== 'text') {
      return el;
    }

    const content = el.content || '';
    const fontSize = el.fontSize || 16;
    const containerWidth = el.w;

    // Estimate text w (rough approximation)
    const avgCharWidth = getAvgCharWidth(el.fontFamily || 'Calibri');
    const estimatedWidth = content.length * avgCharWidth * fontSize;

    // Convert to inches (assuming 72 points per inch)
    const textWidthInches = estimatedWidth / 72;

    // If text overflows, reduce font size
    if (textWidthInches > containerWidth) {
      let newFontSize = fontSize;
      let iterations = 0;

      while (textWidthInches * (newFontSize / fontSize) > containerWidth && iterations < 3) {
        newFontSize -= 2;
        iterations++;
      }

      // Don't go below minimum readable size
      newFontSize = Math.max(10, newFontSize);

      return { ...el, fontSize: newFontSize };
    }

    return el;
  });
}

/**
 * Get average character w factor for a font
 */
function getAvgCharWidth(fontFace: string): number {
  const ws: Record<string, number> = {
    'Calibri': 0.0075,
    'Arial': 0.0078,
    'Trebuchet MS': 0.0076,
    'Georgia': 0.0082,
    'Consolas': 0.0085,
    'Helvetica': 0.0078,
    'Times New Roman': 0.0072,
  };

  return ws[fontFace] || 0.0078;
}

/**
 * Apply density multiplier to spacing
 */
export function applyDensity(
  elements: SlideElement[],
  density: Density
): SlideElement[] {
  const multiplier = DENSITY_MULTIPLIER[density];

  if (multiplier === 1.0) {
    return elements;
  }

  // Find the centroid of all elements
  let sumX = 0, sumY = 0;
  for (const el of elements) {
    sumX += el.x + el.w / 2;
    sumY += el.y + el.h / 2;
  }
  const centerX = sumX / elements.length;
  const centerY = sumY / elements.length;

  // Scale positions relative to center
  return elements.map(el => {
    const elCenterX = el.x + el.w / 2;
    const elCenterY = el.y + el.h / 2;

    const offsetX = elCenterX - centerX;
    const offsetY = elCenterY - centerY;

    const newCenterX = centerX + offsetX * multiplier;
    const newCenterY = centerY + offsetY * multiplier;

    return {
      ...el,
      x: newCenterX - el.w / 2,
      y: newCenterY - el.h / 2,
    };
  });
}

/**
 * Check icon contrast against background
 */
export function checkIconContrast(
  elements: SlideElement[],
  slideBackground: string
): SlideElement[] {
  return elements.map(el => {
    if (el.type !== 'icon') {
      return el;
    }

    const iconColor = el.color || '#000000';
    const bgColor = findBackgroundColor(el, elements, slideBackground);

    const ratio = contrastRatio(iconColor, bgColor);

    // Icons need at least 3:1 contrast
    if (ratio < 3.0) {
      const fixedColor = autoFixContrast(iconColor, bgColor, 3.0);
      return { ...el, color: fixedColor };
    }

    return el;
  });
}

/**
 * Alignment tolerance in inches
 */
const ALIGNMENT_TOLERANCE = 0.05;

/**
 * Enforce text alignment properties based on element position and role
 */
export function enforceTextAlignment(elements: SlideElement[]): SlideElement[] {
  return elements.map(el => {
    if (el.type !== 'text') return el;

    // Determine expected alignment based on position
    const centerX = el.x + el.w / 2;
    const slideCenterX = SLIDE.WIDTH / 2;

    // If element is centered horizontally, enforce center alignment
    if (Math.abs(centerX - slideCenterX) < ALIGNMENT_TOLERANCE) {
      return { ...el, align: 'center' as const };
    }

    // Title elements should be left-aligned unless centered
    if (el.semantic?.role === 'slide_title' || el.semantic?.role === 'card_title') {
      if (!el.align) {
        return { ...el, align: 'left' as const };
      }
    }

    // Stat values should be center-aligned
    if (el.semantic?.role === 'hero_stat' || el.semantic?.role === 'supporting_stat') {
      return { ...el, align: 'center' as const };
    }

    return el;
  });
}

/**
 * Enforce axis alignment for elements in the same group
 * Elements in horizontal groups should share same Y baseline
 * Elements in vertical groups should share same X position
 */
export function enforceGroupAlignment(
  elements: SlideElement[],
  tolerance: number = ALIGNMENT_TOLERANCE
): SlideElement[] {
  // Group elements by alignment_group or semantic group_id
  const groups = new Map<string, SlideElement[]>();

  for (const el of elements) {
    const groupId = el.spatial?.alignment_group || el.semantic?.group_id;
    if (groupId) {
      if (!groups.has(groupId)) {
        groups.set(groupId, []);
      }
      groups.get(groupId)!.push(el);
    }
  }

  const result = new Map<string, SlideElement>();

  // Initialize with original elements
  for (const el of elements) {
    result.set(el.id, el);
  }

  for (const [_groupId, groupElements] of groups) {
    if (groupElements.length < 2) continue;

    // Determine if horizontal or vertical group
    const yValues = groupElements.map(el => el.y);
    const xValues = groupElements.map(el => el.x);
    const yRange = Math.max(...yValues) - Math.min(...yValues);
    const xRange = Math.max(...xValues) - Math.min(...xValues);

    const isHorizontalGroup = yRange < xRange;

    if (isHorizontalGroup) {
      // Horizontal group: align to common Y baseline (use median)
      const sortedY = [...yValues].sort((a, b) => a - b);
      const medianY = sortedY[Math.floor(sortedY.length / 2)];

      for (const el of groupElements) {
        // Only align if within reasonable range (3x tolerance)
        if (Math.abs(el.y - medianY) <= tolerance * 3) {
          result.set(el.id, { ...el, y: medianY });
        }
      }
    } else {
      // Vertical group: align to common X position
      const sortedX = [...xValues].sort((a, b) => a - b);
      const medianX = sortedX[Math.floor(sortedX.length / 2)];

      for (const el of groupElements) {
        if (Math.abs(el.x - medianX) <= tolerance * 3) {
          result.set(el.id, { ...el, x: medianX });
        }
      }
    }
  }

  return elements.map(el => result.get(el.id)!);
}
