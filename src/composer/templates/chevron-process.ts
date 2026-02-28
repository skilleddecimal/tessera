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
 * Compose a chevron process diagram layout.
 *
 * Structure:
 * - Title at top
 * - Arrow-shaped chevrons flowing left to right
 * - Labels on each chevron
 */
export function composeChevronProcess(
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
    icon: f.icon,
  })) || [];

  const defaultSteps = [
    { title: 'Research', body: 'Gather insights' },
    { title: 'Plan', body: 'Define strategy' },
    { title: 'Execute', body: 'Take action' },
    { title: 'Measure', body: 'Track results' },
    { title: 'Optimize', body: 'Improve process' },
  ];

  const steps = (rawSteps.length > 0 ? rawSteps : defaultSteps).map(s => ({
    title: ('title' in s ? s.title : undefined) || ('label' in s ? (s as { label?: string }).label : undefined),
    body: ('body' in s ? s.body : undefined) || ('description' in s ? (s as { description?: string }).description : undefined),
    icon: 'icon' in s ? s.icon : undefined,
  }));

  const chevronY = 2.0;
  const chevronH = 1.2;
  const chevronW = SLIDE.CONTENT_W / steps.length;
  const arrowPoint = 0.3; // How much the chevron point extends
  const colors = [P.primary, P.accent, P.secondary, P.success, P.warning];

  steps.forEach((step, i) => {
    const chevronX = SLIDE.MARGIN + i * chevronW;
    const color = colors[i % colors.length];
    const isFirst = i === 0;
    const isLast = i === steps.length - 1;

    // Chevron shape (approximated with rounded rectangle)
    // In reality, we'd need a custom polygon, but we'll use a visual approximation
    elements.push({
      id: id(),
      type: 'shape',
      x: chevronX + (isFirst ? 0 : -arrowPoint / 2),
      y: chevronY,
      w: chevronW + arrowPoint,
      h: chevronH,
      props: {
        shape: 'CHEVRON',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'chevron_shape', weight: 'secondary' },
    });

    // Step number
    elements.push({
      id: id(),
      type: 'text',
      x: chevronX + 0.15,
      y: chevronY + 0.1,
      w: chevronW - 0.3,
      h: 0.35,
      props: {
        content: String(i + 1),
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: 'FFFFFF',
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
      x: chevronX + 0.15,
      y: chevronY + 0.4,
      w: chevronW - 0.3,
      h: 0.4,
      props: {
        content: step.title || `Step ${i + 1}`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'step_title', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Step description
    if (step.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: chevronX + 0.15,
        y: chevronY + 0.75,
        w: chevronW - 0.3,
        h: 0.35,
        props: {
          content: step.body || '',
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: 'FFFFFF',
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'step_description', weight: 'tertiary' },
      });
    }

    // Arrow connector between chevrons (using text arrow)
    if (!isLast) {
      elements.push({
        id: id(),
        type: 'text',
        x: chevronX + chevronW - 0.15,
        y: chevronY + chevronH / 2 - 0.2,
        w: 0.3,
        h: 0.4,
        props: {
          content: '→',
          fontSize: 20,
          fontFace: F.header,
          color: P.cardBg,
          bold: true,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'flow_indicator', weight: 'decorative' },
      });
    }
  });

  // Additional details below each step
  const detailsY = chevronY + chevronH + 0.4;

  steps.forEach((step, i) => {
    const detailX = SLIDE.MARGIN + i * chevronW;
    const color = colors[i % colors.length];

    // Detail card
    elements.push({
      id: id(),
      type: 'shape',
      x: detailX + 0.1,
      y: detailsY,
      w: chevronW - 0.2,
      h: 1.0,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.06,
        line: { color: color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'detail_card', weight: 'tertiary' },
    });

    // Icon or number
    elements.push({
      id: id(),
      type: 'text',
      x: detailX + 0.15,
      y: detailsY + 0.1,
      w: chevronW - 0.3,
      h: 0.4,
      props: {
        content: step.icon || '📋',
        fontSize: 24,
        fontFace: F.body,
        color: color,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'detail_icon', weight: 'decorative' },
    });

    // Detail text
    elements.push({
      id: id(),
      type: 'text',
      x: detailX + 0.15,
      y: detailsY + 0.5,
      w: chevronW - 0.3,
      h: 0.4,
      props: {
        content: `Key actions for ${step.title || `Step ${i + 1}`}`,
        fontSize: 9,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'detail_text', weight: 'tertiary' },
    });
  });

  return elements;
}
