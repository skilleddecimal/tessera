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
 * Compose a roadmap/timeline layout.
 *
 * Structure:
 * - Title at top
 * - Horizontal timeline with milestones
 * - Phase labels above the line
 * - Details below the line
 */
export function composeRoadmap(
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

  // Get roadmap data from steps, events, or features - normalize structure
  const rawMilestones = slide.events || slide.steps?.map(s => ({
    date: s.label,
    title: s.title,
    description: s.description || s.body,
  })) || slide.features?.map(f => ({
    date: f.icon,
    title: f.title,
    description: f.body,
  })) || [];

  const defaultMilestones = [
    { date: 'Q1 2024', title: 'Phase 1', description: 'Foundation & Setup' },
    { date: 'Q2 2024', title: 'Phase 2', description: 'Core Features' },
    { date: 'Q3 2024', title: 'Phase 3', description: 'Beta Launch' },
    { date: 'Q4 2024', title: 'Phase 4', description: 'Full Release' },
  ];

  const milestones = (rawMilestones.length > 0 ? rawMilestones : defaultMilestones).map(m => ({
    date: ('date' in m ? m.date : undefined) || ('label' in m ? (m as { label?: string }).label : undefined),
    title: 'title' in m ? m.title : undefined,
    description: ('description' in m ? m.description : undefined) || ('body' in m ? (m as { body?: string }).body : undefined),
  }));

  const timelineY = 2.5;
  const timelineX = SLIDE.MARGIN;
  const timelineW = SLIDE.CONTENT_W;
  const colors = [P.primary, P.accent, P.secondary, P.success];

  // Main timeline bar
  elements.push({
    id: id(),
    type: 'shape',
    x: timelineX,
    y: timelineY,
    w: timelineW,
    h: 0.12,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.06,
    } as ShapeProps,
    semantic: { role: 'timeline_bar', weight: 'decorative' },
  });

  // Progress fill (assuming current progress based on milestone count)
  const progressWidth = timelineW * 0.6; // 60% progress for demo
  elements.push({
    id: id(),
    type: 'shape',
    x: timelineX,
    y: timelineY,
    w: progressWidth,
    h: 0.12,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.accent,
      rectRadius: 0.06,
    } as ShapeProps,
    semantic: { role: 'timeline_progress', weight: 'decorative' },
  });

  // Milestones
  const segmentW = timelineW / milestones.length;

  milestones.forEach((milestone, i) => {
    const milestoneX = timelineX + i * segmentW + segmentW / 2;
    const color = colors[i % colors.length];
    const isPast = (i + 1) / milestones.length <= 0.6; // Based on progress

    // Milestone dot
    elements.push({
      id: id(),
      type: 'shape',
      x: milestoneX - 0.2,
      y: timelineY - 0.14,
      w: 0.4,
      h: 0.4,
      props: {
        shape: 'OVAL',
        fill: isPast ? color : P.cardBg,
        line: { color: color, width: 3 },
      } as ShapeProps,
      semantic: { role: 'milestone_marker', weight: 'secondary' },
    });

    // Checkmark for past milestones
    if (isPast) {
      elements.push({
        id: id(),
        type: 'text',
        x: milestoneX - 0.2,
        y: timelineY - 0.14,
        w: 0.4,
        h: 0.4,
        props: {
          content: '✓',
          fontSize: 14,
          fontFace: F.body,
          color: 'FFFFFF',
          bold: true,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'milestone_check', weight: 'decorative' },
      });
    }

    // Date label above
    elements.push({
      id: id(),
      type: 'text',
      x: milestoneX - segmentW / 2 + 0.1,
      y: timelineY - 0.8,
      w: segmentW - 0.2,
      h: 0.35,
      props: {
        content: milestone.date || `Phase ${i + 1}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'milestone_date', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i * 2 + 2 },
    });

    // Card below
    const cardY = timelineY + 0.5;
    const cardH = 1.4;
    const cardW = segmentW - 0.3;
    const cardX = milestoneX - cardW / 2;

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
        rectRadius: 0.08,
        line: { color: color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'milestone_card', weight: 'secondary' },
    });

    // Accent bar at top of card
    elements.push({
      id: id(),
      type: 'shape',
      x: cardX,
      y: cardY,
      w: cardW,
      h: 0.08,
      props: {
        shape: 'RECTANGLE',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'accent_bar', weight: 'decorative' },
    });

    // Title
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.1,
      y: cardY + 0.15,
      w: cardW - 0.2,
      h: 0.4,
      props: {
        content: milestone.title || '',
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'milestone_title', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.85, reading_order: i * 2 + 3 },
    });

    // Description
    if (milestone.description) {
      elements.push({
        id: id(),
        type: 'text',
        x: cardX + 0.1,
        y: cardY + 0.55,
        w: cardW - 0.2,
        h: cardH - 0.7,
        props: {
          content: milestone.description || '',
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'milestone_description', weight: 'tertiary' },
      });
    }
  });

  return elements;
}
