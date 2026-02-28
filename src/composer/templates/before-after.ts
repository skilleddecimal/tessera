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
 * Compose a before/after comparison layout.
 *
 * Structure:
 * - Title at top
 * - Two columns: Before (muted) and After (vibrant)
 * - Arrow or transformation indicator between them
 */
export function composeBeforeAfter(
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

  // Get before/after data
  const beforeData = slide.comparison?.left || {
    header: 'Before',
    items: slide.features?.slice(0, 3).map(f => f.title) || ['Old process', 'Manual work', 'Errors'],
  };
  const afterData = slide.comparison?.right || {
    header: 'After',
    items: slide.features?.slice(3, 6).map(f => f.title) || ['New process', 'Automated', 'Accurate'],
  };

  const contentY = 1.3;
  const contentH = 3.6;
  const split = weightedSplit(0.45, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.XL);

  // BEFORE section
  const beforeZone = split.left;

  // Before card background (muted/grey)
  elements.push({
    id: id(),
    type: 'shape',
    x: beforeZone.x,
    y: contentY,
    w: beforeZone.w,
    h: contentH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.1,
      line: { color: P.textMuted, width: 2, dashType: 'dash' },
    } as ShapeProps,
    semantic: { role: 'before_container', weight: 'decorative' },
  });

  // Before header
  elements.push({
    id: id(),
    type: 'text',
    x: beforeZone.x + 0.15,
    y: contentY + 0.15,
    w: beforeZone.w - 0.3,
    h: 0.5,
    props: {
      content: `⏮  ${beforeData.header}`,
      fontSize: TYPE_SCALE.h3,
      fontFace: F.header,
      color: P.textMuted,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'section_header', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.8, reading_order: 2 },
  });

  // Before items
  const beforeItems = beforeData.items || [];
  const itemH = 0.55;
  beforeItems.slice(0, 5).forEach((item, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: beforeZone.x + 0.25,
      y: contentY + 0.8 + i * itemH,
      w: beforeZone.w - 0.5,
      h: itemH,
      props: {
        content: `✗  ${item}`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'before',
        group_position: i + 1,
      },
    });
  });

  // ARROW in middle
  const arrowX = beforeZone.x + beforeZone.w + (GAP.XL - 0.8) / 2;
  const arrowY = contentY + contentH / 2 - 0.4;

  elements.push({
    id: id(),
    type: 'shape',
    x: arrowX,
    y: arrowY,
    w: 0.8,
    h: 0.8,
    props: {
      shape: 'OVAL',
      fill: P.accent,
    } as ShapeProps,
    semantic: { role: 'transformation_indicator', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: arrowX,
    y: arrowY,
    w: 0.8,
    h: 0.8,
    props: {
      content: '→',
      fontSize: 28,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'arrow_icon', weight: 'decorative' },
  });

  // AFTER section
  const afterZone = split.right;

  // After card background (vibrant)
  elements.push({
    id: id(),
    type: 'shape',
    x: afterZone.x,
    y: contentY,
    w: afterZone.w,
    h: contentH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.1,
      line: { color: P.success, width: 3 },
    } as ShapeProps,
    semantic: { role: 'after_container', weight: 'decorative' },
  });

  // After header
  elements.push({
    id: id(),
    type: 'text',
    x: afterZone.x + 0.15,
    y: contentY + 0.15,
    w: afterZone.w - 0.3,
    h: 0.5,
    props: {
      content: `${afterData.header}  ⏭`,
      fontSize: TYPE_SCALE.h3,
      fontFace: F.header,
      color: P.success,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'section_header', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 3 },
  });

  // After items
  const afterItems = afterData.items || [];
  afterItems.slice(0, 5).forEach((item, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: afterZone.x + 0.25,
      y: contentY + 0.8 + i * itemH,
      w: afterZone.w - 0.5,
      h: itemH,
      props: {
        content: `✓  ${item}`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'after',
        group_position: i + 1,
      },
    });
  });

  return elements;
}
