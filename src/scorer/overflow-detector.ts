/**
 * Text Overflow Detection for Quality Scoring
 *
 * Detects text that doesn't fit within its container bounds.
 */

import type { SlideElement } from '../types/index.js';

export interface OverflowDefect {
  type: 'overflow';
  severity: 'critical';
  elementId: string;
  estimatedWidth: number;
  containerWidth: number;
  message: string;
}

/**
 * Average character width factors for common fonts (in points per character at 1pt font)
 */
const CHAR_WIDTH_FACTORS: Record<string, number> = {
  'Calibri': 0.52,
  'Arial': 0.55,
  'Helvetica': 0.55,
  'Trebuchet MS': 0.53,
  'Georgia': 0.58,
  'Times New Roman': 0.50,
  'Consolas': 0.60,
  'Courier New': 0.60,
  'Verdana': 0.63,
  'Tahoma': 0.55,
};

/**
 * Estimate the width of text in inches
 */
export function estimateTextWidth(
  text: string,
  fontSize: number,
  fontFace: string = 'Calibri'
): number {
  const charWidthFactor = CHAR_WIDTH_FACTORS[fontFace] || 0.55;

  // Calculate width in points
  const widthPoints = text.length * charWidthFactor * fontSize;

  // Convert to inches (72 points = 1 inch)
  return widthPoints / 72;
}

/**
 * Estimate the height of text in inches
 */
export function estimateTextHeight(
  text: string,
  fontSize: number,
  containerWidth: number,
  lineSpacing: number = 1.2,
  fontFace: string = 'Calibri'
): number {
  const textWidth = estimateTextWidth(text, fontSize, fontFace);
  const numLines = Math.ceil(textWidth / containerWidth);

  // Line height in points, then convert to inches
  const lineHeightPoints = fontSize * lineSpacing;
  return (numLines * lineHeightPoints) / 72;
}

/**
 * Detect text overflow in elements
 */
export function detectOverflow(elements: SlideElement[]): OverflowDefect[] {
  const defects: OverflowDefect[] = [];

  for (const el of elements) {
    if (el.type !== 'text') continue;

    const content = el.content || '';
    if (!content) continue;

    const fontSize = el.fontSize || 16;
    const fontFace = el.fontFamily || 'Calibri';

    const estimatedWidth = estimateTextWidth(content, fontSize, fontFace);

    // Check horizontal overflow
    if (estimatedWidth > el.w) {
      defects.push({
        type: 'overflow',
        severity: 'critical',
        elementId: el.id,
        estimatedWidth,
        containerWidth: el.w,
        message: `Text in ${el.id} overflows container (${estimatedWidth.toFixed(2)}" > ${el.w.toFixed(2)}")`,
      });
    }

    // Check vertical overflow (multi-line text)
    const estimatedHeight = estimateTextHeight(content, fontSize, el.w, 1.2, fontFace);
    if (estimatedHeight > el.h * 1.1) { // 10% tolerance
      defects.push({
        type: 'overflow',
        severity: 'critical',
        elementId: el.id,
        estimatedWidth: estimatedHeight, // reusing field for height
        containerWidth: el.h,
        message: `Text in ${el.id} vertically overflows (${estimatedHeight.toFixed(2)}" > ${el.h.toFixed(2)}")`,
      });
    }
  }

  return defects;
}

/**
 * Fix overflow by reducing font size
 */
export function fixOverflow(elements: SlideElement[]): SlideElement[] {
  return elements.map(el => {
    if (el.type !== 'text') return el;

    const content = el.content || '';
    if (!content) return el;

    let fontSize = el.fontSize || 16;
    const fontFace = el.fontFamily || 'Calibri';
    const minFontSize = 10;

    // Reduce font size until text fits
    let iterations = 0;
    while (iterations < 5 && fontSize > minFontSize) {
      const estimatedWidth = estimateTextWidth(content, fontSize, fontFace);
      const estimatedHeight = estimateTextHeight(content, fontSize, el.w, 1.2, fontFace);

      if (estimatedWidth <= el.w && estimatedHeight <= el.h * 1.1) {
        break;
      }

      fontSize -= 2;
      iterations++;
    }

    if (fontSize !== (el.fontSize || 16)) {
      return { ...el, fontSize: Math.max(minFontSize, fontSize) };
    }

    return el;
  });
}

/**
 * Check if a title is too long
 */
export function isTitleTooLong(
  title: string,
  containerWidth: number,
  fontSize: number = 44
): boolean {
  const estimatedWidth = estimateTextWidth(title, fontSize, 'Trebuchet MS');
  return estimatedWidth > containerWidth;
}
