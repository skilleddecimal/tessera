import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { weightedSplit } from '../algorithms/weighted-split.js';
import { composeGraph } from '../../graph-engine/index.js';

/**
 * Compose a diagram with context layout.
 *
 * Structure:
 * - Title at top
 * - Left side: Diagram area (60%)
 * - Right side: Context/description (40%)
 */
export function composeDiagramWithContext(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // ELEMENT 1: Title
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
      semantic: {
        role: 'slide_title',
        weight: 'primary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 1.0,
        reading_order: 1,
      },
    });
  }

  // Split content area
  const contentY = 1.3;
  const contentH = 3.8;
  const split = weightedSplit(0.6, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.LG);
  const diagramZone = split.left;
  const contextZone = split.right;

  // DIAGRAM AREA
  const graph = slide.graph;

  if (graph && graph.nodes && graph.nodes.length > 0) {
    // Use graph engine for automatic layout within the diagram zone
    const graphElements = composeGraph(
      graph,
      meta,
      diagramZone.x,
      contentY,
      diagramZone.w,
      contentH
    );
    elements.push(...graphElements);
  } else {
    // Placeholder diagram
    elements.push({
      id: id(),
      type: 'shape',
      x: diagramZone.x,
      y: contentY,
      w: diagramZone.w,
      h: contentH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        line: {
          color: P.textMuted,
          width: 1,
          dashType: 'dashed',
        },
        rectRadius: 0.1,
      } as ShapeProps,
      semantic: {
        role: 'placeholder',
        weight: 'decorative',
      },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: diagramZone.x,
      y: contentY + contentH / 2 - 0.2,
      w: diagramZone.w,
      h: 0.4,
      props: {
        content: '[Diagram]',
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'placeholder_text',
        weight: 'tertiary',
      },
    });
  }

  // CONTEXT AREA
  // Context background
  elements.push({
    id: id(),
    type: 'shape',
    x: contextZone.x,
    y: contentY,
    w: contextZone.w,
    h: contentH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.08,
    } as ShapeProps,
    semantic: {
      role: 'container',
      weight: 'decorative',
    },
  });

  // Context heading
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: contextZone.x + 0.2,
      y: contentY + 0.2,
      w: contextZone.w - 0.4,
      h: 0.4,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'context_heading',
        weight: 'secondary',
      },
    });
  }

  // Context body text
  if (slide.body) {
    const bodyH = Math.max(0.3, contentH - 1.0);
    elements.push({
      id: id(),
      type: 'text',
      x: contextZone.x + 0.2,
      y: contentY + 0.7,
      w: Math.max(0.5, contextZone.w - 0.4),
      h: bodyH,
      props: {
        content: slide.body,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
        lineSpacingMultiple: 1.3,
      } as TextProps,
      semantic: {
        role: 'context_body',
        weight: 'tertiary',
      },
    });
  }

  // Context features/bullets
  const features = slide.features || [];
  if (features.length > 0 && !slide.body) {
    const bulletY = contentY + 0.7;
    const bulletH = 0.5;

    for (let i = 0; i < Math.min(features.length, 5); i++) {
      const feature = features[i];
      elements.push({
        id: id(),
        type: 'text',
        x: contextZone.x + 0.2,
        y: bulletY + (i * bulletH),
        w: contextZone.w - 0.4,
        h: bulletH,
        props: {
          content: `• ${feature.title}`,
          fontSize: TYPE_SCALE.body_small,
          fontFace: F.body,
          color: P.text,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'context_bullet',
          weight: 'tertiary',
          group_id: 'context_features',
          group_position: i + 1,
        },
      });
    }
  }

  return elements;
}
