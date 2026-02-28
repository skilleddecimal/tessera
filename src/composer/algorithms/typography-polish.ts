/**
 * Typography Polish System
 *
 * Advanced typography refinements:
 * - Letter spacing (tracking)
 * - Line height optimization
 * - Text decoration styles
 * - Drop caps
 * - Pull quotes
 * - Typographic hierarchy helpers
 */

import type { SlideElement, TextProps } from '../../types/index.js';

// ID counter for unique element IDs
let idCounter = 0;
const id = (prefix: string = 'el') => `${prefix}_${String(++idCounter).padStart(3, '0')}`;
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Typography style configuration
 */
export interface TypographyStyle {
  fontSize: number;
  fontWeight: 'normal' | 'bold';
  letterSpacing: number;  // in points (em-relative in final)
  lineHeight: number;     // multiplier
  textTransform?: 'none' | 'uppercase' | 'lowercase' | 'capitalize';
  fontStyle?: 'normal' | 'italic';
}

/**
 * Predefined typography styles
 */
export const TYPOGRAPHY_STYLES: Record<string, TypographyStyle> = {
  /** Hero/title text - large, spacious */
  hero: {
    fontSize: 44,
    fontWeight: 'bold',
    letterSpacing: -1.5, // Tight tracking for large text
    lineHeight: 1.1,
  },

  /** Section heading */
  heading1: {
    fontSize: 32,
    fontWeight: 'bold',
    letterSpacing: -0.8,
    lineHeight: 1.2,
  },

  /** Subsection heading */
  heading2: {
    fontSize: 24,
    fontWeight: 'bold',
    letterSpacing: -0.4,
    lineHeight: 1.25,
  },

  /** Card/component heading */
  heading3: {
    fontSize: 18,
    fontWeight: 'bold',
    letterSpacing: 0,
    lineHeight: 1.3,
  },

  /** Body text - optimized for readability */
  body: {
    fontSize: 14,
    fontWeight: 'normal',
    letterSpacing: 0.1,
    lineHeight: 1.5,
  },

  /** Large body text */
  bodyLarge: {
    fontSize: 16,
    fontWeight: 'normal',
    letterSpacing: 0.05,
    lineHeight: 1.5,
  },

  /** Small/caption text */
  caption: {
    fontSize: 11,
    fontWeight: 'normal',
    letterSpacing: 0.2,
    lineHeight: 1.4,
  },

  /** Overline/label - uppercase small */
  overline: {
    fontSize: 10,
    fontWeight: 'bold',
    letterSpacing: 1.5, // Wide tracking for uppercase
    lineHeight: 1.4,
    textTransform: 'uppercase',
  },

  /** Stat/number display */
  display: {
    fontSize: 56,
    fontWeight: 'bold',
    letterSpacing: -2,
    lineHeight: 1.0,
  },

  /** Quote text - stylized */
  quote: {
    fontSize: 20,
    fontWeight: 'normal',
    letterSpacing: 0.1,
    lineHeight: 1.6,
    fontStyle: 'italic',
  },

  /** Button text */
  button: {
    fontSize: 12,
    fontWeight: 'bold',
    letterSpacing: 0.8,
    lineHeight: 1.2,
    textTransform: 'uppercase',
  },

  /** Code/monospace */
  code: {
    fontSize: 13,
    fontWeight: 'normal',
    letterSpacing: 0,
    lineHeight: 1.4,
  },
};

/**
 * Build a text element with refined typography
 */
