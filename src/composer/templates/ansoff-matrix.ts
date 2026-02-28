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
 * Compose an Ansoff Matrix (Product-Market Growth Matrix) layout.
 *
 * Structure:
 * - Title at top
 * - 2x2 grid: Market Penetration, Market Development, Product Development, Diversification
 */
export function composeAnsoffMatrix(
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

  const gridX = SLIDE.MARGIN + 1.2;
  const gridY = 1.6;
  const quadrantW = 3.0;
  const quadrantH = 1.8;

  // Ansoff quadrant definitions
  const quadrants = [
    {
      label: 'Market Penetration',
      icon: '📈',
      desc: 'Existing products, existing markets',
      risk: 'Low Risk',
      strategies: ['Increase market share', 'Customer retention', 'Competitive pricing'],
      color: P.success,
      row: 0, col: 0
    },
    {
      label: 'Product Development',
      icon: '🔬',
      desc: 'New products, existing markets',
      risk: 'Medium Risk',
      strategies: ['R&D investment', 'Product innovation', 'Line extensions'],
      color: P.warning,
      row: 0, col: 1
    },
    {
      label: 'Market Development',
      icon: '🌍',
      desc: 'Existing products, new markets',
      risk: 'Medium Risk',
      strategies: ['Geographic expansion', 'New segments', 'New channels'],
      color: P.accent,
      row: 1, col: 0
    },
    {
      label: 'Diversification',
      icon: '🚀',
      desc: 'New products, new markets',
      risk: 'High Risk',
      strategies: ['Related diversification', 'Unrelated diversification', 'Acquisitions'],
      color: P.danger,
      row: 1, col: 1
    },
  ];

  // Get custom items from quadrantMatrix
  const customItems = slide.quadrantMatrix?.quadrants;

  quadrants.forEach((quad, i) => {
    const cellX = gridX + quad.col * (quadrantW + GAP.MD);
    const cellY = gridY + quad.row * (quadrantH + GAP.MD);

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
        fill: P.cardBg,
        rectRadius: 0.1,
        line: { color: quad.color, width: 3 },
      } as ShapeProps,
      semantic: { role: 'quadrant_label_bg', weight: 'decorative' },
    });

    // Color accent bar
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX,
      y: cellY,
      w: quadrantW,
      h: 0.1,
      props: {
        shape: 'RECTANGLE',
        fill: quad.color,
      } as ShapeProps,
      semantic: { role: 'accent_bar', weight: 'decorative' },
    });

    // Icon and label row
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.1,
      y: cellY + 0.15,
      w: 0.5,
      h: 0.5,
      props: {
        content: quad.icon,
        fontSize: 24,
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
      x: cellX + 0.6,
      y: cellY + 0.15,
      w: quadrantW - 0.75,
      h: 0.4,
      props: {
        content: quad.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'quadrant_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Risk badge
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX + quadrantW - 1.1,
      y: cellY + 0.55,
      w: 1.0,
      h: 0.3,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: quad.color,
        opacity: 0.2,
        rectRadius: 0.15,
      } as ShapeProps,
      semantic: { role: 'badge', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: cellX + quadrantW - 1.1,
      y: cellY + 0.55,
      w: 1.0,
      h: 0.3,
      props: {
        content: quad.risk,
        fontSize: 9,
        fontFace: F.body,
        color: quad.color,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'badge_text', weight: 'tertiary' },
    });

    // Description
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 0.55,
      w: quadrantW - 1.4,
      h: 0.3,
      props: {
        content: quad.desc,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'supporting_text', weight: 'tertiary' },
    });

    // Strategies or custom items
    const items = customItems?.[i]?.items || quad.strategies;
    items.slice(0, 3).forEach((item, j) => {
      elements.push({
        id: id(),
        type: 'text',
        x: cellX + 0.15,
        y: cellY + 0.9 + j * 0.28,
        w: quadrantW - 0.3,
        h: 0.28,
        props: {
          content: `• ${item}`,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.text,
          align: 'left',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'quadrant_item', weight: 'tertiary' },
      });
    });
  });

  // Axis labels
  // Y-axis: Markets
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: gridY + quadrantH,
    w: 1.0,
    h: 0.5,
    props: {
      content: 'Markets',
      fontSize: TYPE_SCALE.body,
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
    x: SLIDE.MARGIN + 0.2,
    y: gridY + quadrantH / 2 - 0.15,
    w: 0.8,
    h: 0.3,
    props: {
      content: 'Existing',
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
    x: SLIDE.MARGIN + 0.2,
    y: gridY + quadrantH + GAP.MD + quadrantH / 2 - 0.15,
    w: 0.8,
    h: 0.3,
    props: {
      content: 'New',
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'tertiary' },
  });

  // X-axis: Products
  elements.push({
    id: id(),
    type: 'text',
    x: gridX + quadrantW,
    y: gridY - 0.5,
    w: 1.5,
    h: 0.4,
    props: {
      content: 'Products',
      fontSize: TYPE_SCALE.body,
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
    x: gridX + quadrantW / 2 - 0.4,
    y: gridY - 0.3,
    w: 0.8,
    h: 0.3,
    props: {
      content: 'Existing',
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
    x: gridX + quadrantW + GAP.MD + quadrantW / 2 - 0.4,
    y: gridY - 0.3,
    w: 0.8,
    h: 0.3,
    props: {
      content: 'New',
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
