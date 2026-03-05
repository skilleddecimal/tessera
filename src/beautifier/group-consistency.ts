/**
 * Group Consistency Rules
 *
 * Ensures elements sharing the same group_id have consistent styling:
 * border radius, shadows, padding, accent colors, and border ws.
 */

import type { SlideElement } from '../types/index.js';

interface GroupStyle {
  cornerRadius?: number;
  strokeWidth?: number;
  stroke?: string;
  fill?: string;
  opacity?: number;
  fontSize?: number;
  fontWeight?: 'normal' | 'bold';
}

/**
 * Extract the canonical style from a group of elements
 * Uses the mode (most common value) or first element as canonical
 */
function extractCanonicalStyle(elements: SlideElement[]): GroupStyle {
  const style: GroupStyle = {};

  // Collect all values for each property
  const cornerRadii: number[] = [];
  const strokeWidths: number[] = [];
  const strokes: string[] = [];
  const fills: string[] = [];
  const opacities: number[] = [];
  const fontSizes: number[] = [];
  const fontWeights: string[] = [];

  for (const el of elements) {
    if (el.cornerRadius !== undefined) cornerRadii.push(el.cornerRadius);
    if (el.strokeWidth !== undefined) strokeWidths.push(el.strokeWidth);
    if (el.stroke !== undefined) strokes.push(el.stroke);
    if (el.fill !== undefined) fills.push(el.fill);
    if (el.opacity !== undefined) opacities.push(el.opacity);
    if (el.fontSize !== undefined) fontSizes.push(el.fontSize);
    if (el.fontWeight !== undefined) fontWeights.push(el.fontWeight);
  }

  // Get mode (most common) or first value
  if (cornerRadii.length > 0) style.cornerRadius = getMode(cornerRadii);
  if (strokeWidths.length > 0) style.strokeWidth = getMode(strokeWidths);
  if (strokes.length > 0) style.stroke = getModeString(strokes);
  if (fills.length > 0) style.fill = getModeString(fills);
  if (opacities.length > 0) style.opacity = getMode(opacities);
  if (fontSizes.length > 0) style.fontSize = getMode(fontSizes);
  if (fontWeights.length > 0) style.fontWeight = getModeString(fontWeights) as 'normal' | 'bold';

  return style;
}

/**
 * Get the mode (most common value) from a numeric array
 */
function getMode(values: number[]): number {
  const counts = new Map<number, number>();

  for (const v of values) {
    counts.set(v, (counts.get(v) || 0) + 1);
  }

  let maxCount = 0;
  let mode = values[0];

  for (const [value, count] of counts) {
    if (count > maxCount) {
      maxCount = count;
      mode = value;
    }
  }

  return mode;
}

/**
 * Get the mode (most common value) from a string array
 */
function getModeString(values: string[]): string {
  const counts = new Map<string, number>();

  for (const v of values) {
    counts.set(v, (counts.get(v) || 0) + 1);
  }

  let maxCount = 0;
  let mode = values[0];

  for (const [value, count] of counts) {
    if (count > maxCount) {
      maxCount = count;
      mode = value;
    }
  }

  return mode;
}

/**
 * Apply canonical style to an element
 */
function applyCanonicalStyle(element: SlideElement, style: GroupStyle): SlideElement {
  const result = { ...element };

  // Only apply properties that are relevant to this element type
  const hasShape = ['shape', 'node', 'card'].includes(element.type);
  const hasText = element.type === 'text';

  if (hasShape) {
    if (style.cornerRadius !== undefined) result.cornerRadius = style.cornerRadius;
    if (style.strokeWidth !== undefined) result.strokeWidth = style.strokeWidth;
    if (style.stroke !== undefined) result.stroke = style.stroke;
    if (style.opacity !== undefined) result.opacity = style.opacity;
  }

  if (hasText) {
    if (style.fontSize !== undefined) result.fontSize = style.fontSize;
    if (style.fontWeight !== undefined) result.fontWeight = style.fontWeight;
  }

  return result;
}

/**
 * Enforce consistent styling across elements in the same group
 */
export function enforceGroupConsistency(elements: SlideElement[]): SlideElement[] {
  // First pass: collect elements by group_id to compute canonical styles
  const groups = new Map<string, SlideElement[]>();

  for (const el of elements) {
    const groupId = el.semantic?.group_id;
    if (groupId) {
      if (!groups.has(groupId)) {
        groups.set(groupId, []);
      }
      groups.get(groupId)!.push(el);
    }
  }

  // Compute canonical styles for each group
  const canonicalStyles = new Map<string, GroupStyle>();
  for (const [groupId, groupElements] of groups) {
    if (groupElements.length >= 2) {
      canonicalStyles.set(groupId, extractCanonicalStyle(groupElements));
    }
  }

  // Second pass: apply styles while preserving original element order
  return elements.map(el => {
    const groupId = el.semantic?.group_id;
    if (groupId && canonicalStyles.has(groupId)) {
      return applyCanonicalStyle(el, canonicalStyles.get(groupId)!);
    }
    return el;
  });
}

