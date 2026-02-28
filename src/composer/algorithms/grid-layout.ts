/**
 * Grid Layout Algorithm
 *
 * Arranges items in a rows × cols grid with consistent spacing.
 * Returns cell positions and dimensions for each grid cell.
 */

export interface GridCell {
  /** Row index (0-based) */
  row: number;
  /** Column index (0-based) */
  col: number;
  /** X position of cell */
  x: number;
  /** Y position of cell */
  y: number;
  /** Width of cell */
  w: number;
  /** Height of cell */
  h: number;
}

/**
 * Generate a grid layout with specified rows and columns.
 *
 * @param rows - Number of rows
 * @param cols - Number of columns
 * @param startX - Starting X position
 * @param startY - Starting Y position
 * @param availableW - Total available width
 * @param availableH - Total available height
 * @param gapX - Horizontal gap between columns
 * @param gapY - Vertical gap between rows
 * @returns Array of GridCell objects in row-major order
 *
 * @example
 * gridLayout(2, 3, 0.6, 1.5, 8.8, 3.2, 0.3, 0.25)
 * // Returns 6 cells in a 2×3 grid
 */
export function gridLayout(
  rows: number,
  cols: number,
  startX: number,
  startY: number,
  availableW: number,
  availableH: number,
  gapX: number,
  gapY: number
): GridCell[] {
  if (rows <= 0 || cols <= 0) return [];

  // Calculate cell dimensions with minimum size validation (0.5" minimum)
  const MIN_CELL_SIZE = 0.5;
  const rawCellW = (availableW - (cols - 1) * gapX) / cols;
  const rawCellH = (availableH - (rows - 1) * gapY) / rows;
  const cellW = Math.max(MIN_CELL_SIZE, rawCellW);
  const cellH = Math.max(MIN_CELL_SIZE, rawCellH);

  const cells: GridCell[] = [];

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      cells.push({
        row: r,
        col: c,
        x: startX + c * (cellW + gapX),
        y: startY + r * (cellH + gapY),
        w: cellW,
        h: cellH,
      });
    }
  }

  return cells;
}

/**
 * Generate a grid layout for a specific number of items.
 * Automatically determines optimal rows/cols.
 *
 * @param itemCount - Number of items to arrange
 * @param startX - Starting X position
 * @param startY - Starting Y position
 * @param availableW - Total available width
 * @param availableH - Total available height
 * @param gapX - Horizontal gap
 * @param gapY - Vertical gap
 * @param preferRows - Prefer more rows (taller) vs more cols (wider)
 * @returns Array of GridCell objects
 */
export function autoGridLayout(
  itemCount: number,
  startX: number,
  startY: number,
  availableW: number,
  availableH: number,
  gapX: number,
  gapY: number,
  preferRows: boolean = false
): GridCell[] {
  if (itemCount <= 0) return [];

  // Determine optimal grid dimensions
  const { rows, cols } = calculateOptimalGrid(
    itemCount,
    availableW,
    availableH,
    preferRows
  );

  return gridLayout(rows, cols, startX, startY, availableW, availableH, gapX, gapY)
    .slice(0, itemCount);
}

/**
 * Calculate optimal grid dimensions for a given item count.
 */
export function calculateOptimalGrid(
  itemCount: number,
  availableW: number,
  availableH: number,
  preferRows: boolean = false
): { rows: number; cols: number } {
  if (itemCount <= 0) return { rows: 0, cols: 0 };
  if (itemCount === 1) return { rows: 1, cols: 1 };

  // Calculate aspect ratio
  const aspectRatio = availableW / availableH;

  // Try different grid configurations
  let bestRows = 1;
  let bestCols = itemCount;
  let bestScore = Infinity;

  for (let rows = 1; rows <= itemCount; rows++) {
    const cols = Math.ceil(itemCount / rows);
    const gridRatio = cols / rows;
    const ratioDiff = Math.abs(gridRatio - aspectRatio);
    const wastedCells = rows * cols - itemCount;

    // Score based on ratio match and wasted space
    let score = ratioDiff + wastedCells * 0.5;
    if (preferRows) score -= rows * 0.1;

    if (score < bestScore) {
      bestScore = score;
      bestRows = rows;
      bestCols = cols;
    }
  }

  return { rows: bestRows, cols: bestCols };
}

/**
 * Get a specific cell from a grid by index.
 *
 * @param index - 0-based index (row-major order)
 * @param rows - Number of rows
 * @param cols - Number of columns
 * @returns Row and column indices
 */
export function getCellPosition(
  index: number,
  rows: number,
  cols: number
): { row: number; col: number } {
  return {
    row: Math.floor(index / cols),
    col: index % cols,
  };
}
