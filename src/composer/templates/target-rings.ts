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
 * Compose a target/bullseye rings diagram layout.
 *
 * Structure:
 * - Title at top
 * - Concentric circles (target)
 * - Labels for each ring
 */
export function composeTargetRings(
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

  // Get rings data
  const rings = slide.targetRings || slide.features?.map(f => ({
    label: f.title,
    description: f.body,
  })) || [
    { label: 'Core Goal', description: 'Primary objective' },
    { label: 'Key Results', description: 'Measurable outcomes' },
    { label: 'Initiatives', description: 'Strategic projects' },
    { label: 'Tasks', description: 'Daily activities' },
  ];

  const centerX = SLIDE.MARGIN + 3.0;
  const centerY = 2.8;
  const maxRadius = 1.8;
  const ringColors = [P.primary, P.accent, P.secondary, P.textMuted];

  // Draw rings from outside in
  rings.slice().reverse().forEach((ring, i) => {
    const ringIndex = rings.length - 1 - i;
    const radius = maxRadius * ((ringIndex + 1) / rings.length);
    const color = ringColors[ringIndex % ringColors.length];

    elements.push({
      id: id(),
      type: 'shape',
      x: centerX - radius,
      y: centerY - radius,
      w: radius * 2,
      h: radius * 2,
      props: {
        shape: 'OVAL',
        fill: color,
        opacity: 0.7 - ringIndex * 0.1,
      } as ShapeProps,
      semantic: { role: 'target_ring', weight: 'secondary' },
    });
  });

  // Bullseye center
  elements.push({
    id: id(),
    type: 'shape',
    x: centerX - 0.15,
    y: centerY - 0.15,
    w: 0.3,
    h: 0.3,
    props: {
      shape: 'OVAL',
      fill: P.danger,
    } as ShapeProps,
    semantic: { role: 'bullseye', weight: 'decorative' },
  });

  // Legend on the right
  const legendX = SLIDE.MARGIN + 5.5;
  const legendY = 1.5;
  const legendItemH = 0.9;

  rings.forEach((ring, i) => {
    const itemY = legendY + i * legendItemH;
    const color = ringColors[i % ringColors.length];

    // Color indicator
    elements.push({
      id: id(),
      type: 'shape',
      x: legendX,
      y: itemY + 0.15,
      w: 0.35,
      h: 0.35,
      props: {
        shape: 'OVAL',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'legend_indicator', weight: 'decorative' },
    });

    // Ring number
    elements.push({
      id: id(),
      type: 'text',
      x: legendX,
      y: itemY + 0.15,
      w: 0.35,
      h: 0.35,
      props: {
        content: String(i + 1),
        fontSize: 12,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'ring_number', weight: 'tertiary' },
    });

    // Label
    elements.push({
      id: id(),
      type: 'text',
      x: legendX + 0.5,
      y: itemY,
      w: 2.5,
      h: 0.4,
      props: {
        content: ring.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'ring_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Description
    if (ring.description) {
      elements.push({
        id: id(),
        type: 'text',
        x: legendX + 0.5,
        y: itemY + 0.4,
        w: 2.5,
        h: 0.4,
        props: {
          content: ring.description,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'ring_description', weight: 'tertiary' },
      });
    }
  });

  return elements;
}
