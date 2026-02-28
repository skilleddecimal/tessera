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
 * Compose a contact information slide.
 */
export function composeContactSlide(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Title
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: SLIDE.TITLE_Y,
    w: SLIDE.CONTENT_W,
    h: SLIDE.TITLE_H,
    props: {
      content: slide.title || 'Get In Touch',
      fontSize: TYPE_SCALE.h1,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'slide_title', weight: 'primary' },
    hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
  });

  const contactInfo = slide.contactDetails || {
    name: meta.brand_tokens?.company_name || 'Company Name',
    email: 'contact@company.com',
    phone: '+1 (555) 123-4567',
    website: 'www.company.com',
    address: '123 Business St, City, Country',
  };

  const cardY = 1.5;
  const cardH = 3.0;
  const cardW = 6;
  const cardX = SLIDE.MARGIN + (SLIDE.CONTENT_W - cardW) / 2;

  // Contact card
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
    semantic: { role: 'contact_card', weight: 'decorative' },
  });

  // Accent bar
  elements.push({
    id: id(),
    type: 'shape',
    x: cardX,
    y: cardY,
    w: 0.1,
    h: cardH,
    props: { shape: 'RECTANGLE', fill: P.accent } as ShapeProps,
    semantic: { role: 'accent_bar', weight: 'decorative' },
  });

  const items = [
    { icon: '👤', label: 'Name', value: contactInfo.name },
    { icon: '✉️', label: 'Email', value: contactInfo.email },
    { icon: '📞', label: 'Phone', value: contactInfo.phone },
    { icon: '🌐', label: 'Website', value: contactInfo.website },
    { icon: '📍', label: 'Address', value: contactInfo.address },
  ].filter(item => item.value);

  const itemH = cardH / items.length;

  items.forEach((item, i) => {
    const itemY = cardY + i * itemH;

    // Icon
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.3,
      y: itemY,
      w: 0.5,
      h: itemH,
      props: {
        content: item.icon,
        fontSize: 20,
        fontFace: F.body,
        color: P.accent,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'contact_icon', weight: 'decorative' },
    });

    // Label
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.9,
      y: itemY,
      w: 1.2,
      h: itemH,
      props: {
        content: item.label,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'contact_label', weight: 'tertiary' },
    });

    // Value
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 2.1,
      y: itemY,
      w: cardW - 2.4,
      h: itemH,
      props: {
        content: item.value,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'contact_value', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });
  });

  return elements;
}
