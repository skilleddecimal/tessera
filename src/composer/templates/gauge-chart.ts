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
 * Compose a gauge/speedometer chart layout.
 *
 * Structure:
 * - Title at top
 * - Semi-circular gauge with needle
 * - Value and label
 * - Optional threshold zones
 */
export function composeGaugeChart(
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

  // Get gauge data
  const gaugeData = slide.gaugeData || {
    value: parseFloat(slide.stats?.[0]?.value?.replace(/[^-\d.]/g, '') || '75'),
    max: 100,
    label: slide.stats?.[0]?.label || 'Performance Score',
    zones: [
      { start: 0, end: 40, color: P.danger, label: 'Low' },
      { start: 40, end: 70, color: P.warning, label: 'Medium' },
      { start: 70, end: 100, color: P.success, label: 'High' },
    ],
  };

  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  const centerY = 3.2;
  const outerRadius = 2.0;
  const innerRadius = 1.4;
  const arcWidth = outerRadius - innerRadius;

  // Background arc (semi-circle)
  elements.push({
    id: id(),
    type: 'shape',
    x: centerX - outerRadius,
    y: centerY - outerRadius,
    w: outerRadius * 2,
    h: outerRadius * 2,
    props: {
      shape: 'ARC',
      fill: P.cardBg,
      line: { color: P.textMuted, width: 1 },
    } as ShapeProps,
    semantic: { role: 'gauge_background', weight: 'decorative' },
  });

  // Zone indicators (colored sections)
  const zones = gaugeData.zones || [
    { start: 0, end: 33, color: P.danger },
    { start: 33, end: 66, color: P.warning },
    { start: 66, end: 100, color: P.success },
  ];

  zones.forEach((zone, i) => {
    const startAngle = Math.PI + (zone.start / gaugeData.max) * Math.PI;
    const endAngle = Math.PI + (zone.end / gaugeData.max) * Math.PI;
    const midAngle = (startAngle + endAngle) / 2;

    // Zone segment (simplified as a dot indicator)
    const dotRadius = 0.15;
    const dotDistance = outerRadius - 0.3;
    const dotX = centerX + dotDistance * Math.cos(midAngle);
    const dotY = centerY + dotDistance * Math.sin(midAngle);

    elements.push({
      id: id(),
      type: 'shape',
      x: dotX - dotRadius,
      y: dotY - dotRadius,
      w: dotRadius * 2,
      h: dotRadius * 2,
      props: {
        shape: 'OVAL',
        fill: zone.color,
      } as ShapeProps,
      semantic: { role: 'zone_indicator', weight: 'decorative' },
    });
  });

  // Tick marks
  for (let i = 0; i <= 10; i++) {
    const angle = Math.PI + (i / 10) * Math.PI;
    const tickStart = outerRadius - 0.1;
    const tickEnd = outerRadius - (i % 5 === 0 ? 0.25 : 0.15);

    const x1 = centerX + tickStart * Math.cos(angle);
    const y1 = centerY + tickStart * Math.sin(angle);
    const x2 = centerX + tickEnd * Math.cos(angle);
    const y2 = centerY + tickEnd * Math.sin(angle);

    elements.push({
      id: id(),
      type: 'shape',
      x: Math.min(x1, x2),
      y: Math.min(y1, y2),
      w: Math.abs(x2 - x1) + 0.03,
      h: Math.abs(y2 - y1) + 0.03,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
      } as ShapeProps,
      semantic: { role: 'tick_mark', weight: 'decorative' },
    });

    // Labels for major ticks
    if (i % 5 === 0 || i === 10) {
      const labelRadius = outerRadius + 0.25;
      const labelX = centerX + labelRadius * Math.cos(angle);
      const labelY = centerY + labelRadius * Math.sin(angle);
      const value = Math.round((i / 10) * gaugeData.max);

      elements.push({
        id: id(),
        type: 'text',
        x: labelX - 0.3,
        y: labelY - 0.15,
        w: 0.6,
        h: 0.3,
        props: {
          content: String(value),
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'tick_label', weight: 'decorative' },
      });
    }
  }

  // Needle
  const needleAngle = Math.PI + (gaugeData.value / gaugeData.max) * Math.PI;
  const needleLength = innerRadius + 0.3;
  const needleX = centerX + needleLength * Math.cos(needleAngle);
  const needleY = centerY + needleLength * Math.sin(needleAngle);

  // Needle base
  elements.push({
    id: id(),
    type: 'shape',
    x: centerX - 0.2,
    y: centerY - 0.2,
    w: 0.4,
    h: 0.4,
    props: {
      shape: 'OVAL',
      fill: P.text,
    } as ShapeProps,
    semantic: { role: 'needle_base', weight: 'secondary' },
  });

  // Needle tip indicator
  elements.push({
    id: id(),
    type: 'shape',
    x: needleX - 0.12,
    y: needleY - 0.12,
    w: 0.24,
    h: 0.24,
    props: {
      shape: 'OVAL',
      fill: P.danger,
    } as ShapeProps,
    semantic: { role: 'needle_tip', weight: 'secondary' },
  });

  // Value display
  elements.push({
    id: id(),
    type: 'text',
    x: centerX - 1,
    y: centerY - 0.8,
    w: 2,
    h: 0.8,
    props: {
      content: String(Math.round(gaugeData.value)),
      fontSize: TYPE_SCALE.stat,
      fontFace: F.header,
      color: P.primary,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'gauge_value', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 1.0, reading_order: 2 },
  });

  // Label
  elements.push({
    id: id(),
    type: 'text',
    x: centerX - 1.5,
    y: centerY - 0.1,
    w: 3,
    h: 0.4,
    props: {
      content: gaugeData.label,
      fontSize: TYPE_SCALE.body,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'gauge_label', weight: 'secondary' },
  });

  // Zone legend below
  const legendY = centerY + 0.6;
  zones.forEach((zone, i) => {
    const legendX = centerX - 1.5 + i * 1.2;

    elements.push({
      id: id(),
      type: 'shape',
      x: legendX,
      y: legendY,
      w: 0.25,
      h: 0.25,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: zone.color,
        rectRadius: 0.04,
      } as ShapeProps,
      semantic: { role: 'legend_swatch', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: legendX + 0.3,
      y: legendY,
      w: 0.8,
      h: 0.25,
      props: {
        content: zone.label || `${zone.start}-${zone.end}`,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'legend_label', weight: 'tertiary' },
    });
  });

  return elements;
}
