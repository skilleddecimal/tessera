/**
 * Overlap Detection for Quality Scoring
 *
 * Detects overlapping elements on slides which is a critical defect.
 */

import type { SlideElement } from '../types/index.js';

export interface OverlapDefect {
  type: 'overlap';
  severity: 'critical';
  elementA: string;
  elementB: string;
  overlapArea: number;
  message: string;
}

/**
 * Check if two bounding boxes overlap
 */
export function boundingBoxOverlap(
  a: SlideElement,
  b: SlideElement
): boolean {
  return !(
    a.x + a.w <= b.x ||
    b.x + b.w <= a.x ||
    a.y + a.h <= b.y ||
    b.y + b.h <= a.y
  );
}

/**
 * Calculate the area of overlap between two elements
 */
export function calculateOverlapArea(
  a: SlideElement,
  b: SlideElement
): number {
  const xOverlap = Math.max(
    0,
    Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  );
  const yOverlap = Math.max(
    0,
    Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  );

  return xOverlap * yOverlap;
}

/**
 * Check if element A is fully contained within element B (for detection)
 */
function isFullyContained(inner: SlideElement, outer: SlideElement): boolean {
  return (
    inner.x >= outer.x &&
    inner.y >= outer.y &&
    inner.x + inner.w <= outer.x + outer.w &&
    inner.y + inner.h <= outer.y + outer.h
  );
}

/**
 * Detect all overlapping element pairs
 * Skips intentional containment relationships (text/icons inside shapes/cards)
 */
export function detectOverlaps(elements: SlideElement[]): OverlapDefect[] {
  const defects: OverlapDefect[] = [];

  for (let i = 0; i < elements.length; i++) {
    for (let j = i + 1; j < elements.length; j++) {
      const a = elements[i];
      const b = elements[j];

      // Skip decorative elements and background shapes
      if (a.semantic?.role === 'decorative' || b.semantic?.role === 'decorative') continue;
      if (a.semantic?.role === 'background_shape' || b.semantic?.role === 'background_shape') continue;

      // Skip if one is a container of the other (parent-child relationship)
      if (a.hierarchy?.parent_element === b.id || b.hierarchy?.parent_element === a.id) continue;

      // Skip elements in the same semantic group (they're designed together)
      if (a.semantic?.group_id && a.semantic?.group_id === b.semantic?.group_id) continue;

      // Skip edge elements (they naturally overlap with nodes)
      if (a.type === 'edge' || b.type === 'edge') continue;

      // Skip containment relationships (e.g., text/icons inside shapes/cards)
      if (isFullyContained(a, b) || isFullyContained(b, a)) continue;

      // Skip if one is a container type and the other is content
      const aIsContainer = a.type === 'shape' || a.type === 'node';
      const bIsContainer = b.type === 'shape' || b.type === 'node';
      const aIsContent = a.type === 'text' || a.type === 'icon' || a.type === 'icon_circle';
      const bIsContent = b.type === 'text' || b.type === 'icon' || b.type === 'icon_circle';
      if ((aIsContainer && bIsContent) || (bIsContainer && aIsContent)) continue;

      if (boundingBoxOverlap(a, b)) {
        const overlapArea = calculateOverlapArea(a, b);

        // Only report if overlap is significant (> 0.05 square inches)
        if (overlapArea > 0.05) {
          defects.push({
            type: 'overlap',
            severity: 'critical',
            elementA: a.id,
            elementB: b.id,
            overlapArea,
            message: `Elements ${a.id} and ${b.id} overlap by ${overlapArea.toFixed(3)} sq.in`,
          });
        }
      }
    }
  }

  return defects;
}

/**
 * Check if element A is fully contained within element B
 */
function isContainedWithin(inner: SlideElement, outer: SlideElement): boolean {
  return (
    inner.x >= outer.x &&
    inner.y >= outer.y &&
    inner.x + inner.w <= outer.x + outer.w &&
    inner.y + inner.h <= outer.y + outer.h
  );
}

