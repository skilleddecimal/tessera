import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
  ConnectorProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Compose a cycle diagram layout.
 *
 * Structure:
 * - Title at top
 * - Circular arrangement of connected nodes
 * - Arrows showing flow direction
 */
export function composeCycleDiagram(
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

  // Get cycle stages from steps or features - normalize to common structure
  const rawStages = slide.steps || slide.features?.map(f => ({
    title: f.title,
    body: f.body,
    icon: f.icon,
  })) || [];

  const defaultStages = [
    { title: 'Plan', body: 'Define goals' },
    { title: 'Do', body: 'Execute tasks' },
    { title: 'Check', body: 'Review results' },
    { title: 'Act', body: 'Improve process' },
  ];

  const stages = (rawStages.length > 0 ? rawStages : defaultStages).map(s => ({
    title: ('title' in s ? s.title : undefined) || ('label' in s ? (s as { label?: string }).label : undefined),
    body: ('body' in s ? s.body : undefined) || ('description' in s ? (s as { description?: string }).description : undefined),
    icon: 'icon' in s ? s.icon : undefined,
  }));

  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  const centerY = 2.9;
  const radius = 1.5;
  const nodeRadius = 0.65;
  const colors = [P.primary, P.accent, P.secondary, P.success, P.warning];

  // Draw nodes in a circle
  stages.forEach((stage, i) => {
    const angle = (i / stages.length) * 2 * Math.PI - Math.PI / 2; // Start from top
    const nodeX = centerX + radius * Math.cos(angle);
    const nodeY = centerY + radius * Math.sin(angle);
    const color = colors[i % colors.length];

    // Node circle
    elements.push({
      id: id(),
      type: 'shape',
      x: nodeX - nodeRadius,
      y: nodeY - nodeRadius,
      w: nodeRadius * 2,
      h: nodeRadius * 2,
      props: {
        shape: 'OVAL',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'diagram_node', weight: 'secondary' },
    });

    // Stage number
    elements.push({
      id: id(),
      type: 'text',
      x: nodeX - nodeRadius,
      y: nodeY - nodeRadius * 0.6,
      w: nodeRadius * 2,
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

    // Stage title
    elements.push({
      id: id(),
      type: 'text',
      x: nodeX - nodeRadius,
      y: nodeY - 0.1,
      w: nodeRadius * 2,
      h: 0.45,
      props: {
        content: stage.title || `Step ${i + 1}`,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'node_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Arrow to next node
    const nextIdx = (i + 1) % stages.length;
    const nextAngle = (nextIdx / stages.length) * 2 * Math.PI - Math.PI / 2;
    const nextNodeX = centerX + radius * Math.cos(nextAngle);
    const nextNodeY = centerY + radius * Math.sin(nextAngle);

    // Calculate arrow position (from edge of current node to edge of next)
    const arrowStartX = nodeX + nodeRadius * Math.cos(angle + Math.PI / stages.length);
    const arrowStartY = nodeY + nodeRadius * Math.sin(angle + Math.PI / stages.length);
    const arrowEndX = nextNodeX - nodeRadius * Math.cos(nextAngle - Math.PI / stages.length);
    const arrowEndY = nextNodeY - nodeRadius * Math.sin(nextAngle - Math.PI / stages.length);

    // Curved arrow approximation using connector
    elements.push({
      id: id(),
      type: 'connector',
      x: Math.min(arrowStartX, arrowEndX),
      y: Math.min(arrowStartY, arrowEndY),
      w: Math.abs(arrowEndX - arrowStartX) + 0.1,
      h: Math.abs(arrowEndY - arrowStartY) + 0.1,
      props: {
        style: 'solid',
        color: P.textMuted,
        weight: 2,
        arrowEnd: true,
      } as ConnectorProps,
      semantic: { role: 'flow_arrow', weight: 'decorative' },
    });
  });

  // Center label (optional - process name)
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'shape',
      x: centerX - 0.6,
      y: centerY - 0.4,
      w: 1.2,
      h: 0.8,
      props: {
        shape: 'OVAL',
        fill: P.cardBg,
        line: { color: P.textMuted, width: 1 },
      } as ShapeProps,
      semantic: { role: 'center_label_bg', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: centerX - 0.6,
      y: centerY - 0.25,
      w: 1.2,
      h: 0.5,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'center_label', weight: 'secondary' },
    });
  }

  return elements;
}
