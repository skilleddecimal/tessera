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
 * Compose a pie chart layout using native PptxGenJS charts.
 *
 * Structure:
 * - Title at top
 * - Native pie chart with automatic slices
 * - Legend with percentages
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
  const rawData = slide.chartData || slide.stats?.map(s => ({
    label: s.label,
    value: parseFloat(s.value.replace(/[^-\d.]/g, '')) || 0,
  })) || [
    { label: 'Product A', value: 35 },
    { label: 'Product B', value: 25 },
    { label: 'Product C', value: 20 },
    { label: 'Product D', value: 15 },
    { label: 'Other', value: 5 },
  ];

  // Convert to PptxGenJS pie chart format
  // Pie charts need one series per slice with single value
  const chartSeries: ChartSeries[] = rawData.map(d => ({
    name: d.label,
    labels: ['Value'],
    values: [d.value],
  }));

  // Chart colors from palette
  const chartColors = [P.primary, P.accent, P.secondary, P.success, P.warning, P.danger];

  // Chart position and size
  const chartX = SLIDE.MARGIN;
  const chartY = 1.2;
  const chartW = 8;
  const chartH = 4;

  // Native pie chart element
  elements.push({
    id: id(),
    type: 'chart',
    x: chartX,
    y: chartY,
    w: chartW,
    h: chartH,
    props: {
      chartType: 'pie',
      data: chartSeries,
      chartColors: chartColors,
      showLegend: true,
      legendPos: 'right',
      showPercent: true,
      showValue: false,
      showLeaderLines: true,
    } as ChartProps,
    semantic: { role: 'segment_indicator', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  return elements;
}
