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
 * Compose a multiple progress bars layout.
 */
export function composeProgressBars(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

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
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  const metrics = slide.progressMetrics || slide.stats?.map(s => ({
    label: s.label,
    value: parseFloat(s.value.replace(/[^-\d.]/g, '')) || 0,
    max: 100,
  })) || [
    { label: 'Project Alpha', value: 85, max: 100 },
    { label: 'Project Beta', value: 60, max: 100 },
    { label: 'Project Gamma', value: 45, max: 100 },
    { label: 'Project Delta', value: 90, max: 100 },
  ];

  const barY = 1.3;
  const barH = 0.4;
  const itemH = 0.85;
  const labelW = 2.5;
  const barW = SLIDE.CONTENT_W - labelW - 1.2;
  const colors = [P.primary, P.accent, P.secondary, P.success];

  metrics.slice(0, 6).forEach((metric, i) => {
    const itemY = barY + i * itemH;
    const progress = Math.min(1, metric.value / (metric.max || 100));
    const color = colors[i % colors.length];

    // Label
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: itemY,
      w: labelW,
      h: barH,
      props: {
        content: metric.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'metric_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Background bar
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN + labelW,
      y: itemY,
      w: barW,
      h: barH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: barH / 2,
      } as ShapeProps,
      semantic: { role: 'bar_background', weight: 'decorative' },
    });

    // Progress fill
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN + labelW,
      y: itemY,
      w: barW * progress,
      h: barH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: color,
        rectRadius: barH / 2,
      } as ShapeProps,
      semantic: { role: 'bar_fill', weight: 'secondary' },
    });

    // Percentage
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + labelW + barW + 0.1,
      y: itemY,
      w: 1,
      h: barH,
      props: {
        content: `${Math.round(metric.value)}%`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'percentage', weight: 'tertiary' },
    });
  });

  return elements;
}
