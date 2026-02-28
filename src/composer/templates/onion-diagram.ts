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
 * Compose an Onion Diagram (layered circles) layout.
 *
 * Structure:
 * - Title at top
 * - Concentric circles from core to outer layer
 * - Labels for each layer
 */
export function composeOnionDiagram(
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

  // Get layers from targetRings, levels, or features
  const defaultLayers = [
    { label: 'Core Values', description: 'Mission & Vision' },
    { label: 'Strategy', description: 'Long-term direction' },
    { label: 'Capabilities', description: 'Skills & resources' },
    { label: 'Processes', description: 'How we work' },
    { label: 'Systems', description: 'Tools & technology' },
  ];

  const layers = slide.targetRings || slide.levels?.map(l => ({
    label: l.title,
    description: l.body,
  })) || slide.features?.map(f => ({
    label: f.title,
    description: f.body,
  })) || defaultLayers;

  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 0.5;
  const centerY = 2.8;
  const maxRadius = 2.2;
  const minRadius = 0.6;

  // Colors from outer to inner (lighter to darker)
  const colors = [
    { fill: P.primary, opacity: 0.15 },
    { fill: P.primary, opacity: 0.25 },
    { fill: P.primary, opacity: 0.4 },
    { fill: P.primary, opacity: 0.6 },
    { fill: P.primary, opacity: 0.85 },
  ];

  // Draw layers from outer to inner
  const reversedLayers = [...layers].reverse();
  reversedLayers.forEach((layer, i) => {
    const layerIndex = layers.length - 1 - i;
    const radiusFraction = (layers.length - i) / layers.length;
    const radius = minRadius + (maxRadius - minRadius) * radiusFraction;
    const colorConfig = colors[Math.min(i, colors.length - 1)];

    // Layer circle
    elements.push({
      id: id(),
      type: 'shape',
      x: centerX - radius,
      y: centerY - radius,
      w: radius * 2,
      h: radius * 2,
      props: {
        shape: 'OVAL',
        fill: colorConfig.fill,
        opacity: colorConfig.opacity,
        line: { color: P.primary, width: 2 },
      } as ShapeProps,
      semantic: { role: 'target_ring', weight: layerIndex === 0 ? 'primary' : 'secondary' },
    });
  });

  // Add labels - position on right side of diagram
  const labelX = centerX + maxRadius + 0.4;
  const labelStartY = centerY - (layers.length * 0.5) / 2;

  layers.forEach((layer, i) => {
    const labelY = labelStartY + i * 0.55;
    const radiusFraction = (layers.length - i) / layers.length;
    const radius = minRadius + (maxRadius - minRadius) * radiusFraction;

    // Connection line
    const lineEndX = centerX + radius * 0.7;
    const lineEndY = centerY - radius * 0.3 + i * 0.3;

    elements.push({
      id: id(),
      type: 'shape',
      x: lineEndX,
      y: lineEndY,
      w: labelX - lineEndX - 0.1,
      h: 0.02,
      props: {
        shape: 'RECTANGLE',
        fill: P.primary,
        opacity: 0.5,
      } as ShapeProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });

    // Layer number
    elements.push({
      id: id(),
      type: 'shape',
      x: labelX,
      y: labelY,
      w: 0.35,
      h: 0.35,
      props: {
        shape: 'OVAL',
        fill: P.primary,
        opacity: 0.2 + (layers.length - i) * 0.15,
      } as ShapeProps,
      semantic: { role: 'ring_number', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: labelX,
      y: labelY,
      w: 0.35,
      h: 0.35,
      props: {
        content: String(i + 1),
        fontSize: 12,
        fontFace: F.header,
        color: P.primary,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'ring_number', weight: 'secondary' },
    });

    // Layer label
    elements.push({
      id: id(),
      type: 'text',
      x: labelX + 0.45,
      y: labelY - 0.05,
      w: 2.0,
      h: 0.3,
      props: {
        content: layer.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'ring_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9 - i * 0.1, reading_order: i + 2 },
    });

    // Layer description
    if (layer.description) {
      elements.push({
        id: id(),
        type: 'text',
        x: labelX + 0.45,
        y: labelY + 0.2,
        w: 2.0,
        h: 0.25,
        props: {
          content: layer.description,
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

  // Center label
  if (layers.length > 0) {
    elements.push({
      id: id(),
      type: 'text',
      x: centerX - minRadius + 0.1,
      y: centerY - 0.2,
      w: minRadius * 2 - 0.2,
      h: 0.4,
      props: {
        content: 'Core',
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'center_label', weight: 'primary' },
    });
  }

  return elements;
}
