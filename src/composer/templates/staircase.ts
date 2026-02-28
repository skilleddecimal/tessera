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
 * Compose a staircase diagram layout.
 *
 * Structure:
 * - Title at top
 * - Ascending steps from bottom-left to top-right
 * - Labels on each step
 */
export function composeStaircase(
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

  // Get steps data - normalize to common structure
  const rawSteps = slide.steps || slide.features?.map(f => ({
    title: f.title,
    body: f.body,
  })) || [];

  const defaultSteps = [
    { title: 'Foundation', body: 'Build the base' },
    { title: 'Growth', body: 'Expand capabilities' },
    { title: 'Maturity', body: 'Optimize processes' },
    { title: 'Excellence', body: 'Achieve mastery' },
  ];

  const steps = (rawSteps.length > 0 ? rawSteps : defaultSteps).map(s => ({
    title: ('title' in s ? s.title : undefined) || ('label' in s ? (s as { label?: string }).label : undefined),
    body: ('body' in s ? s.body : undefined) || ('description' in s ? (s as { description?: string }).description : undefined),
  }));

  const stairsY = 1.4;
  const stairsH = 3.5;
  const stairsW = SLIDE.CONTENT_W - 0.5;
  const stepW = stairsW / steps.length;
  const stepH = stairsH / steps.length;
  const colors = [P.primary, P.accent, P.secondary, P.success];

  // Draw steps from bottom-left to top-right
  steps.forEach((step, i) => {
    const stepX = SLIDE.MARGIN + i * stepW;
    const stepY = stairsY + stairsH - (i + 1) * stepH;
    const color = colors[i % colors.length];

    // Step platform (horizontal part)
    elements.push({
      id: id(),
      type: 'shape',
      x: stepX,
      y: stepY + stepH - 0.5,
      w: stepW + 0.1,
      h: 0.5,
      props: {
        shape: 'RECTANGLE',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'step_platform', weight: 'secondary' },
    });

    // Step riser (vertical part)
    if (i > 0) {
      elements.push({
        id: id(),
        type: 'shape',
        x: stepX - 0.05,
        y: stepY + stepH - 0.5,
        w: 0.15,
        h: stepH,
        props: {
          shape: 'RECTANGLE',
          fill: color,
          opacity: 0.8,
        } as ShapeProps,
        semantic: { role: 'step_riser', weight: 'decorative' },
      });
    }

    // Step number circle
    elements.push({
      id: id(),
      type: 'shape',
      x: stepX + stepW / 2 - 0.25,
      y: stepY + stepH - 0.9,
      w: 0.5,
      h: 0.5,
      props: {
        shape: 'OVAL',
        fill: 'FFFFFF',
        line: { color: color, width: 3 },
      } as ShapeProps,
      semantic: { role: 'step_number_bg', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: stepX + stepW / 2 - 0.25,
      y: stepY + stepH - 0.9,
      w: 0.5,
      h: 0.5,
      props: {
        content: String(i + 1),
        fontSize: 18,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'step_number', weight: 'secondary' },
    });

    // Step title
    elements.push({
      id: id(),
      type: 'text',
      x: stepX + 0.1,
      y: stepY + stepH - 1.5,
      w: stepW - 0.2,
      h: 0.4,
      props: {
        content: step.title || `Step ${i + 1}`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'step_title', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Step description
    if (step.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: stepX + 0.1,
        y: stepY + stepH - 1.1,
        w: stepW - 0.2,
        h: 0.35,
        props: {
          content: step.body || '',
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'step_description', weight: 'tertiary' },
      });
    }
  });

  // Growth arrow on the right
  const arrowX = SLIDE.MARGIN + stairsW + 0.2;
  const arrowY = stairsY + stairsH - 0.5;

  elements.push({
    id: id(),
    type: 'text',
    x: arrowX,
    y: stairsY,
    w: 0.5,
    h: stairsH,
    props: {
      content: '↑',
      fontSize: 48,
      fontFace: F.header,
      color: P.success,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'growth_arrow', weight: 'decorative' },
  });

  return elements;
}
