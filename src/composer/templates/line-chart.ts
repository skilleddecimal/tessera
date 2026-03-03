import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ChartProps,
  ChartSeries,
} from '../../types/index.js';
import { SLIDE } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Compose a line chart layout using native PptxGenJS charts.
 *
 * Structure:
 * - Title at top
 * - Native line chart with smooth curves and markers
 * - Trend indicator showing percentage change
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
  const rawData = slide.chartData || slide.stats?.map(s => ({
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

  // Convert to PptxGenJS chart series format
  const chartSeries: ChartSeries[] = [{
    name: slide.title || 'Trend',
    labels: rawData.map(d => d.label),
    values: rawData.map(d => d.value),
  }];

  // Chart position and size
  const chartX = SLIDE.MARGIN;
  const chartY = 1.2;
  const chartW = SLIDE.CONTENT_W;
  const chartH = 3.5;

  // Native line chart element
  elements.push({
    id: id(),
    type: 'chart',
    x: chartX,
    y: chartY,
    w: chartW,
    h: chartH,
    props: {
      chartType: 'line',
      data: chartSeries,
      chartColors: [P.accent],
      showLegend: false,
      lineSmooth: true,
      lineDataSymbol: 'circle',
      lineDataSymbolSize: 10,
      lineSize: 3,
      showValue: true,
      dataLabelPosition: 'top',
      dataLabelFontSize: 11,
      dataLabelColor: P.text,
      dataLabelFontBold: true,
      catAxis: {
        gridLine: { style: 'none' },
      },
      valAxis: {
        gridLine: { color: 'e2e8f0', style: 'dot' },
      },
    } as ChartProps,
    semantic: { role: 'data_point', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  // Trend indicator
  if (rawData.length >= 2) {
    const firstValue = rawData[0].value;
    const lastValue = rawData[rawData.length - 1].value;
    const change = lastValue - firstValue;
    const changePercent = Math.round((change / firstValue) * 100);
    const trendColor = change >= 0 ? P.success : P.danger;
    const trendIcon = change >= 0 ? '↑' : '↓';

    elements.push({
      id: id(),
      type: 'text',
      x: chartX + chartW - 1.5,
      y: SLIDE.TITLE_Y,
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
