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
 * Compose a numbered list layout.
 */
export function composeNumberedList(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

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

  const items = slide.steps?.map(s => s.title || s.label) ||
    slide.features?.map(f => f.title) || [
      'First step',
      'Second step',
      'Third step',
    ];

  const listY = 1.2;
  const itemH = 0.6;
  const numberSize = 0.4;

  items.slice(0, 8).forEach((item, i) => {
    const itemY = listY + i * itemH;

    // Number circle
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN,
      y: itemY + (itemH - numberSize) / 2,
      w: numberSize,
      h: numberSize,
      props: {
        shape: 'OVAL',
        fill: P.accent,
      } as ShapeProps,
      semantic: { role: 'number_bg', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: itemY + (itemH - numberSize) / 2,
      w: numberSize,
      h: numberSize,
      props: {
        content: String(i + 1),
        fontSize: 14,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'step_number', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.6,
      y: itemY,
      w: SLIDE.CONTENT_W - 0.6,
      h: itemH,
      props: {
        content: item || '',
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'list_item', weight: 'secondary', group_id: 'numbered_list', group_position: i + 1 },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });
  });

  return elements;
}
