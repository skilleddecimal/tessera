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
 * Compose a KPI dashboard layout.
 *
 * Structure:
 * - Title at top
 * - Grid of 4-6 metric cards
 * - Each card has value, label, and trend indicator
 */
export function composeKpiDashboard(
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

  // Get KPIs from stats or features
  const kpis = slide.stats || slide.features?.map(f => ({
    value: f.title,
    label: f.body,
    trend: '+5%',
  })) || [
    { value: '$2.4M', label: 'Revenue', trend: '+12%' },
    { value: '847', label: 'New Users', trend: '+8%' },
    { value: '94%', label: 'Retention', trend: '+3%' },
    { value: '4.8', label: 'NPS Score', trend: '+0.2' },
    { value: '23ms', label: 'Latency', trend: '-15%' },
    { value: '99.9%', label: 'Uptime', trend: '0%' },
  ];

  const gridY = 1.3;
  const cols = kpis.length <= 4 ? 2 : 3;
  const rows = Math.ceil(kpis.length / cols);
  const cardW = (SLIDE.CONTENT_W - (cols - 1) * GAP.MD) / cols;
  const cardH = (3.8 - (rows - 1) * GAP.MD) / rows;

  kpis.slice(0, 6).forEach((kpi, i) => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    const cardX = SLIDE.MARGIN + col * (cardW + GAP.MD);
    const cardY = gridY + row * (cardH + GAP.MD);

    // Determine trend color
    const trendValue = parseFloat(kpi.trend?.replace(/[^-\d.]/g, '') || '0');
    const trendColor = trendValue > 0 ? P.success : trendValue < 0 ? P.danger : P.textMuted;
    const trendIcon = trendValue > 0 ? '↑' : trendValue < 0 ? '↓' : '→';

    // Card background
    elements.push({
      id: id(),
      type: 'shape',
      x: cardX,
      y: cardY,
      w: cardW,
      h: cardH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.1,
        line: { color: P.primary, width: 0 },
      } as ShapeProps,
      semantic: { role: 'kpi_card', weight: 'secondary' },
    });

    // Accent bar at top
    elements.push({
      id: id(),
      type: 'shape',
      x: cardX,
      y: cardY,
      w: cardW,
      h: 0.08,
      props: {
        shape: 'RECTANGLE',
        fill: P.accent,
      } as ShapeProps,
      semantic: { role: 'accent_bar', weight: 'decorative' },
    });

    // KPI value
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.15,
      y: cardY + 0.2,
      w: cardW - 0.3,
      h: cardH * 0.45,
      props: {
        content: kpi.value,
        fontSize: TYPE_SCALE.stat,
        fontFace: F.header,
        color: P.primary,
        bold: true,
        align: 'left',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'stat_value', weight: 'primary' },
      hierarchy: { depth: 1, visual_priority: 0.95, reading_order: i * 2 + 2 },
    });

    // KPI label
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.15,
      y: cardY + cardH * 0.55,
      w: cardW - 0.3,
      h: cardH * 0.2,
      props: {
        content: kpi.label,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'stat_label', weight: 'tertiary' },
    });

    // Trend indicator
    if (kpi.trend) {
      elements.push({
        id: id(),
        type: 'text',
        x: cardX + cardW - 1,
        y: cardY + cardH * 0.55,
        w: 0.85,
        h: cardH * 0.2,
        props: {
          content: `${trendIcon} ${kpi.trend}`,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: trendColor,
          bold: true,
          align: 'right',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'trend_indicator', weight: 'tertiary' },
      });
    }
  });

  return elements;
}
