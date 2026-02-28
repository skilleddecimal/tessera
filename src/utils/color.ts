/**
 * Color Utilities
 *
 * Hex interpolation, contrast checks, opacity helpers
 */

/** Parse hex string (with or without #) into [r, g, b] */
export function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '');
  return [
    parseInt(h.substring(0, 2), 16),
    parseInt(h.substring(2, 4), 16),
    parseInt(h.substring(4, 6), 16),
  ];
}

/** Convert [r, g, b] back to 6-char hex (no #) */
export function rgbToHex(r: number, g: number, b: number): string {
  return [r, g, b]
    .map((c) => Math.max(0, Math.min(255, Math.round(c))).toString(16).padStart(2, '0'))
    .join('')
    .toUpperCase();
}

/**
 * Linearly interpolate between two hex colors.
 * t=0 returns colorA, t=1 returns colorB.
 */
export function interpolateColor(colorA: string, colorB: string, t: number): string {
  const [r1, g1, b1] = hexToRgb(colorA);
  const [r2, g2, b2] = hexToRgb(colorB);
  return rgbToHex(
    r1 + (r2 - r1) * t,
    g1 + (g2 - g1) * t,
    b1 + (b2 - b1) * t
  );
}

/** Relative luminance (0-1) per WCAG */
export function luminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio between two hex colors */
export function contrastRatio(hexA: string, hexB: string): number {
  const lA = luminance(hexA);
  const lB = luminance(hexB);
  const lighter = Math.max(lA, lB);
  const darker = Math.min(lA, lB);
  return (lighter + 0.05) / (darker + 0.05);
}

/** Is this a dark color? (luminance below threshold) */
export function isDark(hex: string): boolean {
  return luminance(hex) < 0.4;
}

/** Darken a hex color by a factor (0-1). factor=0.2 makes it 20% darker. */
export function darken(hex: string, factor: number): string {
  const [r, g, b] = hexToRgb(hex);
  return rgbToHex(r * (1 - factor), g * (1 - factor), b * (1 - factor));
}

/** Lighten a hex color by a factor (0-1). */
export function lighten(hex: string, factor: number): string {
  const [r, g, b] = hexToRgb(hex);
  return rgbToHex(
    r + (255 - r) * factor,
    g + (255 - g) * factor,
    b + (255 - b) * factor
  );
}

/** Get a color at a given opacity against a background (pre-composited) */
export function compositeOver(fgHex: string, bgHex: string, opacity: number): string {
  const [fr, fg, fb] = hexToRgb(fgHex);
  const [br, bg_, bb] = hexToRgb(bgHex);
  return rgbToHex(
    fr * opacity + br * (1 - opacity),
    fg * opacity + bg_ * (1 - opacity),
    fb * opacity + bb * (1 - opacity)
  );
}

/** Convert opacity (0-1) to transparency (0-100) for pptxgenjs */
export function opacityToTransparency(opacity: number): number {
  return Math.round((1 - opacity) * 100);
}

/** Convert transparency (0-100) to opacity (0-1) */
export function transparencyToOpacity(transparency: number): number {
  return 1 - (transparency / 100);
}
