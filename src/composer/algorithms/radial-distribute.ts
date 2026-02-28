/**
 * Radial Distribution Algorithm
 *
 * Distributes items around a center point at equal angular intervals.
 * Used for hub-and-spoke layouts, circular arrangements, and radial menus.
 */

export interface RadialPosition {
  /** X position */
  x: number;
  /** Y position */
  y: number;
  /** Angle in radians */
  angle: number;
}

/**
 * Distribute items around a center point at equal angles.
 *
 * @param count - Number of items to distribute
 * @param centerX - X coordinate of center
 * @param centerY - Y coordinate of center
 * @param radius - Distance from center to items
 * @param startAngle - Starting angle in radians (default: -π/2, top)
 * @returns Array of { x, y, angle } for each item
 *
 * @example
 * radialDistribute(6, 5.0, 2.8, 2.0)
 * // Returns 6 points on circle, first at top (5.0, 0.8)
 */
export function radialDistribute(
  count: number,
  centerX: number,
  centerY: number,
  radius: number,
  startAngle: number = -Math.PI / 2
): RadialPosition[] {
  if (count <= 0) return [];

  const angleStep = (2 * Math.PI) / count;

  return Array.from({ length: count }, (_, i) => {
    const angle = startAngle + i * angleStep;
    return {
      x: centerX + radius * Math.cos(angle),
      y: centerY + radius * Math.sin(angle),
      angle,
    };
  });
}

/**
 * Distribute items in a semicircle (180 degrees).
 *
 * @param count - Number of items
 * @param centerX - X coordinate of center
 * @param centerY - Y coordinate of center
 * @param radius - Distance from center
 * @param startAngle - Starting angle (default: -π, left side)
 * @returns Array of { x, y, angle } for each item
 */
export function semicircleDistribute(
  count: number,
  centerX: number,
  centerY: number,
  radius: number,
  startAngle: number = -Math.PI
): RadialPosition[] {
  if (count <= 0) return [];
  if (count === 1) {
    const angle = startAngle + Math.PI / 2;
    return [{
      x: centerX + radius * Math.cos(angle),
      y: centerY + radius * Math.sin(angle),
      angle,
    }];
  }

  const angleStep = Math.PI / (count - 1);

  return Array.from({ length: count }, (_, i) => {
    const angle = startAngle + i * angleStep;
    return {
      x: centerX + radius * Math.cos(angle),
      y: centerY + radius * Math.sin(angle),
      angle,
    };
  });
}

/**
 * Distribute items in an arc of specified angle.
 *
 * @param count - Number of items
 * @param centerX - X coordinate of center
 * @param centerY - Y coordinate of center
 * @param radius - Distance from center
 * @param startAngle - Starting angle in radians
 * @param arcAngle - Total arc angle in radians
 * @returns Array of { x, y, angle } for each item
 */
export function arcDistribute(
  count: number,
  centerX: number,
  centerY: number,
  radius: number,
  startAngle: number,
  arcAngle: number
): RadialPosition[] {
  if (count <= 0) return [];
  if (count === 1) {
    const angle = startAngle + arcAngle / 2;
    return [{
      x: centerX + radius * Math.cos(angle),
      y: centerY + radius * Math.sin(angle),
      angle,
    }];
  }

  const angleStep = arcAngle / (count - 1);

  return Array.from({ length: count }, (_, i) => {
    const angle = startAngle + i * angleStep;
    return {
      x: centerX + radius * Math.cos(angle),
      y: centerY + radius * Math.sin(angle),
      angle,
    };
  });
}

/**
 * Distribute items in concentric rings.
 *
 * @param itemsPerRing - Array of item counts per ring (inner to outer)
 * @param centerX - X coordinate of center
 * @param centerY - Y coordinate of center
 * @param innerRadius - Radius of innermost ring
 * @param ringGap - Gap between rings
 * @returns Array of arrays, one per ring
 */
export function concentricDistribute(
  itemsPerRing: number[],
  centerX: number,
  centerY: number,
  innerRadius: number,
  ringGap: number
): RadialPosition[][] {
  return itemsPerRing.map((count, ringIndex) => {
    const radius = innerRadius + ringIndex * ringGap;
    // Offset alternate rings for visual balance
    const offset = ringIndex % 2 === 1 ? Math.PI / count : 0;
    return radialDistribute(count, centerX, centerY, radius, -Math.PI / 2 + offset);
  });
}

/**
 * Calculate optimal radius for items to fit without overlap.
 *
 * @param count - Number of items
 * @param itemSize - Size (diameter) of each item
 * @param minGap - Minimum gap between items
 * @returns Recommended radius
 */
export function calculateOptimalRadius(
  count: number,
  itemSize: number,
  minGap: number = 0
): number {
  if (count <= 1) return 0;

  // Arc length between adjacent items should be at least itemSize + gap
  const minArcLength = itemSize + minGap;
  // Circumference = 2πr, arc length = circumference / count
  // minArcLength = 2πr / count
  // r = (count * minArcLength) / (2π)
  return (count * minArcLength) / (2 * Math.PI);
}

/**
 * Convert angle from radians to degrees.
 */
export function toDegrees(radians: number): number {
  return radians * (180 / Math.PI);
}

/**
 * Convert angle from degrees to radians.
 */
export function toRadians(degrees: number): number {
  return degrees * (Math.PI / 180);
}

/**
 * Calculate the angle between two points.
 */
export function angleBetween(
  x1: number,
  y1: number,
  x2: number,
  y2: number
): number {
  return Math.atan2(y2 - y1, x2 - x1);
}

/**
 * Calculate the distance between two points.
 */
export function distanceBetween(
  x1: number,
  y1: number,
  x2: number,
  y2: number
): number {
  return Math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2);
}
