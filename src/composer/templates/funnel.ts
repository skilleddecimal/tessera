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
 * Compose a funnel diagram layout.
 *
 * Structure:
 * - Title at top
 * - Narrowing trapezoid stages from top to bottom
 * - Labels on each stage
 */
export function composeFunnel(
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

  // Get funnel stages from steps or features - normalize to common structure
  const rawStages = slide.steps || slide.features?.map(f => ({ title: f.title, body: f.body })) || [];

  const defaultStages = [
    { title: 'Awareness', body: '1,000 visitors' },
    { title: 'Interest', body: '500 leads' },
    { title: 'Decision', body: '100 opportunities' },
    { title: 'Action', body: '25 customers' },
  ];

  const stages = (rawStages.length > 0 ? rawStages : defaultStages).map(s => ({
    title: ('title' in s ? s.title : undefined) || ('label' in s ? (s as { label?: string }).label : undefined),
    body: ('body' in s ? s.body : undefined) || ('description' in s ? (s as { description?: string }).description : undefined),
  }));

  const funnelY = 1.3;
  const funnelH = 3.8;
  const stageH = (funnelH - (stages.length - 1) * GAP.SM) / stages.length;
  const maxWidth = SLIDE.CONTENT_W * 0.8;
  const minWidth = SLIDE.CONTENT_W * 0.3;
  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;

  // Color gradient for funnel (from accent to success)
  const colors = [P.primary, P.accent, P.secondary, P.success];

  stages.forEach((stage, i) => {
    const progress = i / Math.max(stages.length - 1, 1);
    const stageW = maxWidth - progress * (maxWidth - minWidth);
    const stageX = centerX - stageW / 2;
    const stageY = funnelY + i * (stageH + GAP.SM);
    const color = colors[i % colors.length];

    // Stage shape (trapezoid approximated with rounded rect)
    elements.push({
      id: id(),
      type: 'shape',
      x: stageX,
      y: stageY,
      w: stageW,
      h: stageH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: color,
        rectRadius: 0.06,
      } as ShapeProps,
      semantic: { role: 'diagram_node', weight: 'secondary' },
    });

    // Stage title
    elements.push({
      id: id(),
      type: 'text',
      x: stageX + 0.15,
      y: stageY,
      w: stageW - 0.3,
      h: stageH * 0.55,
      props: {
        content: stage.title || `Stage ${i + 1}`,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'node_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9 - i * 0.1, reading_order: i * 2 + 2 },
    });

    // Stage value/description
    if (stage.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: stageX + 0.15,
        y: stageY + stageH * 0.5,
        w: stageW - 0.3,
        h: stageH * 0.45,
        props: {
          content: stage.body || '',
          fontSize: TYPE_SCALE.body_small,
          fontFace: F.body,
          color: 'FFFFFF',
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'supporting_text', weight: 'tertiary' },
      });
    }
  });

  return elements;
}
