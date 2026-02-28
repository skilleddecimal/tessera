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
 * Compose a Risk Matrix (Impact vs Likelihood) layout.
 *
 * Structure:
 * - Title at top
 * - 3x3 or 5x5 grid with color-coded risk levels
 * - Risk items plotted on the matrix
 */
export function composeRiskMatrix(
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

  const gridSize = 3; // 3x3 matrix
  const gridX = SLIDE.MARGIN + 0.8;
  const gridY = 1.5;
  const gridW = 6.0;
  const gridH = 3.5;
  const cellW = gridW / gridSize;
  const cellH = gridH / gridSize;

  // Risk level colors (green -> yellow -> red based on position)
  const getRiskColor = (row: number, col: number): string => {
    const riskLevel = row + col; // 0-4 scale
    if (riskLevel <= 1) return P.success;      // Low risk (green)
    if (riskLevel <= 2) return P.warning;      // Medium risk (yellow)
    if (riskLevel <= 3) return '#FF8C00';      // High risk (orange)
    return P.danger;                            // Critical risk (red)
  };

  // Draw grid cells
  for (let row = 0; row < gridSize; row++) {
    for (let col = 0; col < gridSize; col++) {
      const cellX = gridX + col * cellW;
      const cellY = gridY + (gridSize - 1 - row) * cellH; // Flip Y so high is at top
      const color = getRiskColor(row, col);

      elements.push({
        id: id(),
        type: 'shape',
        x: cellX,
        y: cellY,
        w: cellW - 0.05,
        h: cellH - 0.05,
        props: {
          shape: 'RECTANGLE',
          fill: color,
          opacity: 0.3,
          line: { color: color, width: 1 },
        } as ShapeProps,
        semantic: { role: 'grid_background', weight: 'decorative' },
      });
    }
  }

  // Y-axis label (Impact)
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN - 0.1,
    y: gridY + gridH / 2 - 0.5,
    w: 0.8,
    h: 1.0,
    props: {
      content: 'Impact',
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'secondary' },
  });

  // Y-axis levels
  const yLabels = ['Low', 'Medium', 'High'];
  yLabels.forEach((label, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.1,
      y: gridY + (gridSize - 1 - i) * cellH + cellH / 2 - 0.15,
      w: 0.65,
      h: 0.3,
      props: {
        content: label,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'right',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'axis_label', weight: 'tertiary' },
    });
  });

  // X-axis label (Likelihood)
  elements.push({
    id: id(),
    type: 'text',
    x: gridX + gridW / 2 - 0.75,
    y: gridY + gridH + 0.3,
    w: 1.5,
    h: 0.4,
    props: {
      content: 'Likelihood',
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'axis_label', weight: 'secondary' },
  });

  // X-axis levels
  const xLabels = ['Low', 'Medium', 'High'];
  xLabels.forEach((label, i) => {
    elements.push({
      id: id(),
      type: 'text',
      x: gridX + i * cellW + cellW / 2 - 0.4,
      y: gridY + gridH + 0.05,
      w: 0.8,
      h: 0.3,
      props: {
        content: label,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'axis_label', weight: 'tertiary' },
    });
  });

  // Plot risk items from features
  const risks = slide.features || [
    { title: 'R1', body: 'Data breach' },
    { title: 'R2', body: 'System outage' },
    { title: 'R3', body: 'Compliance issue' },
  ];

  // Default positions for demo (distribute across matrix)
  const defaultPositions = [
    { row: 2, col: 2 }, // High impact, high likelihood
    { row: 1, col: 2 }, // Medium impact, high likelihood
    { row: 2, col: 0 }, // High impact, low likelihood
    { row: 0, col: 1 }, // Low impact, medium likelihood
    { row: 1, col: 1 }, // Medium impact, medium likelihood
  ];

  risks.slice(0, 5).forEach((risk, i) => {
    const pos = defaultPositions[i % defaultPositions.length];
    const riskX = gridX + pos.col * cellW + cellW / 2 - 0.35;
    const riskY = gridY + (gridSize - 1 - pos.row) * cellH + cellH / 2 - 0.35;
    const riskColor = getRiskColor(pos.row, pos.col);

    // Risk marker
    elements.push({
      id: id(),
      type: 'shape',
      x: riskX,
      y: riskY,
      w: 0.7,
      h: 0.7,
      props: {
        shape: 'OVAL',
        fill: riskColor,
        line: { color: 'FFFFFF', width: 2 },
      } as ShapeProps,
      semantic: { role: 'data_point', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: riskX,
      y: riskY,
      w: 0.7,
      h: 0.7,
      props: {
        content: risk.title,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'data_value', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });
  });

  // Legend
  const legendX = gridX + gridW + 0.3;
  const legendY = gridY;
  const legendColors = [
    { color: P.success, label: 'Low Risk' },
    { color: P.warning, label: 'Medium Risk' },
    { color: '#FF8C00', label: 'High Risk' },
    { color: P.danger, label: 'Critical' },
  ];

  elements.push({
    id: id(),
    type: 'text',
    x: legendX,
    y: legendY,
    w: 1.5,
    h: 0.35,
    props: {
      content: 'Risk Levels',
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: P.text,
      bold: true,
      align: 'left',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'legend_label', weight: 'secondary' },
  });

  legendColors.forEach((item, i) => {
    elements.push({
      id: id(),
      type: 'shape',
      x: legendX,
      y: legendY + 0.4 + i * 0.4,
      w: 0.25,
      h: 0.25,
      props: {
        shape: 'RECTANGLE',
        fill: item.color,
      } as ShapeProps,
      semantic: { role: 'legend_swatch', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: legendX + 0.35,
      y: legendY + 0.4 + i * 0.4,
      w: 1.1,
      h: 0.25,
      props: {
        content: item.label,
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
