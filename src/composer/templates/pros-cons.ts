import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { weightedSplit } from '../algorithms/weighted-split.js';

/**
 * Compose a pros/cons comparison layout.
 *
 * Structure:
 * - Title at top
 * - Two columns: Pros (green) and Cons (red)
 * - Thumbs up/down icons with checkmarks/X marks
 */
export function composeProsCons(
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

  // Get pros/cons data from comparison or construct from features
  const prosItems = slide.comparison?.right?.items ||
    slide.features?.slice(0, 4).map(f => f.title) ||
    ['Pro item 1', 'Pro item 2', 'Pro item 3'];
  const consItems = slide.comparison?.left?.items ||
    slide.features?.slice(4, 8).map(f => f.title) ||
    ['Con item 1', 'Con item 2', 'Con item 3'];

  const contentY = 1.3;
  const contentH = 3.8;
  const split = weightedSplit(0.5, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.LG);
  const headerH = 0.6;

  // PROS COLUMN (Left - but green for positive)
  const prosZone = split.left;

  // Pros header icon (thumbs up)
  elements.push({
    id: id(),
    type: 'shape',
    x: prosZone.x,
    y: contentY,
    w: prosZone.w,
    h: headerH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.success,
      rectRadius: 0.08,
    } as ShapeProps,
    semantic: { role: 'container', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: prosZone.x + 0.1,
    y: contentY,
    w: prosZone.w - 0.2,
    h: headerH,
    props: {
      content: '👍  PROS',
      fontSize: TYPE_SCALE.h3,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'column_header', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  // Pros items
  const itemH = 0.5;
  prosItems.forEach((item, i) => {
    const itemY = contentY + headerH + GAP.SM + i * itemH;

    // Checkmark background
    elements.push({
      id: id(),
      type: 'shape',
      x: prosZone.x + 0.1,
      y: itemY + 0.08,
      w: 0.3,
      h: 0.3,
      props: {
        shape: 'OVAL',
        fill: P.success,
      } as ShapeProps,
      semantic: { role: 'icon_container', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: prosZone.x + 0.1,
      y: itemY + 0.08,
      w: 0.3,
      h: 0.3,
      props: {
        content: '✓',
        fontSize: 14,
        fontFace: F.body,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'icon', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: prosZone.x + 0.5,
      y: itemY,
      w: prosZone.w - 0.6,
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
        weight: 'tertiary',
        group_id: 'pros',
        group_position: i + 1,
      },
    });
  });

  // CONS COLUMN (Right - red for negative)
  const consZone = split.right;

  // Cons header
  elements.push({
    id: id(),
    type: 'shape',
    x: consZone.x,
    y: contentY,
    w: consZone.w,
    h: headerH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.danger,
      rectRadius: 0.08,
    } as ShapeProps,
    semantic: { role: 'container', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: consZone.x + 0.1,
    y: contentY,
    w: consZone.w - 0.2,
    h: headerH,
    props: {
      content: '👎  CONS',
      fontSize: TYPE_SCALE.h3,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'column_header', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 3 },
  });

  // Cons items
  consItems.forEach((item, i) => {
    const itemY = contentY + headerH + GAP.SM + i * itemH;

    // X mark background
    elements.push({
      id: id(),
      type: 'shape',
      x: consZone.x + 0.1,
      y: itemY + 0.08,
      w: 0.3,
      h: 0.3,
      props: {
        shape: 'OVAL',
        fill: P.danger,
      } as ShapeProps,
      semantic: { role: 'icon_container', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: consZone.x + 0.1,
      y: itemY + 0.08,
      w: 0.3,
      h: 0.3,
      props: {
        content: '✗',
        fontSize: 14,
        fontFace: F.body,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'icon', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: consZone.x + 0.5,
      y: itemY,
      w: consZone.w - 0.6,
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
        weight: 'tertiary',
        group_id: 'cons',
        group_position: i + 1,
      },
    });
  });

  return elements;
}
