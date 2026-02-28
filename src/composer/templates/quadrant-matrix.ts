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
 * Compose a quadrant matrix layout (2x2 grid).
 *
 * Structure:
 * - Title at top
 * - 2x2 grid with axis labels
 * - Items positioned within quadrants
 */
export function composeQuadrantMatrix(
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

  // Get quadrant data
  const quadrantData = slide.quadrantMatrix || {
    xAxisLabel: 'Impact',
    yAxisLabel: 'Effort',
    quadrants: [
      { label: 'Quick Wins', items: slide.features?.slice(0, 2).map(f => f.title) || ['High impact, Low effort'] },
      { label: 'Major Projects', items: slide.features?.slice(2, 4).map(f => f.title) || ['High impact, High effort'] },
      { label: 'Fill-Ins', items: slide.features?.slice(4, 6).map(f => f.title) || ['Low impact, Low effort'] },
      { label: 'Thankless Tasks', items: slide.features?.slice(6, 8).map(f => f.title) || ['Low impact, High effort'] },
    ],
  };

  const gridX = SLIDE.MARGIN + 0.8;
  const gridY = 1.3;
  const gridW = SLIDE.CONTENT_W - 1.0;
  const gridH = 3.6;
  const cellW = gridW / 2;
  const cellH = gridH / 2;
  const colors = [P.success, P.accent, P.secondary, P.danger];

  // Background grid
  elements.push({
    id: id(),
    type: 'shape',
    x: gridX,
    y: gridY,
    w: gridW,
    h: gridH,
    props: {
      shape: 'RECTANGLE',
      fill: P.cardBg,
      line: { color: P.textMuted, width: 1 },
    } as ShapeProps,
    semantic: { role: 'grid_background', weight: 'decorative' },
  });

  // Vertical center line
  elements.push({
    id: id(),
    type: 'shape',
    x: gridX + cellW - 0.01,
    y: gridY,
    w: 0.02,
    h: gridH,
    props: {
      shape: 'RECTANGLE',
      fill: P.textMuted,
    } as ShapeProps,
    semantic: { role: 'grid_line', weight: 'decorative' },
  });

  // Horizontal center line
  elements.push({
    id: id(),
    type: 'shape',
    x: gridX,
    y: gridY + cellH - 0.01,
    w: gridW,
    h: 0.02,
    props: {
      shape: 'RECTANGLE',
      fill: P.textMuted,
    } as ShapeProps,
    semantic: { role: 'grid_line', weight: 'decorative' },
  });

  // Y-axis label (left side, vertical)
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: gridY + gridH / 2 - 0.25,
    w: 0.7,
    h: 0.5,
    props: {
      content: quadrantData.yAxisLabel || 'Effort',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: P.textMuted,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'secondary' },
  });

  // Y-axis arrows
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN + 0.15,
    y: gridY - 0.1,
    w: 0.4,
    h: 0.3,
    props: {
      content: '↑ High',
      fontSize: 10,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'bottom',
    } as TextProps,
    semantic: { role: 'axis_indicator', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN + 0.15,
    y: gridY + gridH,
    w: 0.4,
    h: 0.3,
    props: {
      content: '↓ Low',
      fontSize: 10,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'axis_indicator', weight: 'decorative' },
  });

  // X-axis label (bottom)
  elements.push({
    id: id(),
    type: 'text',
    x: gridX,
    y: gridY + gridH + 0.25,
    w: gridW,
    h: 0.35,
    props: {
      content: `← Low    ${quadrantData.xAxisLabel || 'Impact'}    High →`,
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: P.textMuted,
      bold: true,
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'secondary' },
  });

  // Quadrants (top-left, top-right, bottom-left, bottom-right)
  const quadrantPositions = [
    { x: gridX, y: gridY }, // Top-left (High Y, Low X)
    { x: gridX + cellW, y: gridY }, // Top-right (High Y, High X)
    { x: gridX, y: gridY + cellH }, // Bottom-left (Low Y, Low X)
    { x: gridX + cellW, y: gridY + cellH }, // Bottom-right (Low Y, High X)
  ];

  quadrantData.quadrants.slice(0, 4).forEach((quad, i) => {
    const pos = quadrantPositions[i];
    const color = colors[i % colors.length];

    // Quadrant label
    elements.push({
      id: id(),
      type: 'shape',
      x: pos.x + 0.1,
      y: pos.y + 0.1,
      w: cellW - 0.2,
      h: 0.35,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: color,
        rectRadius: 0.05,
      } as ShapeProps,
      semantic: { role: 'quadrant_label_bg', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: pos.x + 0.15,
      y: pos.y + 0.1,
      w: cellW - 0.3,
      h: 0.35,
      props: {
        content: quad.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'quadrant_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Items in quadrant
    const items = quad.items || [];
    items.slice(0, 3).forEach((item, j) => {
      elements.push({
        id: id(),
        type: 'text',
        x: pos.x + 0.15,
        y: pos.y + 0.55 + j * 0.35,
        w: cellW - 0.3,
        h: 0.35,
        props: {
          content: `• ${item}`,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.text,
          align: 'left',
          valign: 'middle',
        } as TextProps,
        semantic: {
          role: 'quadrant_item',
          weight: 'tertiary',
          group_id: `quadrant_${i}`,
          group_position: j + 1,
        },
      });
    });
  });

  return elements;
}
