/**
 * Visual Balance Scoring
 *
 * Evaluates the visual weight distribution across the slide.
 */

import type { SlideElement } from '../types/index.js';
import { SLIDE } from '../design-system/spacing.js';

export interface BalanceDefect {
  type: 'imbalance' | 'empty_region';
  severity: 'low' | 'medium';
  ratio?: number;
  emptyPercent?: number;
  message: string;
}

/**
 * Calculate the visual weight of an element
 * Based on area, type, and visual priority
 */
function calculateVisualWeight(element: SlideElement): number {
  const area = element.w * element.h;

  // Weight multipliers by type
  const typeWeights: Record<string, number> = {
    text: 1.0,
    shape: 0.8,
    image: 1.2,
    icon: 1.0,
    node: 1.1,
    edge: 0.3,
    card: 1.0,
  };

  const typeWeight = typeWeights[element.type] || 1.0;

  // Visual priority multiplier
  const priorityWeight = element.hierarchy?.visual_priority || 0.5;

  // Color intensity (darker/more saturated = heavier)
  let colorWeight = 1.0;
  if (element.fill) {
    colorWeight = getColorIntensity(element.fill);
  }

  return area * typeWeight * (0.5 + priorityWeight) * colorWeight;
}

/**
 * Get color intensity (0-1) based on saturation and value
 */
function getColorIntensity(hex: string): number {
  // Remove # if present
  hex = hex.replace(/^#/, '');

  if (hex.length === 3) {
    hex = hex.split('').map(c => c + c).join('');
  }

  const r = parseInt(hex.slice(0, 2), 16) / 255;
  const g = parseInt(hex.slice(2, 4), 16) / 255;
  const b = parseInt(hex.slice(4, 6), 16) / 255;

  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);

  // Lightness
  const l = (max + min) / 2;

  // Saturation
  let s = 0;
  if (max !== min) {
    s = l > 0.5 ? (max - min) / (2 - max - min) : (max - min) / (max + min);
  }

  // Combine saturation and inverse lightness for "visual weight"
  return 0.5 + (s * 0.3) + ((1 - l) * 0.2);
}

/**
 * Calculate visual balance score
 * Returns defects found
 */
export function scoreBalance(elements: SlideElement[]): BalanceDefect[] {
  const defects: BalanceDefect[] = [];

  // Filter out decorative elements
  const contentElements = elements.filter(
    el => el.semantic?.role !== 'decorative' && el.semantic?.role !== 'background_shape'
  );

  if (contentElements.length === 0) {
    return defects;
  }

  // Calculate weight distribution (left vs right)
  const midX = SLIDE.WIDTH / 2;

  let leftWeight = 0;
  let rightWeight = 0;

  for (const el of contentElements) {
    const centerX = el.x + el.w / 2;
    const weight = calculateVisualWeight(el);

    if (centerX < midX) {
      leftWeight += weight;
    } else {
      rightWeight += weight;
    }
  }

  // Check horizontal balance
  const totalWeight = leftWeight + rightWeight;
  if (totalWeight > 0) {
    const ratio = Math.max(leftWeight, rightWeight) / Math.max(0.01, Math.min(leftWeight, rightWeight));

    if (ratio > 2.0) {
      defects.push({
        type: 'imbalance',
        severity: 'low',
        ratio,
        message: `Visual imbalance: ${leftWeight > rightWeight ? 'left' : 'right'} heavy (ratio ${ratio.toFixed(2)}:1)`,
      });
    }
  }

  // Check top vs bottom balance
  const midY = SLIDE.HEIGHT / 2;
  let topWeight = 0;
  let bottomWeight = 0;

  for (const el of contentElements) {
    const centerY = el.y + el.h / 2;
    const weight = calculateVisualWeight(el);

    if (centerY < midY) {
      topWeight += weight;
    } else {
      bottomWeight += weight;
    }
  }

  if (totalWeight > 0) {
    const verticalRatio = Math.max(topWeight, bottomWeight) / Math.max(0.01, Math.min(topWeight, bottomWeight));

    if (verticalRatio > 3.0) {
      defects.push({
        type: 'imbalance',
        severity: 'low',
        ratio: verticalRatio,
        message: `Vertical imbalance: ${topWeight > bottomWeight ? 'top' : 'bottom'} heavy (ratio ${verticalRatio.toFixed(2)}:1)`,
      });
    }
  }

  // Check for empty regions (> 30% of slide)
  const emptyPercent = calculateEmptySpace(contentElements);
  if (emptyPercent > 0.3) {
    defects.push({
      type: 'empty_region',
      severity: 'low',
      emptyPercent,
      message: `Large empty region: ${(emptyPercent * 100).toFixed(0)}% of slide is empty`,
    });
  }

  return defects;
}

/**
 * Calculate the percentage of empty space on the slide
 */
function calculateEmptySpace(elements: SlideElement[]): number {
  const slideArea = SLIDE.WIDTH * SLIDE.HEIGHT;

  // Calculate total element area (with overlap handling)
  // Simple approximation: sum of areas minus estimated overlaps
  let totalElementArea = 0;

  for (const el of elements) {
    totalElementArea += el.w * el.h;
  }

  // Account for typical overlap (rough estimate)
  const estimatedCoverage = Math.min(totalElementArea * 0.9, slideArea);

  return 1 - (estimatedCoverage / slideArea);
}

/**
 * Calculate reading order score
 * Higher is better (more logical reading order)
 */
export function scoreReadingOrder(elements: SlideElement[]): number {
  // Elements should follow a logical reading order
  // Top-to-bottom, left-to-right for Western languages

  const sortedByPosition = [...elements]
    .filter(el => el.hierarchy?.reading_order !== undefined)
    .sort((a, b) => {
      const yDiff = a.y - b.y;
      if (Math.abs(yDiff) > 0.5) return yDiff;
      return a.x - b.x;
    });

  if (sortedByPosition.length < 2) {
    return 100;
  }

  // Check if reading order matches position order
  let correctOrder = 0;
  for (let i = 1; i < sortedByPosition.length; i++) {
    const prev = sortedByPosition[i - 1].hierarchy!.reading_order;
    const curr = sortedByPosition[i].hierarchy!.reading_order;
    if (curr > prev) {
      correctOrder++;
    }
  }

  return (correctOrder / (sortedByPosition.length - 1)) * 100;
}

/**
 * Calculate symmetry score
 * Higher is better (more symmetric layout)
 */
export function scoreSymmetry(elements: SlideElement[]): number {
  const midX = SLIDE.WIDTH / 2;

  let symmetryScore = 0;
  let comparisons = 0;

  for (const el of elements) {
    // Skip decorative and full-width elements
    if (el.semantic?.role === 'decorative') continue;
    if (el.w > SLIDE.WIDTH * 0.8) continue;

    const centerX = el.x + el.w / 2;
    const distanceFromCenter = Math.abs(centerX - midX);

    // Look for a mirror element
    const mirrorX = midX + (midX - centerX);

    for (const other of elements) {
      if (other.id === el.id) continue;

      const otherCenterX = other.x + other.w / 2;
      const distanceFromMirror = Math.abs(otherCenterX - mirrorX);

      // If there's an element near the mirror position with similar size
      if (distanceFromMirror < 0.5 && Math.abs(other.w - el.w) < 0.3) {
        symmetryScore++;
        break;
      }
    }

    comparisons++;
  }

  if (comparisons === 0) return 100;
  return (symmetryScore / comparisons) * 100;
}
