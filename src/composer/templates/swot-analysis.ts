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
 * Compose a SWOT analysis layout.
 *
 * Structure:
 * - Title at top
 * - 2x2 grid with S/W/O/T quadrants
 * - Each quadrant has header and bullet items
 */
export function composeSwotAnalysis(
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

  // Get SWOT data from slide.swot or construct from features
  const swotData = slide.swot || {
    strengths: slide.features?.slice(0, 3).map(f => f.title) || ['Strength 1'],
    weaknesses: slide.features?.slice(3, 6).map(f => f.title) || ['Weakness 1'],
    opportunities: slide.features?.slice(6, 9).map(f => f.title) || ['Opportunity 1'],
    threats: slide.features?.slice(9, 12).map(f => f.title) || ['Threat 1'],
  };

  // Grid layout
  const gridY = 1.3;
  const gridH = 3.8;
  const cellW = (SLIDE.CONTENT_W - GAP.MD) / 2;
  const cellH = (gridH - GAP.MD) / 2;
  const headerH = 0.45;

  // Quadrant definitions
  const quadrants = [
    { label: 'Strengths', items: swotData.strengths, color: P.success, x: SLIDE.MARGIN, y: gridY },
    { label: 'Weaknesses', items: swotData.weaknesses, color: P.danger, x: SLIDE.MARGIN + cellW + GAP.MD, y: gridY },
    { label: 'Opportunities', items: swotData.opportunities, color: P.accent, x: SLIDE.MARGIN, y: gridY + cellH + GAP.MD },
    { label: 'Threats', items: swotData.threats, color: P.warning, x: SLIDE.MARGIN + cellW + GAP.MD, y: gridY + cellH + GAP.MD },
  ];

  quadrants.forEach((quad, idx) => {
    // Quadrant background
    elements.push({
      id: id(),
      type: 'shape',
      x: quad.x,
      y: quad.y,
      w: cellW,
      h: cellH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.08,
        line: { color: quad.color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'container', weight: 'decorative' },
    });

    // Quadrant header background
    elements.push({
      id: id(),
      type: 'shape',
      x: quad.x,
      y: quad.y,
      w: cellW,
      h: headerH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: quad.color,
        rectRadius: 0.08,
      } as ShapeProps,
      semantic: { role: 'container', weight: 'decorative' },
    });

    // Header text
    elements.push({
      id: id(),
      type: 'text',
      x: quad.x + 0.15,
      y: quad.y,
      w: cellW - 0.3,
      h: headerH,
      props: {
        content: quad.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'section_header', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: idx * 2 + 2 },
    });

    // Items
    const items = quad.items || [];
    const itemH = 0.35;
    const itemsStartY = quad.y + headerH + 0.1;
    items.slice(0, 4).forEach((item, i) => {
      elements.push({
        id: id(),
        type: 'text',
        x: quad.x + 0.15,
        y: itemsStartY + i * itemH,
        w: cellW - 0.3,
        h: itemH,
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
          group_id: quad.label.toLowerCase(),
          group_position: i + 1,
        },
      });
    });
  });

  return elements;
}
