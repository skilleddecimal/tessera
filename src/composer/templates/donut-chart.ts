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
 * Compose a donut chart layout using native PptxGenJS charts.
 *
 * Structure:
 * - Title at top
 * - Native doughnut chart with hole in center
 * - Legend showing values
 */
export function composeDonutChart(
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
    { label: 'Complete', value: 75 },
    { label: 'Remaining', value: 25 },
  ];

  // Convert to PptxGenJS doughnut chart format
  // Doughnut charts need one series per slice with single value
  const chartSeries: ChartSeries[] = rawData.map(d => ({
    name: d.label,
    labels: ['Value'],
    values: [d.value],
  }));

  // Chart colors from palette - use success for completion, muted for remaining
  const chartColors = [P.success, P.textMuted, P.accent, P.warning, P.primary];

  // Chart position and size
  const chartX = SLIDE.MARGIN;
  const chartY = 1.2;
  const chartW = 8;
  const chartH = 4;

  // Native doughnut chart element
  elements.push({
    id: id(),
    type: 'chart',
    x: chartX,
    y: chartY,
    w: chartW,
    h: chartH,
    props: {
      chartType: 'doughnut',
      data: chartSeries,
      chartColors: chartColors,
      showLegend: true,
      legendPos: 'right',
      showPercent: true,
      holeSize: 50,
    } as ChartProps,
    semantic: { role: 'donut_outer', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 0.9, reading_order: 2 },
  });

  return elements;
}