export function buildStyledText(
  x: number,
  y: number,
  w: number,
  content: string,
  style: keyof typeof TYPOGRAPHY_STYLES | TypographyStyle,
  options: {
    color?: string;
    align?: 'left' | 'center' | 'right';
    fontFace?: string;
  } = {},
  baseId: string = 'text'
): SlideElement {
  const cfg = typeof style === 'string' ? TYPOGRAPHY_STYLES[style] : style;
  const {
    color = '1F2937',
    align = 'left',
    fontFace = 'Inter',
  } = options;

  // Apply text transform
  let transformedContent = content;
  if (cfg.textTransform === 'uppercase') {
    transformedContent = content.toUpperCase();
  } else if (cfg.textTransform === 'lowercase') {
    transformedContent = content.toLowerCase();
  } else if (cfg.textTransform === 'capitalize') {
    transformedContent = content.replace(/\b\w/g, c => c.toUpperCase());
  }

  // Calculate height based on line count and line height
  const lineCount = Math.ceil(content.length / (w / (cfg.fontSize / 72 * 0.5)));
  const h = (cfg.fontSize / 72) * cfg.lineHeight * Math.max(1, lineCount);

  return {
    id: id(baseId),
    type: 'text',
    x, y, w, h,
    props: {
      content: transformedContent,
      fontSize: cfg.fontSize,
      fontFace,
      color,
      bold: cfg.fontWeight === 'bold',
      italic: cfg.fontStyle === 'italic',
      align,
      valign: 'top',
      charSpacing: cfg.letterSpacing,
      lineSpacingMultiple: cfg.lineHeight,
    } as TextProps,
    content: transformedContent,
    fontSize: cfg.fontSize,
    fontWeight: cfg.fontWeight,
    fontFamily: fontFace,
    color,
    align,
    semantic: { role: 'body_text', weight: 'primary' },
  };
}

/**
 * Build an overline label (small uppercase text above heading)
 */
export function buildOverline(
  x: number,
  y: number,
  w: number,
  text: string,
  options: {
    color?: string;
    fontFace?: string;
    align?: 'left' | 'center' | 'right';
  } = {},
  baseId: string = 'overline'
): SlideElement {
  return buildStyledText(x, y, w, text, 'overline', options, baseId);
}

/**
 * Build a pull quote (emphasized quote with decorative marks)
 */
export function buildPullQuote(
  x: number,
  y: number,
  w: number,
  quote: string,
  options: {
    quoteColor?: string;
    textColor?: string;
    markColor?: string;
    fontFace?: string;
    attribution?: string;
  } = {},
  baseId: string = 'pullquote'
): SlideElement[] {
  const {
    textColor = '1F2937',
    markColor = '6366F1',
    fontFace = 'Georgia',
    attribution,
  } = options;

  const elements: SlideElement[] = [];
  const markSize = 0.4;
  const textY = y + markSize * 0.5;

  // Opening quote mark
  elements.push({
    id: id(`${baseId}_open`),
    type: 'text',
    x: x - 0.1,
    y: y - 0.1,
    w: markSize,
    h: markSize,
    props: {
      content: '"',
      fontSize: 72,
      fontFace: 'Georgia',
      color: markColor,
      bold: false,
      align: 'left',
    },
    content: '"',
    fontSize: 72,
    color: markColor,
    semantic: { role: 'quote_mark', weight: 'decorative' },
  });

  // Quote text
  const quoteStyle = TYPOGRAPHY_STYLES.quote;
  const quoteH = (quoteStyle.fontSize / 72) * quoteStyle.lineHeight * Math.ceil(quote.length / (w / (quoteStyle.fontSize / 72 * 0.5)));

  elements.push({
    id: id(`${baseId}_text`),
    type: 'text',
    x: x + markSize * 0.5,
    y: textY,
    w: w - markSize,
    h: quoteH,
    props: {
      content: quote,
      fontSize: quoteStyle.fontSize,
      fontFace,
      color: textColor,
      italic: true,
      align: 'left',
      lineSpacingMultiple: quoteStyle.lineHeight,
    },
    content: quote,
    fontSize: quoteStyle.fontSize,
    fontFamily: fontFace,
    color: textColor,
    semantic: { role: 'quote', weight: 'primary' },
  });

  // Attribution (if provided)
  if (attribution) {
    elements.push({
      id: id(`${baseId}_attr`),
      type: 'text',
      x: x + markSize * 0.5,
      y: textY + quoteH + 0.1,
      w: w - markSize,
      h: 0.2,
      props: {
        content: `— ${attribution}`,
        fontSize: 12,
        fontFace: 'Inter',
        color: '6B7280',
        italic: false,
        align: 'left',
      },
      content: `— ${attribution}`,
      fontSize: 12,
      color: '6B7280',
      semantic: { role: 'attribution', weight: 'secondary' },
    });
  }

  return elements;
}

