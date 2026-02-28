import type { FontPairing } from '../types/index.js';

/**
 * Typography scale - the ONLY font sizes the system should use.
 * All values in points (pt).
 */
export const TYPE_SCALE = {
  display: 56,      // large display text (section dividers)
  hero: 52,         // title slide main text
  stat_hero: 72,    // single stat callout (very large)
  stat: 48,         // general stat number size
  h1: 44,           // slide titles
  h2: 32,           // section headers
  h3: 24,           // sub-headers
  stat_large: 36,   // big stat numbers
  stat_medium: 28,  // medium stat numbers
  body: 16,         // body text
  body_small: 14,   // secondary body
  caption: 12,      // captions, footnotes
  label: 11,        // icon labels, tag pills
  micro: 10,        // smallest allowed text
} as const;

/**
 * Line height multipliers for different text types.
 */
export const LINE_HEIGHT = {
  tight: 0.9,       // hero titles, stats
  normal: 1.2,      // body text
  relaxed: 1.4,     // body with more breathing room
  loose: 1.6,       // captions, labels
} as const;

/**
 * Character spacing adjustments in points.
 */
export const CHAR_SPACING = {
  tight: -0.5,      // large headings
  normal: 0,        // body text
  wide: 0.5,        // labels, all-caps
  extra_wide: 1.0,  // micro text
} as const;

/**
 * Predefined font pairings for different moods.
 */
export const FONT_PAIRINGS: Record<string, FontPairing> = {
  modern: { header: 'Trebuchet MS', body: 'Calibri' },
  classic: { header: 'Georgia', body: 'Calibri' },
  clean: { header: 'Arial', body: 'Arial' },
  tech: { header: 'Consolas', body: 'Calibri' },
  elegant: { header: 'Garamond', body: 'Calibri' },
  bold: { header: 'Impact', body: 'Arial' },
} as const;

/**
 * Get a font pairing by name with fallback to modern.
 */
export function getFontPairing(name: string): FontPairing {
  return FONT_PAIRINGS[name] || FONT_PAIRINGS.modern;
}

/**
 * Calculate font size for a stat number based on digit count.
 * Longer numbers get slightly smaller to fit.
 */
export function getStatFontSize(value: string, baseSize: number): number {
  const length = value.replace(/[^0-9a-zA-Z]/g, '').length;
  if (length <= 3) return baseSize;
  if (length <= 5) return baseSize * 0.9;
  if (length <= 7) return baseSize * 0.8;
  return baseSize * 0.7;
}
