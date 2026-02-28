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
 * Compose a Gantt chart layout.
 *
 * Structure:
 * - Title at top
 * - Task list on left
 * - Time bars on right
 * - Timeline header
 */
export function composeGanttChart(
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

  // Get Gantt data
  const tasks = slide.ganttTasks || slide.steps?.map((s, i) => ({
    name: s.title || s.label || `Task ${i + 1}`,
    start: i * 2,
    duration: 2 + (i % 3),
    progress: Math.min(100, i * 30),
  })) || [
    { name: 'Planning', start: 0, duration: 2, progress: 100 },
    { name: 'Design', start: 1, duration: 3, progress: 100 },
    { name: 'Development', start: 3, duration: 4, progress: 60 },
    { name: 'Testing', start: 6, duration: 2, progress: 20 },
    { name: 'Deployment', start: 7, duration: 1, progress: 0 },
  ];

  const timeUnits = slide.ganttTimeUnits || ['Week 1', 'Week 2', 'Week 3', 'Week 4', 'Week 5', 'Week 6', 'Week 7', 'Week 8'];
  const totalUnits = timeUnits.length;

  const chartY = 1.2;
  const labelW = 1.8;
  const chartX = SLIDE.MARGIN + labelW + GAP.SM;
  const chartW = SLIDE.CONTENT_W - labelW - GAP.SM;
  const rowH = 0.55;
  const headerH = 0.4;
  const unitW = chartW / totalUnits;
  const colors = [P.primary, P.accent, P.secondary, P.success, P.warning];

  // Background
  elements.push({
    id: id(),
    type: 'shape',
    x: SLIDE.MARGIN,
    y: chartY,
    w: SLIDE.CONTENT_W,
    h: headerH + tasks.length * rowH + 0.1,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.08,
    } as ShapeProps,
    semantic: { role: 'chart_background', weight: 'decorative' },
  });

  // Timeline header
  timeUnits.forEach((unit, i) => {
    const unitX = chartX + i * unitW;

    // Vertical grid line
    elements.push({
      id: id(),
      type: 'shape',
      x: unitX,
      y: chartY + headerH,
      w: 0.01,
      h: tasks.length * rowH,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
        opacity: 0.2,
      } as ShapeProps,
      semantic: { role: 'grid_line', weight: 'decorative' },
    });

    // Header label
    elements.push({
      id: id(),
      type: 'text',
      x: unitX,
      y: chartY,
      w: unitW,
      h: headerH,
      props: {
        content: unit,
        fontSize: 9,
        fontFace: F.header,
        color: P.textMuted,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'time_header', weight: 'tertiary' },
    });
  });

  // Tasks
  tasks.slice(0, 8).forEach((task, i) => {
    const rowY = chartY + headerH + i * rowH;
    const color = colors[i % colors.length];

    // Alternating row background
    if (i % 2 === 1) {
      elements.push({
        id: id(),
        type: 'shape',
        x: SLIDE.MARGIN,
        y: rowY,
        w: SLIDE.CONTENT_W,
        h: rowH,
        props: {
          shape: 'RECTANGLE',
          fill: P.textMuted,
          opacity: 0.05,
        } as ShapeProps,
        semantic: { role: 'row_background', weight: 'decorative' },
      });
    }

    // Task label
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 0.1,
      y: rowY,
      w: labelW - 0.2,
      h: rowH,
      props: {
        content: task.name,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'task_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Task bar
    const barX = chartX + task.start * unitW;
    const barW = task.duration * unitW - 0.1;
    const barH = rowH - 0.15;
    const barY = rowY + (rowH - barH) / 2;

    // Bar background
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
        opacity: 0.3,
        rectRadius: 0.08,
      } as ShapeProps,
      semantic: { role: 'task_bar_bg', weight: 'secondary' },
    });

    // Progress fill
    const progressW = barW * (task.progress / 100);
    if (progressW > 0) {
      elements.push({
        id: id(),
        type: 'shape',
        x: barX,
        y: barY,
        w: progressW,
        h: barH,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: color,
          rectRadius: 0.08,
        } as ShapeProps,
        semantic: { role: 'task_progress', weight: 'secondary' },
      });
    }

    // Progress text
    elements.push({
      id: id(),
      type: 'text',
      x: barX,
      y: barY,
      w: barW,
      h: barH,
      props: {
        content: `${task.progress}%`,
        fontSize: 9,
        fontFace: F.body,
        color: task.progress > 50 ? 'FFFFFF' : color,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'task_progress_text', weight: 'tertiary' },
    });
  });

  // Today marker (assuming week 5)
  const todayUnit = 4.5;
  const todayX = chartX + todayUnit * unitW;

  elements.push({
    id: id(),
    type: 'shape',
    x: todayX - 0.02,
    y: chartY,
    w: 0.04,
    h: headerH + tasks.length * rowH,
    props: {
      shape: 'RECTANGLE',
      fill: P.danger,
    } as ShapeProps,
    semantic: { role: 'today_marker', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: todayX - 0.3,
    y: chartY - 0.25,
    w: 0.6,
    h: 0.2,
    props: {
      content: 'Today',
      fontSize: 8,
      fontFace: F.header,
      color: P.danger,
      bold: true,
      align: 'center',
      valign: 'bottom',
    } as TextProps,
    semantic: { role: 'today_label', weight: 'decorative' },
  });

  return elements;
}
