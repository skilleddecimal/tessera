/**
 * Equal Distribution Algorithm
 *
 * Distributes N items evenly across available width or height.
 * Each item gets equal size with consistent gaps between them.
 */

export interface DistributedItem {
  /** X position (for horizontal) or Y position (for vertical) */
  position: number;
  /** Width (for horizontal) or height (for vertical) */
  size: number;
}

export interface HorizontalItem {
  x: number;
  w: number;
}

export interface VerticalItem {
  y: number;
  h: number;
}

/**
 * Distribute N items evenly across available width.
 *
 * @param count - Number of items to distribute
 * @param startX - Starting X position
 * @param availableWidth - Total available width
 * @param gap - Gap between items
 * @returns Array of { x, w } for each item
 *
 * @example
 * equalDistribute(3, 0.6, 8.8, 0.35)
 * // Returns items at x=[0.6, 3.37, 6.13], each w=2.7
 */
export function equalDistribute(
  count: number,
  startX: number,
  availableWidth: number,
  gap: number
): HorizontalItem[] {
  if (count <= 0) return [];
  if (count === 1) {
    return [{ x: startX, w: availableWidth }];
  }

  // Calculate item width: total width minus all gaps, divided by count
  const totalGapWidth = (count - 1) * gap;
  const itemWidth = (availableWidth - totalGapWidth) / count;

  return Array.from({ length: count }, (_, i) => ({
    x: startX + i * (itemWidth + gap),
    w: itemWidth,
  }));
}

/**
 * Distribute N items evenly across available height (vertical distribution).
 *
 * @param count - Number of items to distribute
 * @param startY - Starting Y position
 * @param availableHeight - Total available height
 * @param gap - Gap between items
 * @returns Array of { y, h } for each item
 */
export function equalDistributeVertical(
  count: number,
  startY: number,
  availableHeight: number,
  gap: number
): VerticalItem[] {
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
 * Distribute items with fixed size, centering them in available space.
 *
 * @param count - Number of items
 * @param itemSize - Fixed size of each item
 * @param startPos - Starting position
 * @param availableSpace - Total available space
 * @param gap - Gap between items
 * @returns Array of positions for each item
 */
export function equalDistributeCentered(
  count: number,
  itemSize: number,
  startPos: number,
  availableSpace: number,
  gap: number
): number[] {
  if (count <= 0) return [];

  const totalItemsWidth = count * itemSize + (count - 1) * gap;
  const offset = (availableSpace - totalItemsWidth) / 2;
  const adjustedStart = startPos + offset;

  return Array.from({ length: count }, (_, i) =>
    adjustedStart + i * (itemSize + gap)
  );
}