/**
 * Fix overlaps by nudging elements apart
 * Only fixes TRUE overlaps, not intentional containment relationships
 */
export function fixOverlaps(elements: SlideElement[]): SlideElement[] {
  // Minimum margin from slide edges
  const SLIDE_WIDTH = 10.0;
  const SLIDE_HEIGHT = 5.625;
  const MIN_MARGIN = 0.4;

  const result = [...elements];
  let hasChanges = true;
  let iterations = 0;
  const maxIterations = 5; // Reduced iterations to prevent runaway shifts

  while (hasChanges && iterations < maxIterations) {
    hasChanges = false;
    iterations++;

    for (let i = 0; i < result.length; i++) {
      for (let j = i + 1; j < result.length; j++) {
        const a = result[i];
        const b = result[j];

        // Skip non-overlapping or exempt pairs
        if (a.semantic?.role === 'decorative' || b.semantic?.role === 'decorative') continue;
        if (a.semantic?.role === 'background_shape' || b.semantic?.role === 'background_shape') continue;
        if (a.type === 'edge' || b.type === 'edge') continue;

        // Skip explicit parent-child relationships
        if (a.hierarchy?.parent_element === b.id || b.hierarchy?.parent_element === a.id) continue;

        // Skip elements in the same semantic group (they're designed together)
        if (a.semantic?.group_id && a.semantic?.group_id === b.semantic?.group_id) continue;

        // Skip containment relationships (e.g., text inside shapes/cards)
        // If one element fully contains another, that's intentional design
        if (isContainedWithin(a, b) || isContainedWithin(b, a)) continue;

        // Skip if one is a container type (shape/node) and the other is content (text/icon)
        const aIsContainer = a.type === 'shape' || a.type === 'node';
        const bIsContainer = b.type === 'shape' || b.type === 'node';
        const aIsContent = a.type === 'text' || a.type === 'icon' || a.type === 'icon_circle';
        const bIsContent = b.type === 'text' || b.type === 'icon' || b.type === 'icon_circle';
        if ((aIsContainer && bIsContent) || (bIsContainer && aIsContent)) continue;

        if (boundingBoxOverlap(a, b)) {
          // Calculate minimum separation needed
          const xOverlap = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
          const yOverlap = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);

          // Only fix significant overlaps (> 0.1 inch)
          if (xOverlap < 0.1 && yOverlap < 0.1) continue;

          // Move in the direction of minimum overlap
          if (xOverlap < yOverlap) {
            // Horizontal separation
            const shift = (xOverlap + 0.05) / 2;
            let newAx = a.x < b.x ? a.x - shift : a.x + shift;
            let newBx = a.x < b.x ? b.x + shift : b.x - shift;

            // Bounds check - only apply if both stay on slide
            if (newAx >= MIN_MARGIN && newAx + a.w <= SLIDE_WIDTH - MIN_MARGIN &&
                newBx >= MIN_MARGIN && newBx + b.w <= SLIDE_WIDTH - MIN_MARGIN) {
              result[i] = { ...a, x: newAx };
              result[j] = { ...b, x: newBx };
              hasChanges = true;
            }
          } else {
            // Vertical separation
            const shift = (yOverlap + 0.05) / 2;
            let newAy = a.y < b.y ? a.y - shift : a.y + shift;
            let newBy = a.y < b.y ? b.y + shift : b.y - shift;

            // Bounds check - only apply if both stay on slide
            if (newAy >= MIN_MARGIN && newAy + a.h <= SLIDE_HEIGHT - MIN_MARGIN &&
                newBy >= MIN_MARGIN && newBy + b.h <= SLIDE_HEIGHT - MIN_MARGIN) {
              result[i] = { ...a, y: newAy };
              result[j] = { ...b, y: newBy };
              hasChanges = true;
            }
          }
        }
      }
    }
  }

  return result;
}
