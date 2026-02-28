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
 * Compose a comparison split layout.
 *
 * Structure:
 * - Title at top
 * - Two columns with headers and bullet lists
 * - Visual divider between columns
 */
export function composeComparisonSplit(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // ELEMENT 1: Title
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
      semantic: {
        role: 'slide_title',
        weight: 'primary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 1.0,
        reading_order: 1,
      },
    });
  }

  // ELEMENT 2: Subtitle (optional)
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
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'subtitle',
        weight: 'secondary',
      },
    });
  }

  // Get comparison data
  const comparison = slide.comparison;
  if (!comparison) {
    return elements;
  }

  const contentY = 1.5;
  const contentH = 3.6;
  const split = weightedSplit(0.5, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.LG);

  // Center divider line
  const dividerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  elements.push({
    id: id(),
    type: 'shape',
    x: dividerX - 0.01,
    y: contentY,
    w: 0.02,
    h: contentH,
    props: {
      shape: 'RECTANGLE',
      fill: P.textMuted,
      opacity: 0.3,
    } as ShapeProps,
    semantic: {
      role: 'section_divider',
      weight: 'decorative',
    },
  });

  // LEFT COLUMN
  const leftZone = split.left;

  // Left header background
  elements.push({
    id: id(),
    type: 'shape',
    x: leftZone.x,
    y: contentY,
    w: leftZone.w,
    h: 0.5,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.danger,
      rectRadius: 0.05,
    } as ShapeProps,
    semantic: {
      role: 'container',
      weight: 'decorative',
    },
  });

  // Left header text
  elements.push({
    id: id(),
    type: 'text',
    x: leftZone.x + 0.15,
    y: contentY,
    w: leftZone.w - 0.3,
    h: 0.5,
    props: {
      content: comparison.left.header,
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'column_header',
      weight: 'secondary',
    },
    hierarchy: {
      depth: 1,
      visual_priority: 0.9,
      reading_order: 2,
    },
  });

  // Left items
  const leftItems = comparison.left.items || [];
  const itemH = 0.45;
  for (let i = 0; i < leftItems.length; i++) {
    const itemY = contentY + 0.6 + (i * itemH);
    elements.push({
      id: id(),
      type: 'text',
      x: leftZone.x + 0.2,
      y: itemY,
      w: leftZone.w - 0.4,
      h: itemH,
      props: {
        content: `✗  ${leftItems[i]}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'left_items',
        group_position: i + 1,
      },
    });
  }

  // RIGHT COLUMN
  const rightZone = split.right;

  // Right header background
  elements.push({
    id: id(),
    type: 'shape',
    x: rightZone.x,
    y: contentY,
    w: rightZone.w,
    h: 0.5,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.success,
      rectRadius: 0.05,
    } as ShapeProps,
    semantic: {
      role: 'container',
      weight: 'decorative',
    },
  });

  // Right header text
  elements.push({
    id: id(),
    type: 'text',
    x: rightZone.x + 0.15,
    y: contentY,
    w: rightZone.w - 0.3,
    h: 0.5,
    props: {
      content: comparison.right.header,
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'column_header',
      weight: 'secondary',
    },
    hierarchy: {
      depth: 1,
      visual_priority: 0.9,
      reading_order: 3,
    },
  });

  // Right items
  const rightItems = comparison.right.items || [];
  for (let i = 0; i < rightItems.length; i++) {
    const itemY = contentY + 0.6 + (i * itemH);
    elements.push({
      id: id(),
      type: 'text',
      x: rightZone.x + 0.2,
      y: itemY,
      w: rightZone.w - 0.4,
      h: itemH,
      props: {
        content: `✓  ${rightItems[i]}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'right_items',
        group_position: i + 1,
      },
    });
  }

  return elements;
}