/**
 * Ensure elements in the same row have consistent hs
 * Only applies to text elements with the same semantic group
 */
export function enforceRowConsistency(elements: SlideElement[]): SlideElement[] {
  // Only process text elements that share a semantic group
  const textElementsByGroup = new Map<string, SlideElement[]>();

  for (const el of elements) {
    // Only apply to text elements with a semantic group
    if (el.type !== 'text') continue;
    const groupId = el.semantic?.group_id;
    if (!groupId) continue;

    if (!textElementsByGroup.has(groupId)) {
      textElementsByGroup.set(groupId, []);
    }
    textElementsByGroup.get(groupId)!.push(el);
  }

  // Create result with all non-text elements unchanged
  const result: SlideElement[] = elements.filter(el => el.type !== 'text' || !el.semantic?.group_id);

  // Process text elements by group
  for (const [_groupId, groupElements] of textElementsByGroup) {
    if (groupElements.length < 2) {
      result.push(...groupElements);
      continue;
    }

    // Group by approximate y position within the semantic group
    const rows = new Map<number, SlideElement[]>();
    for (const el of groupElements) {
      let foundRow = false;
      for (const [rowY, rowElements] of rows) {
        if (Math.abs(el.y - rowY) < 0.3) {
          rowElements.push(el);
          foundRow = true;
          break;
        }
      }
      if (!foundRow) {
        rows.set(el.y, [el]);
      }
    }

    // Apply consistent height within each row
    for (const [_rowY, rowElements] of rows) {
      if (rowElements.length < 2) {
        result.push(...rowElements);
        continue;
      }

      // Find the maximum height in the row
      const maxHeight = Math.max(...rowElements.map(el => el.h));

      // Apply consistent height to all elements in the row
      for (const el of rowElements) {
        result.push({ ...el, h: maxHeight });
      }
    }
  }

  return result;
}

/**
 * Ensure elements in the same column have consistent ws
 * Only applies to text elements with the same semantic group
 */
export function enforceColumnConsistency(elements: SlideElement[]): SlideElement[] {
  // Only process text elements that share a semantic group
  // Skip: icons, shapes, cards, and elements without groups
  const textElementsByGroup = new Map<string, SlideElement[]>();

  for (const el of elements) {
    // Only apply to text elements with a semantic group
    if (el.type !== 'text') continue;
    const groupId = el.semantic?.group_id;
    if (!groupId) continue;

    if (!textElementsByGroup.has(groupId)) {
      textElementsByGroup.set(groupId, []);
    }
    textElementsByGroup.get(groupId)!.push(el);
  }

  // Create result with all non-text elements unchanged
  const result: SlideElement[] = elements.filter(el => el.type !== 'text' || !el.semantic?.group_id);

  // Process text elements by group
  for (const [_groupId, groupElements] of textElementsByGroup) {
    if (groupElements.length < 2) {
      result.push(...groupElements);
      continue;
    }

    // Group by approximate x position within the semantic group
    const columns = new Map<number, SlideElement[]>();
    for (const el of groupElements) {
      let foundColumn = false;
      for (const [colX, colElements] of columns) {
        if (Math.abs(el.x - colX) < 0.3) {
          colElements.push(el);
          foundColumn = true;
          break;
        }
      }
      if (!foundColumn) {
        columns.set(el.x, [el]);
      }
    }

    // Apply consistent width within each column
    for (const [_colX, colElements] of columns) {
      if (colElements.length < 2) {
        result.push(...colElements);
        continue;
      }

      // Find the maximum width in the column
      const maxWidth = Math.max(...colElements.map(el => el.w));

      // Apply consistent width to all elements in the column
      for (const el of colElements) {
        result.push({ ...el, w: maxWidth });
      }
    }
  }

  return result;
}

/**
 * Ensure visual balance across the slide
 */
export function enforceVisualBalance(elements: SlideElement[]): SlideElement[] {
  // Calculate center of mass for each half
  const leftElements = elements.filter(el => el.x + el.w / 2 < 5.0);
  const rightElements = elements.filter(el => el.x + el.w / 2 >= 5.0);

  const leftMass = leftElements.reduce((sum, el) => sum + el.w * el.h, 0);
  const rightMass = rightElements.reduce((sum, el) => sum + el.w * el.h, 0);

  // If significantly imbalanced (ratio > 2:1), flag for review
  // We don't auto-fix this as it may be intentional
  const ratio = Math.max(leftMass, rightMass) / Math.max(0.01, Math.min(leftMass, rightMass));

  if (ratio > 2.0) {
    // Could add a warning flag here, but for now just return unchanged
    // In a real implementation, this would be logged or flagged
  }

  return elements;
}
