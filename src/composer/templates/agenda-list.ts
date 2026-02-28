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
 * Compose an agenda list layout.
 */
export function composeAgendaList(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: SLIDE.TITLE_Y,
    w: SLIDE.CONTENT_W,
    h: SLIDE.TITLE_H,
    props: {
      content: slide.title || 'Agenda',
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

  const items = slide.agendaItems || slide.steps?.map(s => ({
    topic: s.title || s.label,
    time: s.description,
  })) || [
    { topic: 'Introduction', time: '5 min' },
    { topic: 'Main Discussion', time: '20 min' },
    { topic: 'Q&A', time: '10 min' },
    { topic: 'Next Steps', time: '5 min' },
  ];

  const listY = 1.3;
  const itemH = 0.7;
  const colors = [P.primary, P.accent, P.secondary, P.success];

  items.slice(0, 6).forEach((item, i) => {
    const itemY = listY + i * itemH;
    const color = colors[i % colors.length];

    // Accent bar
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN,
      y: itemY + 0.1,
      w: 0.08,
      h: itemH - 0.2,
      props: { shape: 'RECTANGLE', fill: color } as ShapeProps,
      semantic: { role: 'accent_bar', weight: 'decorative' },
    });

    // Number
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.25,
      y: itemY,
      w: 0.5,
      h: itemH,
      props: {
        content: String(i + 1).padStart(2, '0'),
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'agenda_number', weight: 'secondary' },
    });

    // Topic
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.9,
      y: itemY,
      w: SLIDE.CONTENT_W - 2.5,
      h: itemH,
      props: {
        content: item.topic,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'agenda_topic', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Time
    if (item.time) {
      elements.push({
        id: id(),
        type: 'text',
        x: SLIDE.MARGIN + SLIDE.CONTENT_W - 1.2,
        y: itemY,
        w: 1.2,
        h: itemH,
        props: {
          content: item.time,
          fontSize: TYPE_SCALE.body_small,
          fontFace: F.body,
          color: P.textMuted,
          align: 'right',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'agenda_time', weight: 'tertiary' },
      });
    }
  });

  return elements;
}
