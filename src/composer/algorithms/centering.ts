/**
 * Centering Algorithm
 *
 * Center elements within available space horizontally, vertically, or both.
 */

export interface CenteredPosition {
  x: number;
  y: number;
}

/**
 * Center an element horizontally within a container.
 *
 * @param elementW - Width of element to center
 * @param containerX - X position of container
 * @param containerW - Width of container
 * @returns X position for centered element
 *
 * @example
 * centerHorizontal(3.0, 0.6, 8.8)
 * // Returns 3.5 (element centered in container)
 */
export function centerHorizontal(
  elementW: number,
  containerX: number,
  containerW: number
): number {
  return containerX + (containerW - elementW) / 2;
}

/**
 * Center an element vertically within a container.
 *
 * @param elementH - Height of element to center
 * @param containerY - Y position of container
 * @param containerH - Height of container
 * @returns Y position for centered element
 */
export function centerVertical(
  elementH: number,
  containerY: number,
  containerH: number
): number {
  return containerY + (containerH - elementH) / 2;
}

/**
 * Center an element both horizontally and vertically.
 *
 * @param elementW - Width of element
 * @param elementH - Height of element
 * @param containerX - X position of container
 * @param containerY - Y position of container
 * @param containerW - Width of container
 * @param containerH - Height of container
 * @returns { x, y } position for centered element
 */
export function centerBoth(
  elementW: number,
  elementH: number,
  containerX: number,
  containerY: number,
  containerW: number,
  containerH: number
): CenteredPosition {
  return {
    x: centerHorizontal(elementW, containerX, containerW),
    y: centerVertical(elementH, containerY, containerH),
  };
}

/**
 * Center an element on a slide (using standard slide dimensions).
 *
 * @param elementW - Width of element
 * @param elementH - Height of element
 * @param slideW - Slide width (default: 10)
 * @param slideH - Slide height (default: 5.625)
 * @returns { x, y } position for centered element
 */
export function centerOnSlide(
  elementW: number,
  elementH: number,
  slideW: number = 10,
  slideH: number = 5.625
): CenteredPosition {
  return centerBoth(elementW, elementH, 0, 0, slideW, slideH);
}

/**
 * Align element to left edge with optional offset.
 *
 * @param containerX - X position of container
 * @param offset - Offset from left edge
 * @returns X position
 */
export function alignLeft(containerX: number, offset: number = 0): number {
  return containerX + offset;
}

/**
 * Align element to right edge.
 *
 * @param elementW - Width of element
 * @param containerX - X position of container
 * @param containerW - Width of container
 * @param offset - Offset from right edge
 * @returns X position
 */
export function alignRight(
  elementW: number,
  containerX: number,
  containerW: number,
  offset: number = 0
): number {
  return containerX + containerW - elementW - offset;
}

/**
 * Align element to top edge with optional offset.
 *
 * @param containerY - Y position of container
 * @param offset - Offset from top edge
 * @returns Y position
 */
export function alignTop(containerY: number, offset: number = 0): number {
  return containerY + offset;
}

/**
 * Align element to bottom edge.
 *
 * @param elementH - Height of element
 * @param containerY - Y position of container
 * @param containerH - Height of container
 * @param offset - Offset from bottom edge
 * @returns Y position
 */
export function alignBottom(
  elementH: number,
  containerY: number,
  containerH: number,
  offset: number = 0
): number {
  return containerY + containerH - elementH - offset;
}

/**
 * Position element at a specific anchor point within container.
 */
export type AnchorPoint =
  | 'top-left' | 'top-center' | 'top-right'
  | 'middle-left' | 'center' | 'middle-right'
  | 'bottom-left' | 'bottom-center' | 'bottom-right';

/**
 * Position element at an anchor point within container.
 *
 * @param elementW - Width of element
 * @param elementH - Height of element
 * @param containerX - X position of container
 * @param containerY - Y position of container
 * @param containerW - Width of container
 * @param containerH - Height of container
 * @param anchor - Anchor point
 * @param offsetX - Horizontal offset
 * @param offsetY - Vertical offset
 * @returns { x, y } position
 */
export function anchorPosition(
  elementW: number,
  elementH: number,
  containerX: number,
  containerY: number,
  containerW: number,
  containerH: number,
  anchor: AnchorPoint,
  offsetX: number = 0,
  offsetY: number = 0
): CenteredPosition {
  let x: number;
  let y: number;

  // Horizontal positioning
  if (anchor.includes('left')) {
    x = containerX + offsetX;
  } else if (anchor.includes('right')) {
    x = containerX + containerW - elementW - offsetX;
  } else {
    x = centerHorizontal(elementW, containerX, containerW);
  }

  // Vertical positioning
  if (anchor.includes('top')) {
    y = containerY + offsetY;
  } else if (anchor.includes('bottom')) {
    y = containerY + containerH - elementH - offsetY;
  } else {
    y = centerVertical(elementH, containerY, containerH);
  }

  return { x, y };
}
