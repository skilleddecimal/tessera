/**
 * Slide dimension constants.
 * All values in inches.
 */
export const SLIDE = {
  /** Slide width for 16:9 aspect ratio */
  W: 10,
  /** Slide width alias */
  WIDTH: 10,
  /** Slide height for 16:9 aspect ratio */
  H: 5.625,
  /** Slide height alias */
  HEIGHT: 5.625,
  /** Standard content margin from edges */
  MARGIN: 0.6,
  /** Minimum allowed margin (tight layouts) */
  MARGIN_TIGHT: 0.4,
  /** Usable content width (W - 2 * MARGIN) */
  CONTENT_W: 8.8,
  /** Usable content height (H - 2 * MARGIN) */
  CONTENT_H: 4.425,
  /** Standard title Y position */
  TITLE_Y: 0.4,
  /** Standard title height */
  TITLE_H: 0.55,
  /** Subtitle Y position (TITLE_Y + TITLE_H + GAP.SM) */
  SUBTITLE_Y: 1.2,
  /** Where main content starts below title */
  BODY_START_Y: 1.6,
} as const;

/**
 * Alternative slide dimensions for other aspect ratios.
 */
export const SLIDE_DIMENSIONS = {
  '16:9': { W: 10, H: 5.625, CONTENT_W: 8.8, CONTENT_H: 4.425 },
  '16:10': { W: 10, H: 6.25, CONTENT_W: 8.8, CONTENT_H: 5.05 },
  '4:3': { W: 10, H: 7.5, CONTENT_W: 8.8, CONTENT_H: 6.3 },
} as const;

/**
 * Standard gap sizes between elements.
 * All values in inches.
 */
export const GAP = {
  /** Extra small gap - minimal separation */
  XS: 0.15,
  /** Small gap - tight grouping */
  SM: 0.25,
  /** Medium gap - standard separation */
  MD: 0.35,
  /** Large gap - clear separation */
  LG: 0.5,
  /** Extra large gap - section separation */
  XL: 0.7,
} as const;

/**
 * Density multipliers for gap and spacing adjustments.
 */
export const DENSITY_MULTIPLIER = {
  compact: 0.8,
  comfortable: 1.0,
  spacious: 1.25,
} as const;

/**
 * Common element sizes in inches.
 */
export const ELEMENT_SIZES = {
  /** Icon circle diameter for icon grids */
  ICON_CIRCLE_SM: 0.5,
  ICON_CIRCLE_MD: 0.6,
  ICON_CIRCLE_LG: 0.8,
  /** Process flow icon size */
  PROCESS_ICON: 0.6,
  /** Card minimum height */
  CARD_MIN_H: 1.0,
  /** Tag pill height */
  TAG_PILL_H: 0.35,
  /** Accent bar width */
  ACCENT_BAR_W: 0.05,
  /** Connector line thickness (points) */
  CONNECTOR_WEIGHT: 1.5,
} as const;

/**
 * Grid snap size for alignment.
 */
export const GRID_SNAP = 0.1;

/**
 * Calculate gap with density adjustment.
 */
export function getGap(
  size: keyof typeof GAP,
  density: keyof typeof DENSITY_MULTIPLIER
): number {
  return GAP[size] * DENSITY_MULTIPLIER[density];
}

/**
 * Calculate margin with density adjustment.
 */
export function getMargin(
  density: keyof typeof DENSITY_MULTIPLIER
): number {
  // Compact uses tighter margins, spacious uses standard
  if (density === 'compact') return SLIDE.MARGIN_TIGHT;
  return SLIDE.MARGIN;
}
