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
 * Compose a pie chart layout.
 *
 * Since PPTX shapes don't support true pie slices easily,
 * we create a visual representation with a legend.
 *
 * Structure:
 * - Title at top
 * - Circular chart representation
 * - Legend with color-coded items and percentages
 */
export function composePieChart(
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
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  // Get chart data
  const chartData = slide.chartData || slide.stats?.map(s => ({
    label: s.label,
    value: parseFloat(s.value.replace(/[^-\d.]/g, '')) || 0,
  })) || [
    { label: 'Product A', value: 35 },
    { label: 'Product B', value: 25 },
    { label: 'Product C', value: 20 },
    { label: 'Product D', value: 15 },
    { label: 'Other', value: 5 },
  ];

  const total = chartData.reduce((sum, d) => sum + d.value, 0);
  const colors = [P.primary, P.accent, P.secondary, P.success, P.warning, P.danger];

  // Chart area (left side)
  const chartCenterX = SLIDE.MARGIN + 2.5;
  const chartCenterY = 2.9;
  const chartRadius = 1.6;

  // Main pie circle
  elements.push({
    id: id(),
    type: 'shape',
    x: chartCenterX - chartRadius,
    y: chartCenterY - chartRadius,
    w: chartRadius * 2,
    h: chartRadius * 2,
    props: {
      shape: 'OVAL',
      fill: P.cardBg,
      line: { color: P.textMuted, width: 2 },
    } as ShapeProps,
    semantic: { role: 'chart_background', weight: 'decorative' },
  });

  // Create colored segments as overlapping arcs (simplified representation)
  // Since true pie slices are complex, we'll show stacked semi-circles
  let currentAngle = 0;
  chartData.slice(0, 6).forEach((data, i) => {
    const percentage = (data.value / total) * 100;
    const segmentAngle = (percentage / 100) * 360;
    const color = colors[i % colors.length];

    // Position indicator dots around the pie
    const midAngle = ((currentAngle + segmentAngle / 2) * Math.PI) / 180 - Math.PI / 2;
    const dotRadius = chartRadius * 0.7;
    const dotX = chartCenterX + dotRadius * Math.cos(midAngle);
    const dotY = chartCenterY + dotRadius * Math.sin(midAngle);

    // Colored segment indicator
    elements.push({
      id: id(),
      type: 'shape',
      x: dotX - 0.2,
      y: dotY - 0.2,
      w: 0.4,
      h: 0.4,
      props: {
        shape: 'OVAL',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'segment_indicator', weight: 'decorative' },
    });

    // Percentage on segment
    elements.push({
      id: id(),
      type: 'text',
      x: dotX - 0.3,
      y: dotY - 0.15,
      w: 0.6,
      h: 0.3,
      props: {
        content: `${Math.round(percentage)}%`,
        fontSize: 10,
        fontFace: F.body,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'segment_percentage', weight: 'tertiary' },
    });

    currentAngle += segmentAngle;
  });

  // Center hole (donut effect)
  elements.push({
    id: id(),
    type: 'shape',
    x: chartCenterX - chartRadius * 0.4,
    y: chartCenterY - chartRadius * 0.4,
    w: chartRadius * 0.8,
    h: chartRadius * 0.8,
    props: {
      shape: 'OVAL',
      fill: P.cardBg,
    } as ShapeProps,
    semantic: { role: 'donut_center', weight: 'decorative' },
  });

  // Total in center
  elements.push({
    id: id(),
    type: 'text',
    x: chartCenterX - chartRadius * 0.4,
    y: chartCenterY - 0.3,
    w: chartRadius * 0.8,
    h: 0.6,
    props: {
      content: String(total),
      fontSize: TYPE_SCALE.stat,
      fontFace: F.header,
      color: P.primary,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'total_value', weight: 'secondary' },
  });

  // Legend (right side)
  const legendX = SLIDE.MARGIN + 5.5;
  const legendY = 1.6;
  const legendItemH = 0.5;

  chartData.slice(0, 6).forEach((data, i) => {
    const itemY = legendY + i * legendItemH;
    const percentage = Math.round((data.value / total) * 100);
    const color = colors[i % colors.length];

    // Color swatch
    elements.push({
      id: id(),
      type: 'shape',
      x: legendX,
      y: itemY + 0.1,
      w: 0.25,
      h: 0.25,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: color,
        rectRadius: 0.04,
      } as ShapeProps,
      semantic: { role: 'legend_swatch', weight: 'decorative' },
    });

    // Label
    elements.push({
      id: id(),
      type: 'text',
      x: legendX + 0.4,
      y: itemY,
      w: 2.2,
      h: legendItemH,
      props: {
        content: data.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'legend_label',
        weight: 'tertiary',
        group_id: 'pie_legend',
        group_position: i + 1,
      },
      hierarchy: { depth: 1, visual_priority: 0.8, reading_order: i + 2 },
    });

    // Percentage
    elements.push({
      id: id(),
      type: 'text',
      x: legendX + 2.6,
      y: itemY,
      w: 0.8,
      h: legendItemH,
      props: {
        content: `${percentage}%`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'right',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'legend_value', weight: 'tertiary' },
    });
  });

  return elements;
}
