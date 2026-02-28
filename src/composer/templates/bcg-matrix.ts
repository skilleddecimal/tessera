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
 * Compose a BCG Matrix (Growth-Share Matrix) layout.
 *
 * Structure:
 * - Title at top
 * - 2x2 grid: Stars (high growth, high share), Question Marks (high growth, low share),
 *   Cash Cows (low growth, high share), Dogs (low growth, low share)
 */
export function composeBcgMatrix(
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
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  const gridX = SLIDE.MARGIN + 0.8;
  const gridY = 1.4;
  const quadrantW = 3.2;
  const quadrantH = 1.9;

  // BCG quadrant definitions
  const quadrants = [
    {
      label: 'Stars',
      icon: '⭐',
      desc: 'High growth, high share',
      strategy: 'Invest to maintain leadership',
      color: P.success,
      row: 0, col: 1
    },
    {
      label: 'Question Marks',
      icon: '❓',
      desc: 'High growth, low share',
      strategy: 'Invest or divest',
      color: P.warning,
      row: 0, col: 0
    },
    {
      label: 'Cash Cows',
      icon: '🐄',
      desc: 'Low growth, high share',
      strategy: 'Harvest for cash',
      color: P.primary,
      row: 1, col: 1
    },
    {
      label: 'Dogs',
      icon: '🐕',
      desc: 'Low growth, low share',
      strategy: 'Divest or reposition',
      color: P.danger,
      row: 1, col: 0
    },
  ];

  // Get custom items from quadrantMatrix or features
  const customItems = slide.quadrantMatrix?.quadrants || slide.features?.map((f, i) => ({
    label: f.title,
    items: f.body ? [f.body] : [],
  }));

  quadrants.forEach((quad, i) => {
    const cellX = gridX + quad.col * (quadrantW + GAP.SM);
    const cellY = gridY + quad.row * (quadrantH + GAP.SM);

    // Quadrant background
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX,
      y: cellY,
      w: quadrantW,
      h: quadrantH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: quad.color,
        opacity: 0.15,
        rectRadius: 0.1,
        line: { color: quad.color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'quadrant_label_bg', weight: 'decorative' },
    });

    // Icon
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 0.15,
      w: 0.6,
      h: 0.6,
      props: {
        content: quad.icon,
        fontSize: 28,
        fontFace: F.body,
        color: quad.color,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'icon', weight: 'decorative' },
    });

    // Quadrant label
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.75,
      y: cellY + 0.15,
      w: quadrantW - 0.9,
      h: 0.45,
      props: {
        content: quad.label,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: quad.color,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'quadrant_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Description
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 0.65,
      w: quadrantW - 0.3,
      h: 0.35,
      props: {
        content: quad.desc,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'supporting_text', weight: 'tertiary' },
    });

    // Strategy
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 1.0,
      w: quadrantW - 0.3,
      h: 0.35,
      props: {
        content: `Strategy: ${quad.strategy}`,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: quad.color,
        italic: true,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'supporting_text', weight: 'tertiary' },
    });

    // Custom items if provided
    const customQuad = customItems?.[i];
    if (customQuad?.items && customQuad.items.length > 0) {
      elements.push({
        id: id(),
        type: 'text',
        x: cellX + 0.15,
        y: cellY + 1.35,
        w: quadrantW - 0.3,
        h: quadrantH - 1.5,
        props: {
          content: customQuad.items.slice(0, 2).join(', '),
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.text,
          bold: true,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'quadrant_item', weight: 'secondary' },
      });
    }
  });

  // Axis labels
  // Y-axis: Market Growth Rate
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN - 0.2,
    y: gridY + quadrantH,
    w: 0.9,
    h: 0.5,
    props: {
      content: 'Market Growth',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'secondary' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN + 0.05,
    y: gridY + 0.3,
    w: 0.5,
    h: 0.3,
    props: {
      content: 'High',
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'tertiary' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN + 0.05,
    y: gridY + quadrantH + quadrantH / 2 + 0.3,
    w: 0.5,
    h: 0.3,
    props: {
      content: 'Low',
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'tertiary' },
  });

  // X-axis: Relative Market Share
  elements.push({
    id: id(),
    type: 'text',
    x: gridX + quadrantW,
    y: gridY + 2 * quadrantH + GAP.SM + 0.15,
    w: 2.0,
    h: 0.4,
    props: {
      content: 'Relative Market Share',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'secondary' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: gridX + quadrantW / 2 - 0.25,
    y: gridY + 2 * quadrantH + GAP.SM + 0.05,
    w: 0.5,
    h: 0.3,
    props: {
      content: 'Low',
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'tertiary' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: gridX + quadrantW + GAP.SM + quadrantW / 2 - 0.25,
    y: gridY + 2 * quadrantH + GAP.SM + 0.05,
    w: 0.5,
    h: 0.3,
    props: {
      content: 'High',
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'tertiary' },
  });

  return elements;
}
