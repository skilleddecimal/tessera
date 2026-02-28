/**
 * Contrast Calculations for WCAG Compliance
 *
 * Implements WCAG 2.1 contrast ratio algorithms for ensuring
 * accessible text and icon visibility.
 */

/**
 * Convert hex color to RGB values
 */
export function hexToRgb(hex: string): { r: number; g: number; b: number } {
  // Remove # if present
  hex = hex.replace(/^#/, '');

  // Handle 3-character hex
  if (hex.length === 3) {
    hex = hex.split('').map(c => c + c).join('');
  }

  const num = parseInt(hex, 16);
  return {
    r: (num >> 16) & 255,
    g: (num >> 8) & 255,
    b: num & 255,
  };
}

/**
 * Convert RGB to hex color
 */
export function rgbToHex(r: number, g: number, b: number): string {
  return '#' + [r, g, b]
    .map(x => Math.round(Math.max(0, Math.min(255, x))))
    .map(x => x.toString(16).padStart(2, '0'))
    .join('');
}

/**
 * Calculate relative luminance per WCAG 2.1
 * https://www.w3.org/TR/WCAG21/#dfn-relative-luminance
 */
export function relativeLuminance(hex: string): number {
  const { r, g, b } = hexToRgb(hex);

  const [rs, gs, bs] = [r, g, b].map(c => {
    c = c / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });

  return 0.2126 * rs + 0.7152 * gs + 0.0722 * bs;
}

/**
 * Calculate contrast ratio between two colors
 * https://www.w3.org/TR/WCAG21/#dfn-contrast-ratio
 *
 * @returns Contrast ratio (1:1 to 21:1)
 */
export function contrastRatio(fg: string, bg: string): number {
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);

  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);

  return (lighter + 0.05) / (darker + 0.05);
}

/**
 * Check if contrast meets WCAG AA standard
 *
 * @param fg Foreground color (text)
 * @param bg Background color
 * @param largeText Whether text is large (18pt+ or 14pt+ bold)
 * @returns true if meets WCAG AA
 */
export function meetsWcagAA(fg: string, bg: string, largeText: boolean = false): boolean {
  const ratio = contrastRatio(fg, bg);
  return largeText ? ratio >= 3.0 : ratio >= 4.5;
}

/**
 * Check if contrast meets WCAG AAA standard
 */
export function meetsWcagAAA(fg: string, bg: string, largeText: boolean = false): boolean {
  const ratio = contrastRatio(fg, bg);
  return largeText ? ratio >= 4.5 : ratio >= 7.0;
}

/**
 * Darken a color by a percentage
 */
export function darken(hex: string, percent: number): string {
  const { r, g, b } = hexToRgb(hex);
  const factor = 1 - percent / 100;

  return rgbToHex(
    Math.round(r * factor),
    Math.round(g * factor),
    Math.round(b * factor)
  );
}

/**
 * Lighten a color by a percentage
 */
export function lighten(hex: string, percent: number): string {
  const { r, g, b } = hexToRgb(hex);
  const factor = percent / 100;

  return rgbToHex(
    Math.round(r + (255 - r) * factor),
    Math.round(g + (255 - g) * factor),
    Math.round(b + (255 - b) * factor)
  );
}

/**
 * Auto-fix contrast by adjusting text color until minimum ratio is met
 *
 * @param textColor Original text color
 * @param bgColor Background color
 * @param minRatio Minimum contrast ratio (default 4.5 for WCAG AA)
 * @returns Adjusted text color
 */
export function autoFixContrast(
  textColor: string,
  bgColor: string,
  minRatio: number = 4.5
): string {
  let currentColor = textColor;
  let ratio = contrastRatio(currentColor, bgColor);

  // If already meets requirement, return as-is
  if (ratio >= minRatio) {
    return currentColor;
  }

  // Determine if we need to darken or lighten
  const bgLuminance = relativeLuminance(bgColor);
  const shouldDarken = bgLuminance > 0.5;

  // Iteratively adjust until we meet the ratio
  let step = 5;
  let iterations = 0;
  const maxIterations = 20;

  while (ratio < minRatio && iterations < maxIterations) {
    currentColor = shouldDarken
      ? darken(currentColor, step)
      : lighten(currentColor, step);

    ratio = contrastRatio(currentColor, bgColor);
    iterations++;

    // If we've gone too far (black or white), stop
    const { r, g, b } = hexToRgb(currentColor);
    if (shouldDarken && r === 0 && g === 0 && b === 0) break;
    if (!shouldDarken && r === 255 && g === 255 && b === 255) break;
  }

  // If still not meeting ratio, use black or white
  if (ratio < minRatio) {
    currentColor = shouldDarken ? '#000000' : '#FFFFFF';
  }

  return currentColor;
}

/**
 * Get optimal text color (black or white) for a background
 */
export function getOptimalTextColor(bgColor: string): string {
  const luminance = relativeLuminance(bgColor);
  return luminance > 0.179 ? '#000000' : '#FFFFFF';
}

/**
 * Check if a color is considered "light"
 */
export function isLightColor(hex: string): boolean {
  return relativeLuminance(hex) > 0.5;
}

/**
 * Adjust saturation of a color
 */
export function adjustSaturation(hex: string, factor: number): string {
  const { r, g, b } = hexToRgb(hex);

  // Convert to HSL
  const max = Math.max(r, g, b) / 255;
  const min = Math.min(r, g, b) / 255;
  const l = (max + min) / 2;

  let h = 0;
  let s = 0;

  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);

    switch (max) {
      case r / 255:
        h = ((g / 255 - b / 255) / d + (g < b ? 6 : 0)) / 6;
        break;
      case g / 255:
        h = ((b / 255 - r / 255) / d + 2) / 6;
        break;
      case b / 255:
        h = ((r / 255 - g / 255) / d + 4) / 6;
        break;
    }
  }

  // Adjust saturation
  s = Math.max(0, Math.min(1, s * factor));

  // Convert back to RGB
  const hue2rgb = (p: number, q: number, t: number) => {
    if (t < 0) t += 1;
    if (t > 1) t -= 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  };

  let newR: number, newG: number, newB: number;

  if (s === 0) {
    newR = newG = newB = l;
  } else {
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    newR = hue2rgb(p, q, h + 1 / 3);
    newG = hue2rgb(p, q, h);
    newB = hue2rgb(p, q, h - 1 / 3);
  }

  return rgbToHex(
    Math.round(newR * 255),
    Math.round(newG * 255),
    Math.round(newB * 255)
  );
}
