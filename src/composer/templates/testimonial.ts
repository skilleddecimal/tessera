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
 * Compose a testimonial layout.
 *
 * Structure:
 * - Large quote with quotation marks
 * - Attribution with name, title, company
 * - Optional photo placeholder
 * - Star rating (optional)
 */
export function composeTestimonial(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Get testimonial data from slide.quote or construct
  const testimonial = slide.quote || {
    text: slide.body || 'This product transformed our business. Highly recommended!',
    attribution: slide.subtitle || 'John Smith, CEO at TechCorp',
  };

  // Parse attribution into name, title, company
  const attrParts = testimonial.attribution.split(',').map(s => s.trim());
  const name = attrParts[0] || 'Anonymous';
  const titleCompany = attrParts.slice(1).join(', ') || '';

  // Background card
  const cardX = SLIDE.MARGIN + 0.3;
  const cardY = 0.8;
  const cardW = SLIDE.CONTENT_W - 0.6;
  const cardH = 4.0;

  elements.push({
    id: id(),
    type: 'shape',
    x: cardX,
    y: cardY,
    w: cardW,
    h: cardH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.15,
    } as ShapeProps,
    semantic: { role: 'testimonial_card', weight: 'decorative' },
  });

  // Accent bar at left
  elements.push({
    id: id(),
    type: 'shape',
    x: cardX,
    y: cardY,
    w: 0.1,
    h: cardH,
    props: {
      shape: 'RECTANGLE',
      fill: P.accent,
    } as ShapeProps,
    semantic: { role: 'accent_bar', weight: 'decorative' },
  });

  // Opening quote mark
  elements.push({
    id: id(),
    type: 'text',
    x: cardX + 0.4,
    y: cardY + 0.2,
    w: 1,
    h: 1,
    props: {
      content: '"',
      fontSize: 96,
      fontFace: F.header,
      color: P.accent,
      bold: true,
      align: 'left',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'quote_mark', weight: 'decorative' },
  });

  // Quote text
  elements.push({
    id: id(),
    type: 'text',
    x: cardX + 0.6,
    y: cardY + 0.9,
    w: cardW - 1.2,
    h: 2.0,
    props: {
      content: testimonial.text,
      fontSize: TYPE_SCALE.h3,
      fontFace: F.body,
      color: P.text,
      italic: true,
      align: 'left',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'quote_text', weight: 'primary' },
    hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
  });

  // Profile section
  const profileY = cardY + cardH - 1.3;

  // Avatar placeholder (circle)
  elements.push({
    id: id(),
    type: 'shape',
    x: cardX + 0.6,
    y: profileY,
    w: 0.9,
    h: 0.9,
    props: {
      shape: 'OVAL',
      fill: P.primary,
    } as ShapeProps,
    semantic: { role: 'avatar_placeholder', weight: 'decorative' },
  });

  // Avatar initials
  const initials = name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase();
  elements.push({
    id: id(),
    type: 'text',
    x: cardX + 0.6,
    y: profileY,
    w: 0.9,
    h: 0.9,
    props: {
      content: initials,
      fontSize: 24,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'avatar_initials', weight: 'decorative' },
  });

  // Name
  elements.push({
    id: id(),
    type: 'text',
    x: cardX + 1.7,
    y: profileY + 0.1,
    w: cardW - 2.3,
    h: 0.4,
    props: {
      content: name,
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'left',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'author_name', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  // Title/Company
  if (titleCompany) {
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 1.7,
      y: profileY + 0.45,
      w: cardW - 2.3,
      h: 0.35,
      props: {
        content: titleCompany,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'author_title', weight: 'tertiary' },
    });
  }

  // Star rating (if stats present, use first stat value as rating)
  const rating = slide.stats?.[0]?.value ? parseFloat(slide.stats[0].value) : 5;
  const stars = '★'.repeat(Math.min(5, Math.round(rating))) + '☆'.repeat(Math.max(0, 5 - Math.round(rating)));

  elements.push({
    id: id(),
    type: 'text',
    x: cardX + cardW - 2.5,
    y: profileY + 0.25,
    w: 2,
    h: 0.5,
    props: {
      content: stars,
      fontSize: 20,
      fontFace: F.body,
      color: P.warning,
      align: 'right',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'rating', weight: 'tertiary' },
  });

  return elements;
}
