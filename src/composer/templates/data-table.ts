import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { gridLayout } from '../algorithms/grid-layout.js';

/**
 * Compose a data table layout.
 *
 * Structure:
 * - Title at top
 * - Table with headers and data rows
 * - Alternating row colors
 */
export function composeDataTable(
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
        align: 'left',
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

  // Build table data from features or cards
  // Features: title = column 1, body = column 2
  // Or use stats: value = column 1, label = column 2
  const tableData: { col1: string; col2: string; col3?: string }[] = [];

  if (slide.stats && slide.stats.length > 0) {
    tableData.push(
      ...slide.stats.map(s => ({ col1: s.label, col2: s.value }))
    );
  } else if (slide.features && slide.features.length > 0) {
    tableData.push(
      ...slide.features.map(f => ({ col1: f.title, col2: f.body }))
    );
  } else if (slide.cards && slide.cards.length > 0) {
    tableData.push(
      ...slide.cards.map(c => ({ col1: c.title, col2: c.body }))
    );
  }

  const rowCount = Math.min(tableData.length, 6);
  if (rowCount === 0) {
    return elements;
  }

  // Table dimensions
  const tableX = SLIDE.MARGIN;
  const tableY = 1.3;
  const tableW = SLIDE.CONTENT_W;
  const headerH = 0.5;
  const rowH = 0.55;
  const tableH = headerH + (rowCount * rowH);

  // Column widths (40% / 60% split)
  const col1W = tableW * 0.35;
  const col2W = tableW * 0.65;

  // Header row background
  elements.push({
    id: id(),
    type: 'shape',
    x: tableX,
    y: tableY,
    w: tableW,
    h: headerH,
    props: {
      shape: 'RECTANGLE',
      fill: P.primary,
    } as ShapeProps,
    semantic: {
      role: 'table_header_bg',
      weight: 'structural',
    },
  });

  // Header text - Column 1
  const col1TextW = Math.max(0.3, col1W - 0.2);
  const col2TextW = Math.max(0.3, col2W - 0.3);
  elements.push({
    id: id(),
    type: 'text',
    x: tableX + 0.15,
    y: tableY,
    w: col1TextW,
    h: headerH,
    props: {
      content: 'Item',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'left',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'table_header',
      weight: 'secondary',
    },
  });

  // Header text - Column 2
  elements.push({
    id: id(),
    type: 'text',
    x: tableX + col1W + 0.15,
    y: tableY,
    w: col2TextW,
    h: headerH,
    props: {
      content: 'Details',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'left',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'table_header',
      weight: 'secondary',
    },
  });

  // Data rows
  for (let i = 0; i < rowCount; i++) {
    const data = tableData[i];
    const rowY = tableY + headerH + (i * rowH);
    const isAltRow = i % 2 === 1;

    // Row background (alternating)
    elements.push({
      id: id(),
      type: 'shape',
      x: tableX,
      y: rowY,
      w: tableW,
      h: rowH,
      props: {
        shape: 'RECTANGLE',
        fill: isAltRow ? P.cardBg : P.background,
      } as ShapeProps,
      semantic: {
        role: 'table_row_bg',
        weight: 'decorative',
      },
    });

    // Column 1 cell
    elements.push({
      id: id(),
      type: 'text',
      x: tableX + 0.15,
      y: rowY,
      w: col1TextW,
      h: rowH,
      props: {
        content: data.col1,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'table_cell',
        weight: 'secondary',
        group_id: 'table_data',
        group_position: i + 1,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: (i * 2) + 3,
      },
    });

    // Column 2 cell
    elements.push({
      id: id(),
      type: 'text',
      x: tableX + col1W + 0.15,
      y: rowY,
      w: col2TextW,
      h: rowH,
      props: {
        content: data.col2,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'table_cell',
        weight: 'tertiary',
        group_id: 'table_data',
        group_position: i + 1,
      },
    });
  }

  // Table border
  elements.push({
    id: id(),
    type: 'shape',
    x: tableX,
    y: tableY,
    w: tableW,
    h: tableH,
    props: {
      shape: 'RECTANGLE',
      fill: undefined,
      opacity: 0,
      line: {
        color: P.textMuted,
        width: 1,
      },
    } as ShapeProps,
    semantic: {
      role: 'table_border',
      weight: 'decorative',
    },
  });

  return elements;
}
