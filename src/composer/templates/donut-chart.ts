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
 * Compose a donut chart layout with center label.
 */
export function composeDonutChart(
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

  const chartData = slide.chartData || slide.stats?.map(s => ({
    label: s.label,
    value: parseFloat(s.value.replace(/[^-\d.]/g, '')) || 0,
  })) || [
    { label: 'Complete', value: 75 },
    { label: 'Remaining', value: 25 },
  ];

  const total = chartData.reduce((sum, d) => sum + d.value, 0);
  const colors = [P.success, P.textMuted, P.accent, P.warning];
  const centerX = SLIDE.MARGIN + 2.8;
  const centerY = 2.8;
  const outerR = 1.6;
  const innerR = 1.0;

  // Outer ring (segments represented as dots)
  let currentAngle = 0;
  chartData.slice(0, 4).forEach((data, i) => {
    const percentage = (data.value / total) * 100;
    const segmentAngle = (percentage / 100) * 360;
    const midAngle = ((currentAngle + segmentAngle / 2) * Math.PI) / 180 - Math.PI / 2;
    const dotX = centerX + (outerR - 0.3) * Math.cos(midAngle);
    const dotY = centerY + (outerR - 0.3) * Math.sin(midAngle);

    elements.push({
      id: id(),
      type: 'shape',
      x: dotX - 0.25,
      y: dotY - 0.25,
      w: 0.5,
      h: 0.5,
      props: { shape: 'OVAL', fill: colors[i % colors.length] } as ShapeProps,
      semantic: { role: 'segment_indicator', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: dotX - 0.25,
      y: dotY - 0.15,
      w: 0.5,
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
      semantic: { role: 'percentage', weight: 'tertiary' },
    });

    currentAngle += segmentAngle;
  });

  // Outer circle
  elements.push({
    id: id(),
    type: 'shape',
    x: centerX - outerR,
    y: centerY - outerR,
    w: outerR * 2,
    h: outerR * 2,
    props: {
      shape: 'OVAL',
      fill: P.cardBg,
      line: { color: colors[0], width: 20 },
    } as ShapeProps,
    semantic: { role: 'donut_outer', weight: 'secondary' },
  });

  // Inner circle (hole)
  elements.push({
    id: id(),
    type: 'shape',
    x: centerX - innerR,
    y: centerY - innerR,
    w: innerR * 2,
    h: innerR * 2,
    props: { shape: 'OVAL', fill: P.background } as ShapeProps,
    semantic: { role: 'donut_hole', weight: 'decorative' },
  });

  // Center value
  const mainValue = chartData[0]?.value || 0;
  elements.push({
    id: id(),
    type: 'text',
    x: centerX - innerR,
    y: centerY - 0.4,
    w: innerR * 2,
    h: 0.8,
    props: {
      content: `${Math.round((mainValue / total) * 100)}%`,
      fontSize: TYPE_SCALE.stat,
      fontFace: F.header,
      color: P.primary,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'center_value', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 1.0, reading_order: 2 },
  });

  // Center label
  elements.push({
    id: id(),
    type: 'text',
    x: centerX - innerR,
    y: centerY + 0.3,
    w: innerR * 2,
    h: 0.4,
    props: {
      content: chartData[0]?.label || 'Complete',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'center_label', weight: 'secondary' },
  });

  // Legend
  const legendX = SLIDE.MARGIN + 5.5;
  const legendY = 1.6;

  chartData.forEach((data, i) => {
    const itemY = legendY + i * 0.6;
    const color = colors[i % colors.length];

    elements.push({
      id: id(),
      type: 'shape',
      x: legendX,
      y: itemY + 0.1,
      w: 0.3,
      h: 0.3,
      props: { shape: 'OVAL', fill: color } as ShapeProps,
      semantic: { role: 'legend_swatch', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: legendX + 0.45,
      y: itemY,
      w: 2.5,
      h: 0.5,
      props: {
        content: `${data.label}: ${data.value}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'legend_item', weight: 'tertiary' },
    });
  });

  return elements;
}
