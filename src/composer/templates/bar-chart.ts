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
 * Compose a bar chart layout using native PptxGenJS charts.
 *
 * Structure:
 * - Title at top
 * - Native bar chart with automatic formatting
 * - Legend and data labels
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

  // Get chart data from stats, chartData, or features
  const rawData = slide.chartData || slide.stats?.map(s => ({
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

  // Convert to PptxGenJS chart series format
  const chartSeries: ChartSeries[] = [{
    name: slide.title || 'Data',
    labels: rawData.map(d => d.label),
    values: rawData.map(d => d.value),
  }];

  // Chart colors from palette
  const chartColors = [P.accent, P.primary, P.secondary, P.success, P.warning];

  // Chart position and size
  const chartX = SLIDE.MARGIN;
  const chartY = 1.2;
  const chartW = SLIDE.CONTENT_W;
  const chartH = 3.8;

  // Native bar chart element
  elements.push({
    id: id(),
    type: 'chart',
    x: chartX,
    y: chartY,
    w: chartW,
    h: chartH,
    props: {
      chartType: 'bar',
      data: chartSeries,
      chartColors: chartColors,
      barGrouping: 'clustered',
      showLegend: false,
      showValue: true,
      dataLabelPosition: 'outEnd',
      dataLabelFontSize: 11,
      dataLabelColor: P.text,
      dataLabelFontBold: true,
      barGapWidthPct: 50,
      catAxis: {
        gridLine: { style: 'none' },
      },
      valAxis: {
        gridLine: { color: 'e2e8f0', style: 'solid' },
      },
    } as ChartProps,
    semantic: { role: 'data_bar', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  return elements;
}
