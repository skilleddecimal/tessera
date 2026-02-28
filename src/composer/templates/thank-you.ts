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
 * Compose a thank you/closing slide.
 */
export function composeThankYou(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Main message
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: 1.8,
    w: SLIDE.CONTENT_W,
    h: 1.2,
    props: {
      content: slide.title || 'Thank You',
      fontSize: TYPE_SCALE.display,
      fontFace: F.header,
      color: P.primary,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'closing_message', weight: 'primary' },
    hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
  });

  // Subtitle
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 1,
      y: 3.0,
      w: SLIDE.CONTENT_W - 2,
      h: 0.6,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'closing_subtitle', weight: 'secondary' },
    });
  }

  // Contact info
  if (slide.contact) {
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 2,
      y: 3.8,
      w: 4,
      h: 0.8,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.1,
      } as ShapeProps,
      semantic: { role: 'contact_card', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 2,
      y: 3.8,
      w: 4,
      h: 0.8,
      props: {
        content: slide.contact,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.accent,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'contact_info', weight: 'secondary' },
    });
  }

  // CTA button
  if (slide.cta) {
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 1.5,
      y: 4.0,
      w: 3,
      h: 0.6,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.accent,
        rectRadius: 0.3,
      } as ShapeProps,
      semantic: { role: 'cta_button', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 1.5,
      y: 4.0,
      w: 3,
      h: 0.6,
      props: {
        content: slide.cta,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'cta_text', weight: 'secondary' },
    });
  }

  return elements;
}
