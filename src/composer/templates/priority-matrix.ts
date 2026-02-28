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
 * Compose a Priority Matrix (Effort vs Impact) layout.
 *
 * Structure:
 * - Title at top
 * - 2x2 grid: Quick Wins, Major Projects, Fill-Ins, Thankless Tasks
 */
export function composePriorityMatrix(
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

  const gridX = SLIDE.MARGIN + 1.0;
  const gridY = 1.5;
  const quadrantW = 3.2;
  const quadrantH = 1.85;

  // Priority quadrant definitions
  const quadrants = [
    {
      label: 'Quick Wins',
      icon: '🎯',
      desc: 'High impact, low effort',
      action: 'Do First',
      color: P.success,
      row: 0, col: 1
    },
    {
      label: 'Major Projects',
      icon: '🏗️',
      desc: 'High impact, high effort',
      action: 'Plan & Schedule',
      color: P.accent,
      row: 0, col: 0
    },
    {
      label: 'Fill-Ins',
      icon: '📋',
      desc: 'Low impact, low effort',
      action: 'Do When Free',
      color: P.warning,
      row: 1, col: 1
    },
    {
      label: 'Time Sinks',
      icon: '⏳',
      desc: 'Low impact, high effort',
      action: 'Avoid or Delegate',
      color: P.danger,
      row: 1, col: 0
    },
  ];

  // Get custom items from quadrantMatrix
  const customItems = slide.quadrantMatrix?.quadrants;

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
        opacity: 0.12,
        rectRadius: 0.1,
      } as ShapeProps,
      semantic: { role: 'quadrant_label_bg', weight: 'decorative' },
    });

    // Border
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX,
      y: cellY,
      w: quadrantW,
      h: quadrantH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: 'FFFFFF',
        opacity: 0,
        rectRadius: 0.1,
        line: { color: quad.color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'quadrant_label_bg', weight: 'decorative' },
    });

    // Icon circle
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX + 0.15,
      y: cellY + 0.15,
      w: 0.55,
      h: 0.55,
      props: {
        shape: 'OVAL',
        fill: quad.color,
      } as ShapeProps,
      semantic: { role: 'icon_container', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 0.15,
      w: 0.55,
      h: 0.55,
      props: {
        content: quad.icon,
        fontSize: 22,
        fontFace: F.body,
        color: 'FFFFFF',
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'icon', weight: 'decorative' },
    });

    // Quadrant label
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.8,
      y: cellY + 0.15,
      w: quadrantW - 0.95,
      h: 0.4,
      props: {
        content: quad.label,
        fontSize: TYPE_SCALE.body,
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
      x: cellX + 0.8,
      y: cellY + 0.5,
      w: quadrantW - 0.95,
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

    // Action badge
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX + 0.15,
      y: cellY + 0.8,
      w: 1.3,
      h: 0.35,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: quad.color,
        rectRadius: 0.17,
      } as ShapeProps,
      semantic: { role: 'badge', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 0.8,
      w: 1.3,
      h: 0.35,
      props: {
        content: quad.action,
        fontSize: 10,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'badge_text', weight: 'secondary' },
    });

    // Custom items
    const items = customItems?.[i]?.items || [];
    items.slice(0, 3).forEach((item, j) => {
      elements.push({
        id: id(),
        type: 'text',
        x: cellX + 0.15,
        y: cellY + 1.2 + j * 0.22,
        w: quadrantW - 0.3,
        h: 0.22,
        props: {
          content: `• ${item}`,
          fontSize: 10,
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
  // Y-axis: Impact
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN - 0.1,
    y: gridY + quadrantH,
    w: 0.9,
    h: 0.5,
    props: {
      content: 'Impact',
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
    x: SLIDE.MARGIN + 0.1,
    y: gridY + quadrantH / 2 - 0.15,
    w: 0.7,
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
    x: SLIDE.MARGIN + 0.1,
    y: gridY + quadrantH + GAP.SM + quadrantH / 2 - 0.15,
    w: 0.7,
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

  // X-axis: Effort
  elements.push({
    id: id(),
    type: 'text',
    x: gridX + quadrantW,
    y: gridY + 2 * quadrantH + 2 * GAP.SM,
    w: 1.0,
    h: 0.4,
    props: {
      content: 'Effort',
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
    x: gridX + quadrantW / 2 - 0.35,
    y: gridY + 2 * quadrantH + GAP.SM + 0.05,
    w: 0.7,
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
    x: gridX + quadrantW + GAP.SM + quadrantW / 2 - 0.35,
    y: gridY + 2 * quadrantH + GAP.SM + 0.05,
    w: 0.7,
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

  return elements;
}
