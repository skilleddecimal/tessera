/**
 * Proportional Sizing Algorithm
 *
 * Size elements proportionally based on their data values.
 * Used for visualizations where size represents magnitude.
 */

/**
 * Calculate proportional sizes based on values.
 *
 * @param values - Array of data values
 * @param minSize - Minimum size for smallest value
 * @param maxSize - Maximum size for largest value
 * @returns Array of sizes proportional to values
 *
 * @example
 * proportionalSize([10, 50, 30], 0.5, 1.5)
 * // Returns sizes scaled between 0.5 and 1.5
 */
export function proportionalSize(
  values: number[],
  minSize: number,
  maxSize: number
): number[] {
  if (values.length === 0) return [];

  const min = Math.min(...values);
  const max = Math.max(...values);

  // If all values are the same, return middle size
  if (max === min) {
    const midSize = (minSize + maxSize) / 2;
    return values.map(() => midSize);
  }

  const sizeRange = maxSize - minSize;

  return values.map(value => {
    const normalized = (value - min) / (max - min);
    return minSize + normalized * sizeRange;
  });
}

/**
 * Calculate proportional sizes with logarithmic scaling.
 * Better for values with large ranges.
 *
 * @param values - Array of data values
 * @param minSize - Minimum size
 * @param maxSize - Maximum size
 * @returns Array of logarithmically scaled sizes
 */
export function proportionalSizeLog(
  values: number[],
  minSize: number,
  maxSize: number
): number[] {
  if (values.length === 0) return [];

  // Shift values to ensure all are positive for log
  const minVal = Math.min(...values);
  const shift = minVal <= 0 ? Math.abs(minVal) + 1 : 0;
  const shiftedValues = values.map(v => v + shift);

  const logValues = shiftedValues.map(v => Math.log(v));
  return proportionalSize(logValues, minSize, maxSize);
}

/**
 * Calculate proportional sizes with square root scaling.
 * Good for area-based sizing (circles, squares).
 *
 * @param values - Array of data values
 * @param minSize - Minimum size
 * @param maxSize - Maximum size
 * @returns Array of sqrt-scaled sizes
 */
export function proportionalSizeSqrt(
  values: number[],
  minSize: number,
  maxSize: number
): number[] {
  if (values.length === 0) return [];

  // Ensure non-negative values for sqrt
  const minVal = Math.min(...values);
  const shift = minVal < 0 ? Math.abs(minVal) : 0;
  const shiftedValues = values.map(v => v + shift);

  const sqrtValues = shiftedValues.map(v => Math.sqrt(v));
  return proportionalSize(sqrtValues, minSize, maxSize);
}

/**
 * Normalize values to sum to a target total.
 *
 * @param values - Array of values
 * @param targetTotal - Desired sum of output values
 * @returns Array of values summing to targetTotal
 */
export function normalizeToTotal(
  values: number[],
  targetTotal: number
): number[] {
  if (values.length === 0) return [];

  const currentTotal = values.reduce((sum, v) => sum + v, 0);
  if (currentTotal === 0) {
    // Distribute evenly
    const evenValue = targetTotal / values.length;
    return values.map(() => evenValue);
  }

  const scale = targetTotal / currentTotal;
  return values.map(v => v * scale);
}

/**
 * Calculate percentage of total for each value.
 *
 * @param values - Array of values
 * @returns Array of percentages (0-100)
 */
export function toPercentages(values: number[]): number[] {
  return normalizeToTotal(values, 100);
}

/**
 * Clamp sizes to min/max bounds.
 *
 * @param sizes - Array of sizes
 * @param minSize - Minimum allowed size
 * @param maxSize - Maximum allowed size
 * @returns Array of clamped sizes
 */
export function clampSizes(
  sizes: number[],
  minSize: number,
  maxSize: number
): number[] {
  return sizes.map(size => Math.max(minSize, Math.min(maxSize, size)));
}

/**
 * Calculate weights for pyramid-style layouts.
 * Bottom is widest, top is narrowest.
 *
 * @param levels - Number of pyramid levels
 * @param bottomWidth - Width of bottom level (1.0 = full width)
 * @param topWidth - Width of top level
 * @returns Array of widths from bottom to top
 */
export function pyramidWidths(
  levels: number,
  bottomWidth: number = 1.0,
  topWidth: number = 0.4
): number[] {
  if (levels <= 0) return [];
  if (levels === 1) return [bottomWidth];

  const step = (bottomWidth - topWidth) / (levels - 1);

  return Array.from({ length: levels }, (_, i) =>
    bottomWidth - i * step
  );
}

/**
 * Calculate step heights for process/timeline layouts.
 * Can be equal or proportional to duration/importance.
 *
 * @param values - Array of step values/durations
 * @param totalHeight - Total available height
 * @param minStepHeight - Minimum height per step
 * @returns Array of step heights
 */
export function stepHeights(
  values: number[],
  totalHeight: number,
  minStepHeight: number = 0.3
): number[] {
  if (values.length === 0) return [];

  const proportional = normalizeToTotal(values, totalHeight);

  // Ensure minimum heights
  const adjusted = proportional.map(h => Math.max(h, minStepHeight));

  // If adjustments caused overflow, scale down proportionally
  const adjustedTotal = adjusted.reduce((sum, h) => sum + h, 0);
  if (adjustedTotal > totalHeight) {
    const scale = totalHeight / adjustedTotal;
    return adjusted.map(h => h * scale);
  }

  return adjusted;
}
