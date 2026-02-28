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
 * Compose a bar chart layout.
 *
 * Structure:
 * - Title at top
 * - Vertical bars with labels
 * - Y-axis scale (optional)
 * - Legend (optional)
 */
export function composeBarChart(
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

  // Get chart data from stats or features
  const chartData = slide.chartData || slide.stats?.map(s => ({
    label: s.label,
    value: parseFloat(s.value.replace(/[^-\d.]/g, '')) || 0,
  })) || slide.features?.map((f, i) => ({
    label: f.title,
    value: (i + 1) * 20,
  })) || [
    { label: 'Q1', value: 45 },
    { label: 'Q2', value: 65 },
    { label: 'Q3', value: 55 },
    { label: 'Q4', value: 80 },
  ];

  const chartX = SLIDE.MARGIN + 0.6;
  const chartY = 1.3;
  const chartW = SLIDE.CONTENT_W - 0.8;
  const chartH = 3.3;
  const maxValue = Math.max(...chartData.map(d => d.value));
  const barColors = [P.primary, P.accent, P.secondary, P.success, P.warning];

  // Chart background
  elements.push({
    id: id(),
    type: 'shape',
    x: chartX - 0.2,
    y: chartY - 0.1,
    w: chartW + 0.4,
    h: chartH + 0.6,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.1,
    } as ShapeProps,
    semantic: { role: 'chart_background', weight: 'decorative' },
  });

  // Y-axis grid lines
  const gridLines = 4;
  for (let i = 0; i <= gridLines; i++) {
    const lineY = chartY + chartH - (i / gridLines) * chartH;
    elements.push({
      id: id(),
      type: 'shape',
      x: chartX,
      y: lineY,
      w: chartW,
      h: 0.01,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
        opacity: 0.2,
      } as ShapeProps,
      semantic: { role: 'grid_line', weight: 'decorative' },
    });

    // Y-axis label
    const labelValue = Math.round((i / gridLines) * maxValue);
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: lineY - 0.15,
      w: 0.5,
      h: 0.3,
      props: {
        content: String(labelValue),
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'right',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'axis_label', weight: 'decorative' },
    });
  }

  // Bars
  const barGap = GAP.MD;
  const totalGaps = (chartData.length - 1) * barGap;
  const barW = (chartW - totalGaps) / chartData.length;

  chartData.forEach((data, i) => {
    const barX = chartX + i * (barW + barGap);
    const barH = (data.value / maxValue) * chartH;
    const barY = chartY + chartH - barH;
    const color = barColors[i % barColors.length];

    // Bar
    elements.push({
      id: id(),
      type: 'shape',
      x: barX,
      y: barY,
      w: barW,
      h: barH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: color,
        rectRadius: 0.05,
      } as ShapeProps,
      semantic: { role: 'data_bar', weight: 'secondary' },
    });

    // Value on top of bar
    elements.push({
      id: id(),
      type: 'text',
      x: barX,
      y: barY - 0.35,
      w: barW,
      h: 0.3,
      props: {
        content: String(data.value),
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'data_value', weight: 'tertiary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // X-axis label
    elements.push({
      id: id(),
      type: 'text',
      x: barX,
      y: chartY + chartH + 0.1,
      w: barW,
      h: 0.35,
      props: {
        content: data.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'axis_label', weight: 'tertiary' },
    });
  });

  return elements;
}
