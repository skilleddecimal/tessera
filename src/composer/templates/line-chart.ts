import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
  ConnectorProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Compose a line chart layout.
 *
 * Structure:
 * - Title at top
 * - Line connecting data points
 * - Data point markers
 * - X and Y axis labels
 */
export function composeLineChart(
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
    { label: 'Jan', value: 30 },
    { label: 'Feb', value: 45 },
    { label: 'Mar', value: 35 },
    { label: 'Apr', value: 60 },
    { label: 'May', value: 55 },
    { label: 'Jun', value: 75 },
  ];

  const chartX = SLIDE.MARGIN + 0.6;
  const chartY = 1.3;
  const chartW = SLIDE.CONTENT_W - 0.8;
  const chartH = 3.3;
  const maxValue = Math.max(...chartData.map(d => d.value));
  const minValue = Math.min(0, ...chartData.map(d => d.value));
  const valueRange = maxValue - minValue;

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
    const labelValue = Math.round(minValue + (i / gridLines) * valueRange);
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

  // Calculate point positions
  const points = chartData.map((data, i) => {
    const x = chartX + (i / (chartData.length - 1)) * chartW;
    const y = chartY + chartH - ((data.value - minValue) / valueRange) * chartH;
    return { x, y, data };
  });

  // Draw line segments between points
  for (let i = 0; i < points.length - 1; i++) {
    const p1 = points[i];
    const p2 = points[i + 1];

    elements.push({
      id: id(),
      type: 'connector',
      x: p1.x,
      y: Math.min(p1.y, p2.y),
      w: p2.x - p1.x,
      h: Math.abs(p2.y - p1.y) + 0.01,
      props: {
        style: 'solid',
        color: P.accent,
        weight: 3,
        flipV: p2.y < p1.y,
      } as ConnectorProps,
      semantic: { role: 'line_segment', weight: 'secondary' },
    });
  }

  // Draw data points and labels
  points.forEach((point, i) => {
    // Data point marker
    elements.push({
      id: id(),
      type: 'shape',
      x: point.x - 0.12,
      y: point.y - 0.12,
      w: 0.24,
      h: 0.24,
      props: {
        shape: 'OVAL',
        fill: P.accent,
        line: { color: 'FFFFFF', width: 2 },
      } as ShapeProps,
      semantic: { role: 'data_point', weight: 'secondary' },
    });

    // Value above point
    elements.push({
      id: id(),
      type: 'text',
      x: point.x - 0.4,
      y: point.y - 0.45,
      w: 0.8,
      h: 0.3,
      props: {
        content: String(point.data.value),
        fontSize: TYPE_SCALE.caption,
        fontFace: F.header,
        color: P.accent,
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
      x: point.x - 0.4,
      y: chartY + chartH + 0.1,
      w: 0.8,
      h: 0.35,
      props: {
        content: point.data.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'axis_label', weight: 'tertiary' },
    });
  });

  // Trend indicator (optional)
  if (points.length >= 2) {
    const firstValue = points[0].data.value;
    const lastValue = points[points.length - 1].data.value;
    const change = lastValue - firstValue;
    const changePercent = Math.round((change / firstValue) * 100);
    const trendColor = change >= 0 ? P.success : P.danger;
    const trendIcon = change >= 0 ? '↑' : '↓';

    elements.push({
      id: id(),
      type: 'text',
      x: chartX + chartW - 1.5,
      y: chartY - 0.4,
      w: 1.5,
      h: 0.35,
      props: {
        content: `${trendIcon} ${changePercent >= 0 ? '+' : ''}${changePercent}%`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: trendColor,
        bold: true,
        align: 'right',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'trend_indicator', weight: 'secondary' },
    });
  }

  return elements;
}
