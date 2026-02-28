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
 * Compose a simple bullet list layout.
 *
 * Structure:
 * - Title at top
 * - Clean bullet points
 * - Optional subtitle
 */
export function composeBulletList(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Title
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.TITLE_Y,
      w: SLIDE.CONTENT_W,
      h: SLIDE.TITLE_H,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.h1,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  // Subtitle
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.SUBTITLE_Y,
      w: SLIDE.CONTENT_W,
      h: 0.4,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'subtitle', weight: 'secondary' },
    });
  }

  // Get bullet items
  const items = slide.bulletItems || slide.features?.map(f => f.title) ||
    slide.steps?.map(s => s.title || s.label) ||
    slide.body?.split('\n').filter(Boolean) || [
      'First key point',
      'Second key point',
      'Third key point',
      'Fourth key point',
    ];

  const listY = slide.subtitle ? 1.5 : 1.2;
  const itemH = 0.55;
  const bulletSize = 0.12;
  const listX = SLIDE.MARGIN + 0.3;

  items.slice(0, 8).forEach((item, i) => {
    const itemY = listY + i * itemH;

    // Bullet point
    elements.push({
      id: id(),
      type: 'shape',
      x: listX,
      y: itemY + (itemH - bulletSize) / 2,
      w: bulletSize,
      h: bulletSize,
      props: {
        shape: 'OVAL',
        fill: P.accent,
      } as ShapeProps,
      semantic: { role: 'bullet', weight: 'decorative' },
    });

    // Item text
    elements.push({
      id: id(),
      type: 'text',
      x: listX + 0.35,
      y: itemY,
      w: SLIDE.CONTENT_W - 0.65,
      h: itemH,
      props: {
        content: item,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'secondary',
        group_id: 'bullet_list',
        group_position: i + 1,
      },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });
  });

  return elements;
}
