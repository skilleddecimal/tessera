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
 * Compose a 2-circle Venn diagram layout.
 *
 * Structure:
 * - Title at top
 * - Two overlapping circles
 * - Labels for each circle and the intersection
 */
export function composeVenn2Circle(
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

  // Get Venn data from slide.venn or construct from comparison
  const vennData = slide.venn || {
    left: {
      label: slide.comparison?.left?.header || 'Group A',
      items: slide.comparison?.left?.items || ['Unique to A'],
    },
    right: {
      label: slide.comparison?.right?.header || 'Group B',
      items: slide.comparison?.right?.items || ['Unique to B'],
    },
    intersection: {
      label: 'Both',
      items: ['Shared trait'],
    },
  };

  const centerY = 2.8;
  const circleRadius = 1.4;
  const overlap = 0.8; // How much circles overlap
  const leftCenterX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - overlap / 2;
  const rightCenterX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2 + overlap / 2;

  // Left circle
  elements.push({
    id: id(),
    type: 'shape',
    x: leftCenterX - circleRadius,
    y: centerY - circleRadius,
    w: circleRadius * 2,
    h: circleRadius * 2,
    props: {
      shape: 'OVAL',
      fill: P.primary,
      opacity: 0.3,
      line: { color: P.primary, width: 3 },
    } as ShapeProps,
    semantic: { role: 'diagram_shape', weight: 'secondary' },
  });

  // Right circle
  elements.push({
    id: id(),
    type: 'shape',
    x: rightCenterX - circleRadius,
    y: centerY - circleRadius,
    w: circleRadius * 2,
    h: circleRadius * 2,
    props: {
      shape: 'OVAL',
      fill: P.accent,
      opacity: 0.3,
      line: { color: P.accent, width: 3 },
    } as ShapeProps,
    semantic: { role: 'diagram_shape', weight: 'secondary' },
  });

  // Left label (outside the overlap area)
  const leftLabelX = leftCenterX - circleRadius + 0.2;
  elements.push({
    id: id(),
    type: 'text',
    x: leftLabelX,
    y: centerY - 0.8,
    w: circleRadius - overlap / 2,
    h: 0.4,
    props: {
      content: vennData.left.label,
      fontSize: TYPE_SCALE.h3,
      fontFace: F.header,
      color: P.primary,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'region_label', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  // Left items
  const leftItems = vennData.left.items || [];
  leftItems.slice(0, 3).forEach((item, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: leftLabelX,
      y: centerY - 0.3 + i * 0.35,
      w: circleRadius - overlap / 2,
      h: 0.35,
      props: {
        content: `• ${item}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'left_venn',
        group_position: i + 1,
      },
    });
  });

  // Right label
  const rightLabelX = rightCenterX + overlap / 2 - 0.2;
  elements.push({
    id: id(),
    type: 'text',
    x: rightLabelX,
    y: centerY - 0.8,
    w: circleRadius - overlap / 2,
    h: 0.4,
    props: {
      content: vennData.right.label,
      fontSize: TYPE_SCALE.h3,
      fontFace: F.header,
      color: P.accent,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'region_label', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 4 },
  });

  // Right items
  const rightItems = vennData.right.items || [];
  rightItems.slice(0, 3).forEach((item, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: rightLabelX,
      y: centerY - 0.3 + i * 0.35,
      w: circleRadius - overlap / 2,
      h: 0.35,
      props: {
        content: `• ${item}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'right',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'right_venn',
        group_position: i + 1,
      },
    });
  });

  // Intersection label (center)
  const intersectionCenterX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  elements.push({
    id: id(),
    type: 'text',
    x: intersectionCenterX - 0.8,
    y: centerY - 0.5,
    w: 1.6,
    h: 0.4,
    props: {
      content: vennData.intersection?.label || 'Both',
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'region_label', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.95, reading_order: 3 },
  });

  // Intersection items
  const intersectionItems = vennData.intersection?.items || [];
  intersectionItems.slice(0, 2).forEach((item, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: intersectionCenterX - 0.8,
      y: centerY + i * 0.35,
      w: 1.6,
      h: 0.35,
      props: {
        content: `• ${item}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'intersection_venn',
        group_position: i + 1,
      },
    });
  });

  return elements;
}
