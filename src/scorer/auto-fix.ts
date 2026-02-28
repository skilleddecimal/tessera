/**
 * Auto-Fix Engine
 *
 * Automatically repairs detected defects where possible.
 */

import type { SlideElement, ColorPalette } from '../types/index.js';
import { fixOverlaps } from './overlap-detector.js';
import { fixOverflow } from './overflow-detector.js';
import { autoFixContrast, contrastRatio } from '../beautifier/contrast.js';
import { SLIDE } from '../design-system/spacing.js';

export interface AutoFixResult {
  elements: SlideElement[];
  fixesApplied: string[];
  unfixableDefects: string[];
}

/**
 * Apply all auto-fixes to slide elements
 */
export function autoFix(
  elements: SlideElement[],
  palette: ColorPalette,
  slideBackground: string
): AutoFixResult {
  let result = [...elements];
  const fixesApplied: string[] = [];
  const unfixableDefects: string[] = [];

  // Fix 1: Resolve overlaps
  const beforeOverlapFix = result.length;
  result = fixOverlaps(result);
  if (result.some((el, i) => el !== elements[i])) {
    fixesApplied.push('Resolved element overlaps');
  }

  // Fix 2: Resolve text overflow
  result = fixOverflow(result);
  if (result.some((el, i) => el.fontSize !== elements[i]?.fontSize)) {
    fixesApplied.push('Reduced font size to fix overflow');
  }

  // Fix 3: Fix margin violations
  result = fixMargins(result);
  if (result.some((el, i) => el.x !== elements[i]?.x || el.y !== elements[i]?.y)) {
    fixesApplied.push('Clamped elements to margins');
  }

  // Fix 4: Fix contrast issues
  result = fixContrast(result, palette, slideBackground);
  if (result.some((el, i) => el.color !== elements[i]?.color)) {
    fixesApplied.push('Adjusted text colors for contrast');
  }

  // Fix 5: Equalize spacing in groups
  result = equalizeSpacing(result);
  if (result.some((el, i) => el.x !== elements[i]?.x || el.y !== elements[i]?.y)) {
    fixesApplied.push('Equalized spacing in element groups');
  }

  return {
    elements: result,
    fixesApplied,
    unfixableDefects,
  };
}

/**
 * Fix margin violations
 */
function fixMargins(elements: SlideElement[]): SlideElement[] {
  const minMargin = 0.4;

  return elements.map(el => {
    // Skip decorative elements
    if (el.semantic?.role === 'decorative' || el.semantic?.role === 'background_shape') {
      return el;
    }

    let { x, y, w, h } = el;

    // Skip elements with already invalid dimensions (let renderer handle them)
    if (w <= 0 || h <= 0 || x < 0 || y < 0 || x > SLIDE.WIDTH || y > SLIDE.HEIGHT) {
      return el;
    }

    let changed = false;

    // Clamp left
    if (x < minMargin) {
      const diff = minMargin - x;
      x = minMargin;
      w = Math.max(0.5, w - diff);
      changed = true;
    }

    // Clamp right
    if (x + w > SLIDE.WIDTH - minMargin) {
      w = Math.max(0.5, SLIDE.WIDTH - minMargin - x);
      changed = true;
    }

    // Clamp top
    if (y < minMargin) {
      const diff = minMargin - y;
      y = minMargin;
      h = Math.max(0.3, h - diff);
      changed = true;
    }

    // Clamp bottom
    if (y + h > SLIDE.HEIGHT - minMargin) {
      h = Math.max(0.3, SLIDE.HEIGHT - minMargin - y);
      changed = true;
    }

    // Final validation: ensure dimensions stay positive
    w = Math.max(0.1, w);
    h = Math.max(0.1, h);

    return changed ? { ...el, x, y, w, h } : el;
  });
}

/**
 * Fix contrast issues
 */