/**
 * Build a drop cap (large first letter)
 */
export function buildDropCap(
  x: number,
  y: number,
  w: number,
  text: string,
  options: {
    dropCapColor?: string;
    textColor?: string;
    fontFace?: string;
    dropCapSize?: number;
  } = {},
  baseId: string = 'dropcap'
): SlideElement[] {
  const {
    dropCapColor = '6366F1',
    textColor = '1F2937',
    fontFace = 'Georgia',
    dropCapSize = 48,
  } = options;

  const elements: SlideElement[] = [];

  if (!text || text.length === 0) return elements;

  const firstLetter = text.charAt(0);
  const restOfText = text.slice(1);
  const dropCapW = dropCapSize / 72 * 0.8;
  const dropCapH = dropCapSize / 72;

  // Drop cap letter
  elements.push({
    id: id(`${baseId}_letter`),
    type: 'text',
    x,
    y,
    w: dropCapW,
    h: dropCapH,
    props: {
      content: firstLetter,
      fontSize: dropCapSize,
      fontFace,
      color: dropCapColor,
      bold: true,
      align: 'left',
    },
    content: firstLetter,
    fontSize: dropCapSize,
    fontWeight: 'bold',
    color: dropCapColor,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  // Rest of text (wrapped around drop cap)
  const textX = x + dropCapW + 0.05;
  const textW = w - dropCapW - 0.05;

  elements.push({
    id: id(`${baseId}_text`),
    type: 'text',
    x: textX,
    y,
    w: textW,
    h: dropCapH,
    props: {
      content: restOfText,
      fontSize: 14,
      fontFace: 'Inter',
      color: textColor,
      align: 'left',
      lineSpacingMultiple: 1.5,
    },
    content: restOfText,
    fontSize: 14,
    color: textColor,
    semantic: { role: 'body_text', weight: 'primary' },
  });

  return elements;
}

/**
 * Build a highlighted/marked text element
 */
export function buildHighlightedText(
  x: number,
  y: number,
  w: number,
  text: string,
  options: {
    highlightColor?: string;
    textColor?: string;
    fontSize?: number;
    fontFace?: string;
  } = {},
  baseId: string = 'highlight'
): SlideElement[] {
  const {
    highlightColor = 'FEF3C7', // Light yellow
    textColor = '1F2937',
    fontSize = 14,
    fontFace = 'Inter',
  } = options;

  const h = fontSize / 72 * 1.5;

  return [
    // Highlight background
    {
      id: id(`${baseId}_bg`),
      type: 'shape',
      x: x - 0.02,
      y: y - 0.01,
      w: w + 0.04,
      h: h + 0.02,
      props: {
        shape: 'RECTANGLE',
        fill: highlightColor,
      },
      fill: highlightColor,
      shapeType: 'RECTANGLE',
      semantic: { role: 'decorative', weight: 'decorative' },
    },
    // Text
    {
      id: id(`${baseId}_text`),
      type: 'text',
      x, y, w, h,
      props: {
        content: text,
        fontSize,
        fontFace,
        color: textColor,
        align: 'left',
      },
      content: text,
      fontSize,
      color: textColor,
      semantic: { role: 'body_text', weight: 'primary' },
    },
  ];
}

/**
 * Build text with underline accent
 */
export function buildUnderlinedText(
  x: number,
  y: number,
  w: number,
  text: string,
  options: {
    textColor?: string;
    underlineColor?: string;
    underlineThickness?: number;
    underlineGap?: number;
    fontSize?: number;
    fontFace?: string;
    fontWeight?: 'normal' | 'bold';
  } = {},
  baseId: string = 'underlined'
): SlideElement[] {
  const {
    textColor = '1F2937',
    underlineColor = '6366F1',
    underlineThickness = 0.02,
    underlineGap = 0.03,
    fontSize = 18,
    fontFace = 'Inter',
    fontWeight = 'bold',
  } = options;

  const textH = fontSize / 72 * 1.2;

  return [
    // Text
    {
      id: id(`${baseId}_text`),
      type: 'text',
      x, y, w,
      h: textH,
      props: {
        content: text,
        fontSize,
        fontFace,
        color: textColor,
        bold: fontWeight === 'bold',
        align: 'left',
      },
      content: text,
      fontSize,
      fontWeight,
      color: textColor,
      semantic: { role: 'body_text', weight: 'primary' },
    },
    // Underline
    {
      id: id(`${baseId}_line`),
      type: 'shape',
      x,
      y: y + textH + underlineGap,
      w,
      h: underlineThickness,
      props: {
        shape: 'RECTANGLE',
        fill: underlineColor,
      },
      fill: underlineColor,
      shapeType: 'RECTANGLE',
      semantic: { role: 'accent_bar', weight: 'decorative' },
    },
  ];
}

/**
 * Build a text block with left accent bar
 */
export function buildAccentedBlock(
  x: number,
  y: number,
  w: number,
  text: string,
  options: {
    accentColor?: string;
    accentWidth?: number;
    textColor?: string;
    bgColor?: string;
    fontSize?: number;
    padding?: number;
  } = {},
  baseId: string = 'accented'
): SlideElement[] {
  const {
    accentColor = '6366F1',
    accentWidth = 0.04,
    textColor = '1F2937',
    bgColor = 'F9FAFB',
    fontSize = 14,
    padding = 0.12,
  } = options;

  const lineCount = Math.ceil(text.length / ((w - accentWidth - padding * 2) / (fontSize / 72 * 0.5)));
  const contentH = (fontSize / 72) * 1.5 * lineCount;
  const h = contentH + padding * 2;

  return [
    // Background
    {
      id: id(`${baseId}_bg`),
      type: 'shape',
      x, y, w, h,
      props: {
        shape: 'RECTANGLE',
        fill: bgColor,
      },
      fill: bgColor,
      shapeType: 'RECTANGLE',
      semantic: { role: 'container', weight: 'structural' },
    },
    // Accent bar
    {
      id: id(`${baseId}_accent`),
      type: 'shape',
      x, y,
      w: accentWidth,
      h,
      props: {
        shape: 'RECTANGLE',
        fill: accentColor,
      },
      fill: accentColor,
      shapeType: 'RECTANGLE',
      semantic: { role: 'accent_bar', weight: 'decorative' },
    },
    // Text
    {
      id: id(`${baseId}_text`),
      type: 'text',
      x: x + accentWidth + padding,
      y: y + padding,
      w: w - accentWidth - padding * 2,
      h: contentH,
      props: {
        content: text,
        fontSize,
        fontFace: 'Inter',
        color: textColor,
        align: 'left',
        lineSpacingMultiple: 1.5,
      },
      content: text,
      fontSize,
      color: textColor,
      semantic: { role: 'body_text', weight: 'primary' },
    },
  ];
}

/**
 * Calculate optimal font size for text to fit in box
 */
export function calculateFitFontSize(
  text: string,
  maxWidth: number,
  maxHeight: number,
  options: {
    minFontSize?: number;
    maxFontSize?: number;
    lineHeight?: number;
  } = {}
): number {
  const {
    minFontSize = 10,
    maxFontSize = 72,
    lineHeight = 1.2,
  } = options;

  // Approximate character width ratio
  const charWidthRatio = 0.5;

  // Binary search for best font size
  let low = minFontSize;
  let high = maxFontSize;
  let result = minFontSize;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    const charWidth = (mid / 72) * charWidthRatio;
    const charsPerLine = Math.floor(maxWidth / charWidth);
    const lines = Math.ceil(text.length / charsPerLine);
    const textHeight = (mid / 72) * lineHeight * lines;

    if (textHeight <= maxHeight) {
      result = mid;
      low = mid + 1;
    } else {
      high = mid - 1;
    }
  }

  return result;
}
