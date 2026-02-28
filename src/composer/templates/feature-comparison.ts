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
 * Compose a feature comparison table layout.
 *
 * Structure:
 * - Title at top
 * - Table with features as rows
 * - Products/options as columns
 * - Checkmarks/X marks for feature availability
 */
export function composeFeatureComparison(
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

  // Get comparison data
  const compData = slide.featureComparison || {
    products: slide.cards?.map(c => c.title) || ['Basic', 'Pro', 'Enterprise'],
    features: slide.features?.map(f => ({
      name: f.title,
      availability: [true, true, true], // Which products have this feature
    })) || [
      { name: 'Core Features', availability: [true, true, true] },
      { name: 'API Access', availability: [false, true, true] },
      { name: 'Priority Support', availability: [false, true, true] },
      { name: 'Custom Branding', availability: [false, false, true] },
      { name: 'SSO/SAML', availability: [false, false, true] },
      { name: 'Dedicated Manager', availability: [false, false, true] },
    ],
    highlightColumn: 1, // 0-indexed, which column to highlight
  };

  const tableY = 1.2;
  const featureLabelW = 2.5;
  const tableX = SLIDE.MARGIN;
  const colCount = compData.products.length;
  const colW = (SLIDE.CONTENT_W - featureLabelW) / colCount;
  const rowH = 0.5;
  const headerH = 0.6;

  // Background
  elements.push({
    id: id(),
    type: 'shape',
    x: tableX,
    y: tableY,
    w: SLIDE.CONTENT_W,
    h: headerH + compData.features.length * rowH + 0.1,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.08,
    } as ShapeProps,
    semantic: { role: 'table_background', weight: 'decorative' },
  });

  // Header row
  elements.push({
    id: id(),
    type: 'shape',
    x: tableX,
    y: tableY,
    w: SLIDE.CONTENT_W,
    h: headerH,
    props: {
      shape: 'RECTANGLE',
      fill: P.primary,
    } as ShapeProps,
    semantic: { role: 'header_row', weight: 'decorative' },
  });

  // Feature column header
  elements.push({
    id: id(),
    type: 'text',
    x: tableX + 0.15,
    y: tableY,
    w: featureLabelW - 0.3,
    h: headerH,
    props: {
      content: 'Features',
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'left',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'column_header', weight: 'secondary' },
  });

  // Product column headers
  compData.products.forEach((product, i) => {
    const colX = tableX + featureLabelW + i * colW;
    const isHighlighted = i === compData.highlightColumn;

    // Highlight background
    if (isHighlighted) {
      elements.push({
        id: id(),
        type: 'shape',
        x: colX,
        y: tableY,
        w: colW,
        h: headerH + compData.features.length * rowH + 0.1,
        props: {
          shape: 'RECTANGLE',
          fill: P.accent,
          opacity: 0.1,
        } as ShapeProps,
        semantic: { role: 'highlight_column', weight: 'decorative' },
      });
    }

    elements.push({
      id: id(),
      type: 'text',
      x: colX,
      y: tableY,
      w: colW,
      h: headerH,
      props: {
        content: product,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'product_header', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });
  });

  // Feature rows
  compData.features.forEach((feature, rowIdx) => {
    const rowY = tableY + headerH + rowIdx * rowH;

    // Alternating row background
    if (rowIdx % 2 === 1) {
      elements.push({
        id: id(),
        type: 'shape',
        x: tableX,
        y: rowY,
        w: SLIDE.CONTENT_W,
        h: rowH,
        props: {
          shape: 'RECTANGLE',
          fill: P.textMuted,
          opacity: 0.05,
        } as ShapeProps,
        semantic: { role: 'row_background', weight: 'decorative' },
      });
    }

    // Feature name
    elements.push({
      id: id(),
      type: 'text',
      x: tableX + 0.15,
      y: rowY,
      w: featureLabelW - 0.3,
      h: rowH,
      props: {
        content: feature.name,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'feature_name', weight: 'tertiary' },
    });

    // Availability indicators
    feature.availability.forEach((hasFeature, colIdx) => {
      const colX = tableX + featureLabelW + colIdx * colW;
      const isHighlighted = colIdx === compData.highlightColumn;

      elements.push({
        id: id(),
        type: 'text',
        x: colX,
        y: rowY,
        w: colW,
        h: rowH,
        props: {
          content: hasFeature ? '✓' : '—',
          fontSize: hasFeature ? 18 : 14,
          fontFace: F.body,
          color: hasFeature ? (isHighlighted ? P.accent : P.success) : P.textMuted,
          bold: hasFeature,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'feature_availability', weight: 'tertiary' },
      });
    });
  });

  return elements;
}
