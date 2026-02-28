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
 * Compose a 3-circle Venn diagram layout.
 *
 * Structure:
 * - Title at top
 * - Three overlapping circles
 * - Labels for each circle and intersections
 */
export function composeVenn3Circle(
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

  // Get Venn data
  const vennData = slide.venn3 || {
    circles: slide.features?.slice(0, 3).map(f => ({
      label: f.title,
      items: [f.body || ''],
    })) || [
      { label: 'Technology', items: ['AI/ML', 'Cloud'] },
      { label: 'Business', items: ['Strategy', 'ROI'] },
      { label: 'People', items: ['Culture', 'Skills'] },
    ],
    center: { label: 'Success', items: ['Innovation'] },
  };

  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  const centerY = 2.8;
  const radius = 1.3;
  const offset = 0.8; // How far circles are from center
  const colors = [P.primary, P.accent, P.secondary];

  // Calculate circle positions (120 degrees apart)
  const positions = [
    { x: centerX, y: centerY - offset }, // Top
    { x: centerX - offset * 0.866, y: centerY + offset * 0.5 }, // Bottom-left
    { x: centerX + offset * 0.866, y: centerY + offset * 0.5 }, // Bottom-right
  ];

  // Draw circles
  vennData.circles.slice(0, 3).forEach((circle, i) => {
    const pos = positions[i];
    const color = colors[i % colors.length];

    elements.push({
      id: id(),
      type: 'shape',
      x: pos.x - radius,
      y: pos.y - radius,
      w: radius * 2,
      h: radius * 2,
      props: {
        shape: 'OVAL',
        fill: color,
        opacity: 0.25,
        line: { color: color, width: 3 },
      } as ShapeProps,
      semantic: { role: 'venn_circle', weight: 'secondary' },
    });

    // Circle label (outside the overlap)
    const labelAngle = (i * 2 * Math.PI) / 3 - Math.PI / 2;
    const labelRadius = radius + 0.3;
    const labelX = pos.x + labelRadius * Math.cos(labelAngle) * 0.7;
    const labelY = pos.y + labelRadius * Math.sin(labelAngle) * 0.7;

    elements.push({
      id: id(),
      type: 'text',
      x: labelX - 0.8,
      y: i === 0 ? pos.y - radius - 0.4 : labelY - 0.2,
      w: 1.6,
      h: 0.4,
      props: {
        content: circle.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'circle_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Items in circle (in the non-overlapping area)
    const itemsX = pos.x + (pos.x > centerX ? 0.3 : pos.x < centerX ? -0.3 : 0);
    const itemsY = pos.y + (pos.y > centerY ? 0.2 : -0.5);

    (circle.items || []).slice(0, 2).forEach((item, j) => {
      elements.push({
        id: id(),
        type: 'text',
        x: itemsX - 0.6,
        y: itemsY + j * 0.3,
        w: 1.2,
        h: 0.3,
        props: {
          content: `• ${item}`,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.text,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: {
          role: 'circle_item',
          weight: 'tertiary',
          group_id: `circle_${i}`,
          group_position: j + 1,
        },
      });
    });
  });

  // Center intersection
  elements.push({
    id: id(),
    type: 'shape',
    x: centerX - 0.4,
    y: centerY - 0.25,
    w: 0.8,
    h: 0.5,
    props: {
      shape: 'OVAL',
      fill: P.text,
      opacity: 0.1,
    } as ShapeProps,
    semantic: { role: 'center_highlight', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: centerX - 0.6,
    y: centerY - 0.15,
    w: 1.2,
    h: 0.3,
    props: {
      content: vennData.center?.label || 'Synergy',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'center_label', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 0.95, reading_order: 5 },
  });

  return elements;
}
