/**
 * Vertical Stack Algorithm
 *
 * Stacks items vertically with consistent gaps.
 * Supports both fixed heights and flexible distribution.
 */

export interface StackedItem {
  /** Y position of item */
  y: number;
  /** Height of item */
  h: number;
}

/**
 * Stack items vertically with specified heights.
 *
 * @param heights - Array of heights for each item
 * @param startY - Starting Y position
 * @param gap - Gap between items
 * @returns Array of { y, h } for each item
 *
 * @example
 * verticalStack([0.5, 1.0, 0.8], 1.5, 0.25)
 * // Returns items stacked with specified heights and gaps
 */
export function verticalStack(
  heights: number[],
  startY: number,
  gap: number
): StackedItem[] {
  if (heights.length === 0) return [];

  const items: StackedItem[] = [];
  let currentY = startY;

  for (const height of heights) {
    items.push({ y: currentY, h: height });
    currentY += height + gap;
  }

  return items;
}

/**
 * Stack items vertically, distributing available height evenly.
 *
 * @param count - Number of items
 * @param startY - Starting Y position
 * @param availableHeight - Total available height
 * @param gap - Gap between items
 * @returns Array of { y, h } for each item
 */
export function verticalStackEqual(
  count: number,
  startY: number,
  availableHeight: number,
  gap: number
): StackedItem[] {
  if (count <= 0) return [];
  if (count === 1) {
    return [{ y: startY, h: availableHeight }];
  }

  const totalGapHeight = (count - 1) * gap;
  const itemHeight = (availableHeight - totalGapHeight) / count;

  return Array.from({ length: count }, (_, i) => ({
    y: startY + i * (itemHeight + gap),
    h: itemHeight,
  }));
}

/**
 * Stack items with weighted heights.
 *
 * @param weights - Relative weights for each item (e.g., [1, 2, 1])
 * @param startY - Starting Y position
 * @param availableHeight - Total available height
 * @param gap - Gap between items
 * @returns Array of { y, h } for each item
 */
export function verticalStackWeighted(
  weights: number[],
  startY: number,
  availableHeight: number,
  gap: number
): StackedItem[] {
  if (weights.length === 0) return [];

  const totalWeight = weights.reduce((sum, w) => sum + w, 0);
  const totalGapHeight = (weights.length - 1) * gap;
  const distributableHeight = availableHeight - totalGapHeight;

  const items: StackedItem[] = [];
  let currentY = startY;

  for (const weight of weights) {
    const itemHeight = (weight / totalWeight) * distributableHeight;
    items.push({ y: currentY, h: itemHeight });
    currentY += itemHeight + gap;
  }

  return items;
}

/**
 * Calculate total height of a stack.
 */
export function stackTotalHeight(items: StackedItem[], gap: number): number {
  if (items.length === 0) return 0;
  const heightsSum = items.reduce((sum, item) => sum + item.h, 0);
  const gapsSum = (items.length - 1) * gap;
  return heightsSum + gapsSum;
}

/**
 * Fit a stack within available height by scaling.
 *
 * @param items - Stack items to fit
 * @param startY - Starting Y position
 * @param availableHeight - Maximum height available
 * @param gap - Gap between items
 * @returns Scaled stack items that fit within available height
 */
export function fitStack(
  items: StackedItem[],
  startY: number,
  availableHeight: number,
  gap: number
): StackedItem[] {
  if (items.length === 0) return [];

  const totalHeight = stackTotalHeight(items, gap);

  if (totalHeight <= availableHeight) {
    // Already fits, just reposition
    let currentY = startY;
    return items.map(item => {
      const positioned = { y: currentY, h: item.h };
      currentY += item.h + gap;
      return positioned;
    });
  }

  // Need to scale down
  const scale = availableHeight / totalHeight;
  const scaledGap = gap * scale;

  let currentY = startY;
  return items.map(item => {
    const scaledHeight = item.h * scale;
    const positioned = { y: currentY, h: scaledHeight };
    currentY += scaledHeight + scaledGap;
    return positioned;
  });
}
