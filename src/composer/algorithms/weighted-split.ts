/**
 * Weighted Split Algorithm
 *
 * Divides available space into two zones with a specified weight ratio.
 * Common use: 60/40 splits for content with supporting visual.
 */

export interface SplitZone {
  x: number;
  w: number;
}

export interface HorizontalSplit {
  left: SplitZone;
  right: SplitZone;
}

export interface VerticalSplit {
  top: { y: number; h: number };
  bottom: { y: number; h: number };
}

/**
 * Split available width into two zones horizontally.
 *
 * @param ratio - Ratio for left zone (0-1), right gets remainder
 * @param startX - Starting X position
 * @param availableWidth - Total available width
 * @param gap - Gap between zones
 * @returns Object with left and right zones
 *
 * @example
 * weightedSplit(0.6, 0.6, 8.8, 0.4)
 * // Returns left={x:0.6, w:5.04}, right={x:6.04, w:3.36}
 */
export function weightedSplit(
  ratio: number,
  startX: number,
  availableWidth: number,
  gap: number
): HorizontalSplit {
  // Clamp ratio between 0.1 and 0.9
  const clampedRatio = Math.max(0.1, Math.min(0.9, ratio));

  // Calculate usable width after gap
  const usableWidth = availableWidth - gap;

  // Calculate zone widths
  const leftWidth = usableWidth * clampedRatio;
  const rightWidth = usableWidth * (1 - clampedRatio);

  return {
    left: {
      x: startX,
      w: leftWidth,
    },
    right: {
      x: startX + leftWidth + gap,
      w: rightWidth,
    },
  };
}

/**
 * Split available height into two zones vertically.
 *
 * @param ratio - Ratio for top zone (0-1), bottom gets remainder
 * @param startY - Starting Y position
 * @param availableHeight - Total available height
 * @param gap - Gap between zones
 * @returns Object with top and bottom zones
 */
export function weightedSplitVertical(
  ratio: number,
  startY: number,
  availableHeight: number,
  gap: number
): VerticalSplit {
  const clampedRatio = Math.max(0.1, Math.min(0.9, ratio));
  const usableHeight = availableHeight - gap;

  const topHeight = usableHeight * clampedRatio;
  const bottomHeight = usableHeight * (1 - clampedRatio);

  return {
    top: {
      y: startY,
      h: topHeight,
    },
    bottom: {
      y: startY + topHeight + gap,
      h: bottomHeight,
    },
  };
}

/**
 * Create a three-way split (e.g., for process flows with header and footer).
 *
 * @param topRatio - Ratio for top zone
 * @param bottomRatio - Ratio for bottom zone
 * @param startY - Starting Y position
 * @param availableHeight - Total available height
 * @param gap - Gap between zones
 * @returns Object with top, middle, and bottom zones
 */
export function threeWaySplit(
  topRatio: number,
  bottomRatio: number,
  startY: number,
  availableHeight: number,
  gap: number
): { top: { y: number; h: number }; middle: { y: number; h: number }; bottom: { y: number; h: number } } {
  const usableHeight = availableHeight - 2 * gap;
  const middleRatio = 1 - topRatio - bottomRatio;

  const topHeight = usableHeight * topRatio;
  const middleHeight = usableHeight * middleRatio;
  const bottomHeight = usableHeight * bottomRatio;

  return {
    top: {
      y: startY,
      h: topHeight,
    },
    middle: {
      y: startY + topHeight + gap,
      h: middleHeight,
    },
    bottom: {
      y: startY + topHeight + gap + middleHeight + gap,
      h: bottomHeight,
    },
  };
}

/**
 * Common split ratios as named constants.
 */
export const SPLIT_RATIOS = {
  /** Equal 50/50 split */
  EQUAL: 0.5,
  /** Golden ratio (~61.8%) */
  GOLDEN: 0.618,
  /** 60/40 split (common for content + visual) */
  CONTENT_HEAVY: 0.6,
  /** 55/45 split (slight content emphasis) */
  SLIGHT_LEFT: 0.55,
  /** 40/60 split (visual heavy) */
  VISUAL_HEAVY: 0.4,
  /** 70/30 split (strong content focus) */
  STRONG_LEFT: 0.7,
  /** 30/70 split (strong visual focus) */
  STRONG_RIGHT: 0.3,
} as const;
