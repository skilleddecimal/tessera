import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  ShapeProps,
  TextProps,
} from '../../types/index.js';
import { SLIDE } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { BORDER_RADIUS } from '../../design-system/brand-tokens.js';
import { centerHorizontal } from '../algorithms/centering.js';

/**
 * Compose a closing slide layout.
 *
 * Structure:
 * - Main title/question (centered, large)
 * - Subtitle/value proposition (centered, medium)
 * - CTA button (centered, accent color)
 * - Contact info (bottom, muted)
 * - Bottom accent line
 */
export function composeClosingSlide(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F, brand_tokens: B } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  const contentW = SLIDE.CONTENT_W;
  const startX = SLIDE.MARGIN;

  // Closing slides use dark backgrounds - always white text
  const titleColor = 'FFFFFF';
  const subtitleColor = 'E2E8F0';
  const contactColor = 'CBD5E0';

  // ELEMENT 1: Main title (question or closing statement)
  const titleContent = slide.title || 'Ready to Get Started?';
  const titleW = 8.0;
  elements.push({
    id: id(),
    type: 'text',
    x: centerHorizontal(titleW, startX, contentW),
    y: 1.2,
    w: titleW,
    h: 1.0,
    props: {
      content: titleContent,
      fontSize: TYPE_SCALE.h1,
      fontFace: F.header,
      color: titleColor,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'slide_title',
      weight: 'primary',
    },
    hierarchy: {
      depth: 0,
      visual_priority: 1.0,
      reading_order: 1,
    },
  });

  // ELEMENT 2: Subtitle/value prop
  if (slide.subtitle) {
    const subtitleW = 7.0;
    elements.push({
      id: id(),
      type: 'text',
      x: centerHorizontal(subtitleW, startX, contentW),
      y: 2.3,
      w: subtitleW,
      h: 0.5,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: subtitleColor,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'subtitle',
        weight: 'secondary',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.7,
        reading_order: 2,
      },
    });
  }

  // ELEMENT 3: CTA Button background
  // CTA text must be max 6 words - truncate if longer
  let ctaText = (typeof slide.cta === 'string' ? slide.cta : null)
    || (typeof slide.body === 'string' ? slide.body : null)
    || 'Get Started';
  const ctaWords = ctaText.split(/\s+/);
  if (ctaWords.length > 6) {
    // Use first 3-4 words as button, rest as additional subtitle above
    ctaText = ctaWords.slice(0, 4).join(' ') + ' →';
    // Add overflow text as a secondary subtitle if not already shown
    const overflowText = ctaWords.slice(4).join(' ');
    if (overflowText && !slide.subtitle) {
      const subtitleW = 7.0;
      elements.push({
        id: id(),
        type: 'text',
        x: centerHorizontal(subtitleW, startX, contentW),
        y: 2.3,
        w: subtitleW,
        h: 0.5,
        props: {
          content: overflowText,
          fontSize: TYPE_SCALE.body,
          fontFace: F.body,
          color: subtitleColor,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: {
          role: 'body_text',
          weight: 'secondary',
        },
      });
    }
  }
  const estimatedTextWidth = ctaText.length * 0.12; // Rough estimate: ~0.12" per character at body size
  const ctaW = Math.min(5.5, Math.max(3.0, estimatedTextWidth + 0.8)); // Add padding
  const ctaH = 0.6;
  const ctaX = centerHorizontal(ctaW, startX, contentW);
  const ctaY = 3.3;
  const borderRadius = BORDER_RADIUS[B.border_radius];

  elements.push({
    id: id(),
    type: 'shape',
    x: ctaX,
    y: ctaY,
    w: ctaW,
    h: ctaH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.accent,
      rectRadius: borderRadius,
    } as ShapeProps,
    semantic: {
      role: 'cta_button',
      weight: 'primary',
      emotion: 'positive',
    },
  });

  // ELEMENT 4: CTA Button text
  elements.push({
    id: id(),
    type: 'text',
    x: ctaX,
    y: ctaY,
    w: ctaW,
    h: ctaH,
    props: {
      content: ctaText,
      fontSize: TYPE_SCALE.body,
      fontFace: F.body,
      color: 'FFFFFF', // White text on accent button
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'cta_button',
      weight: 'primary',
    },
    hierarchy: {
      depth: 1,
      visual_priority: 0.9,
      reading_order: 3,
    },
  });

  // ELEMENT 5: Contact info (if available from contact field, features or cards)
  let contactInfo = '';
  if (slide.contact) {
    contactInfo = slide.contact;
  } else if (slide.features && slide.features.length > 0) {
    contactInfo = slide.features.map(f => f.title).join('  •  ');
  } else if (slide.cards && slide.cards.length > 0) {
    contactInfo = slide.cards.map(c => c.title).join('  •  ');
  }

  if (contactInfo) {
    const contactW = 8.0;
    elements.push({
      id: id(),
      type: 'text',
      x: centerHorizontal(contactW, startX, contentW),
      y: 4.5,
      w: contactW,
      h: 0.4,
      props: {
        content: contactInfo,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: contactColor,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'body_text',
        weight: 'tertiary',
      },
    });
  }

  // ELEMENT 6: Bottom accent line
  elements.push({
    id: id(),
    type: 'shape',
    x: 0,
    y: SLIDE.H - 0.06,
    w: SLIDE.W,
    h: 0.06,
    props: {
      shape: 'RECTANGLE',
      fill: P.accent,
      opacity: 0.6,
    } as ShapeProps,
    semantic: {
      role: 'decorative',
      weight: 'decorative',
    },
  });

  return elements;
}