function fixContrast(
  elements: SlideElement[],
  palette: ColorPalette,
  slideBackground: string
): SlideElement[] {
  return elements.map(el => {
    if (el.type !== 'text' || !el.color) {
      return el;
    }

    // Determine background for this element
    const bgColor = findBackgroundColor(el, elements, slideBackground);
    const ratio = contrastRatio(el.color, bgColor);

    // Check if large text
    const isLargeText = (el.fontSize || 16) >= 18;
    const minRatio = isLargeText ? 3.0 : 4.5;

    if (ratio < minRatio) {
      const fixedColor = autoFixContrast(el.color, bgColor, minRatio);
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
  // Check if element is inside a shape
  for (const other of allElements) {
    if (other.id === element.id) continue;
    if (other.type !== 'shape' && other.type !== 'node') continue;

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
 * Equalize spacing between elements in the same group
 * Only applies to truly linear (1D) arrangements - single row or single column
 * Skips 2D grid layouts to avoid corrupting positions
 */
function equalizeSpacing(elements: SlideElement[]): SlideElement[] {
  // Only use explicit alignment_group, not semantic group_id
  // semantic.group_id includes 2D grids which shouldn't be linearized
  const groups = new Map<string, SlideElement[]>();

  for (const el of elements) {
    const groupId = el.spatial?.alignment_group;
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

  // Process each group
  for (const [_groupId, groupElements] of groups) {
    if (groupElements.length < 3) continue;

    // Check if this is a true horizontal line (all elements at same Y, tolerance 0.3")
    const yValues = groupElements.map(el => el.y);
    const minY = Math.min(...yValues);
    const maxY = Math.max(...yValues);
    const isHorizontalLine = (maxY - minY) < 0.3;

    // Check if this is a true vertical line (all elements at same X, tolerance 0.3")
    const xValues = groupElements.map(el => el.x);
    const minX = Math.min(...xValues);
    const maxX = Math.max(...xValues);
    const isVerticalLine = (maxX - minX) < 0.3;

    // Skip if neither a horizontal nor vertical line (e.g., 2D grid)
    if (!isHorizontalLine && !isVerticalLine) {
      continue;
    }

    if (isHorizontalLine) {
      // Sort by x
      groupElements.sort((a, b) => a.x - b.x);

      // Calculate average gap
      const gaps: number[] = [];
      for (let i = 1; i < groupElements.length; i++) {
        const gap = groupElements[i].x - (groupElements[i - 1].x + groupElements[i - 1].w);
        gaps.push(gap);
      }

      const avgGap = gaps.reduce((a, b) => a + b, 0) / gaps.length;
      const variance = gaps.reduce((sum, g) => sum + Math.pow(g - avgGap, 2), 0) / gaps.length;

      // Only fix if variance is significant and avgGap is reasonable
      if (variance > 0.02 && avgGap > 0 && avgGap < 2.0) {
        // Calculate final position to ensure it stays on slide
        const lastEl = groupElements[groupElements.length - 1];
        let totalWidth = groupElements.reduce((sum, el) => sum + el.w, 0);
        totalWidth += avgGap * (groupElements.length - 1);
        const finalRight = groupElements[0].x + totalWidth;

        // Skip if would overflow slide
        if (finalRight > SLIDE.WIDTH - 0.4) {
          continue;
        }

        // Redistribute with equal gaps
        let currentX = groupElements[0].x;

        for (let i = 0; i < groupElements.length; i++) {
          const el = groupElements[i];
          result.set(el.id, { ...el, x: currentX });
          currentX += el.w + avgGap;
        }
      }
    } else if (isVerticalLine) {
      // Vertical arrangement - sort by y
      groupElements.sort((a, b) => a.y - b.y);

      const gaps: number[] = [];
      for (let i = 1; i < groupElements.length; i++) {
        const gap = groupElements[i].y - (groupElements[i - 1].y + groupElements[i - 1].h);
        gaps.push(gap);
      }

      const avgGap = gaps.reduce((a, b) => a + b, 0) / gaps.length;
      const variance = gaps.reduce((sum, g) => sum + Math.pow(g - avgGap, 2), 0) / gaps.length;

      // Only fix if variance is significant and avgGap is reasonable
      if (variance > 0.02 && avgGap > 0 && avgGap < 2.0) {
        // Calculate final position to ensure it stays on slide
        let totalHeight = groupElements.reduce((sum, el) => sum + el.h, 0);
        totalHeight += avgGap * (groupElements.length - 1);
        const finalBottom = groupElements[0].y + totalHeight;

        // Skip if would overflow slide
        if (finalBottom > SLIDE.HEIGHT - 0.4) {
          continue;
        }

        let currentY = groupElements[0].y;

        for (let i = 0; i < groupElements.length; i++) {
          const el = groupElements[i];
          result.set(el.id, { ...el, y: currentY });
          currentY += el.h + avgGap;
        }
      }
    }
  }

  // Preserve original order
  return elements.map(el => result.get(el.id)!);
}

/**
 * Check if all defects can be auto-fixed
 */
export function canAutoFix(defectTypes: string[]): boolean {
  const fixableTypes = ['overlap', 'overflow', 'low_contrast', 'margin_violation', 'uneven_spacing'];
  return defectTypes.every(t => fixableTypes.includes(t));
}

/**
 * Get fix description for a defect type
 */
export function getFixDescription(defectType: string): string {
  const descriptions: Record<string, string> = {
    overlap: 'Nudge elements apart to eliminate overlap',
    overflow: 'Reduce font size to fit container',
    low_contrast: 'Adjust text color for better contrast',
    margin_violation: 'Move element within safe margins',
    uneven_spacing: 'Equalize gaps between grouped elements',
    imbalance: 'Cannot auto-fix: review layout manually',
    empty_region: 'Cannot auto-fix: consider adding content',
  };

  return descriptions[defectType] || 'Unknown defect type';
}
