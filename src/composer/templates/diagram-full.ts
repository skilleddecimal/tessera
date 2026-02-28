import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { composeGraph } from '../../graph-engine/index.js';

/**
 * Compose a full diagram layout (diagram takes full slide).
 *
 * Structure:
 * - Small title bar at top
 * - Full-width diagram area
 * - Uses dagre for automatic graph layout
 */
export function composeDiagramFull(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // ELEMENT 1: Compact title bar
  if (slide.title) {
    // Title background
    elements.push({
      id: id(),
      type: 'shape',
      x: 0,
      y: 0,
      w: SLIDE.W,
      h: 0.6,
      props: {
        shape: 'RECTANGLE',
        fill: P.primary,
      } as ShapeProps,
      semantic: {
        role: 'title_bar',
        weight: 'structural',
      },
    });

    // Title text
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 0.1,
      w: SLIDE.CONTENT_W,
      h: 0.4,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'slide_title',
        weight: 'secondary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 0.9,
        reading_order: 1,
      },
    });
  }

  // Diagram area
  const diagramX = SLIDE.MARGIN;
  const diagramY = 0.75;
  const diagramW = SLIDE.CONTENT_W;
  const diagramH = 4.3;

  // Check if we have graph data
  const graph = slide.graph;

  if (graph && graph.nodes && graph.nodes.length > 0) {
    // Use graph engine for automatic layout
    const graphElements = composeGraph(
      graph,
      meta,
      diagramX,
      diagramY,
      diagramW,
      diagramH
    );
    elements.push(...graphElements);
  } else {
    // No graph data - show placeholder
    const placeholderW = Math.max(0.5, diagramW - 2);
    const placeholderH = Math.max(0.5, diagramH - 2);
    elements.push({
      id: id(),
      type: 'shape',
      x: diagramX + 1,
      y: diagramY + 1,
      w: placeholderW,
      h: placeholderH,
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
      x: diagramX + 1,
      y: diagramY + diagramH / 2 - 0.3,
      w: placeholderW,
      h: 0.6,
      props: {
        content: '[Diagram - Graph data required]',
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

  return elements;
}
