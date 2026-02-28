import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Compose a quote slide layout.
 *
 * Structure:
 * - Large quotation marks
 * - Quote text centered
 * - Attribution below
 */
export function composeQuoteSlide(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Get quote data
  const quote = slide.quote;

  // ELEMENT 1: Opening quotation mark (decorative)
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: 0.8,
    w: 1.5,
    h: 1.2,
    props: {
      content: '"',
      fontSize: 120,
      fontFace: 'Georgia',
      color: P.accent,
      bold: false,
      align: 'left',
      valign: 'top',
    } as TextProps,
    semantic: {
      role: 'decorative_element',
      weight: 'decorative',
    },
  });

  // ELEMENT 2: Quote text
  const quoteText = quote?.text || slide.body || '';
  if (quoteText) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.8,
      y: 1.6,
      w: SLIDE.CONTENT_W - 1.6,
      h: 2.2,
      props: {
        content: quoteText,
        fontSize: TYPE_SCALE.h2,
        fontFace: 'Georgia',
        color: P.text,
        italic: true,
        align: 'left',
        valign: 'middle',
        lineSpacingMultiple: 1.4,
      } as TextProps,
      semantic: {
        role: 'quote_text',
        weight: 'primary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 1.0,
        reading_order: 1,
      },
    });
  }

  // ELEMENT 3: Closing quotation mark (decorative)
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN + SLIDE.CONTENT_W - 1.5,
    y: 3.0,
    w: 1.5,
    h: 1.2,
    props: {
      content: '"',
      fontSize: 120,
      fontFace: 'Georgia',
      color: P.accent,
      bold: false,
      align: 'right',
      valign: 'bottom',
    } as TextProps,
    semantic: {
      role: 'decorative_element',
      weight: 'decorative',
    },
  });

  // ELEMENT 4: Attribution line
  elements.push({
    id: id(),
    type: 'shape',
    x: SLIDE.MARGIN + 0.8,
    y: 4.0,
    w: 0.8,
    h: 0.04,
    props: {
      shape: 'RECTANGLE',
      fill: P.accent,
    } as ShapeProps,
    semantic: {
      role: 'section_divider',
      weight: 'decorative',
    },
  });

  // ELEMENT 5: Attribution text
  const attribution = quote?.attribution || slide.subtitle || '';
  if (attribution) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.8,
      y: 4.15,
      w: SLIDE.CONTENT_W - 1.6,
      h: 0.5,
      props: {
        content: `— ${attribution}`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'attribution',
        weight: 'secondary',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.7,
        reading_order: 2,
      },
    });
  }

  // ELEMENT 6: Title (if provided, appears at bottom)
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 4.8,
      w: SLIDE.CONTENT_W,
      h: 0.4,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.label,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: {
        role: 'slide_title',
        weight: 'tertiary',
      },
    });
  }

  return elements;
}
