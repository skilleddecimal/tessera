import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  GraphDefinition,
  GraphNode,
  GraphEdge,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { radialLayout } from '../../graph-engine/radial-layout.js';
import { composeGraphElements } from '../../graph-engine/graph-composer.js';

/**
 * Mind map data structure for narratives.
 */
export interface MindMapData {
  central_topic: string;
  branches: Array<{
    label: string;
    sub_branches?: string[];
  }>;
}

/**
 * Compose a mind map layout.
 *
 * Structure:
 * - Title at top (compact)
 * - Central topic node in the middle
 * - Branch nodes radiating outward
 * - Uses radial layout for automatic hub-and-spoke positioning
 */
export function composeMindMap(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // ELEMENT 1: Compact title bar
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 0.3,
      w: SLIDE.CONTENT_W,
      h: 0.4,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.h2,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'center',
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

  // Build graph from mind map data
  const graph = buildMindMapGraph(slide);

  if (!graph || graph.nodes.length === 0) {
    // Fallback: show placeholder
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.H / 2 - 0.5,
      w: SLIDE.CONTENT_W,
      h: 1,
      props: {
        content: '[Mind Map - Provide features, cards, or hub/spokes data]',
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
    return elements;
  }

  // Layout the mind map using radial layout
  const contentStartY = 0.8;
  const contentH = SLIDE.H - contentStartY - 0.3;

  const layout = radialLayout(graph, {
    width: SLIDE.CONTENT_W,
    height: contentH,
    startAngle: -Math.PI / 2, // Start from top
    padding: 0.25,
  });

  // Compose graph elements with offset
  const graphElements = composeGraphElements(layout, meta, {
    startX: SLIDE.MARGIN,
    startY: contentStartY,
    showLabels: true,
    showEdgeLabels: false, // Mind maps typically don't show edge labels
  });

  elements.push(...graphElements);

  return elements;
}

/**
 * Build a GraphDefinition from slide narrative data.
 */
function buildMindMapGraph(slide: SlideNarrative): GraphDefinition | null {
  // Check for graph data first (direct graph definition)
  if (slide.graph && slide.graph.nodes && slide.graph.nodes.length > 0) {
    return slide.graph;
  }

  // Check for hub and spokes data (native mind map format)
  if (slide.hub && slide.spokes && slide.spokes.length > 0) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // Central hub node
    nodes.push({
      id: 'hub',
      label: slide.hub.title,
      type: 'service', // Hub nodes use service type (prominent)
      emphasis: true,
    });

    // Spoke nodes
    slide.spokes.forEach((spoke, i) => {
      const nodeId = `spoke_${i}`;
      nodes.push({
        id: nodeId,
        label: spoke.title,
        type: 'process',
      });

      edges.push({
        from: 'hub',
        to: nodeId,
        style: 'solid',
        arrow: 'none',
      });
    });

    return {
      graph_type: 'network_topology',
      nodes,
      edges,
      direction: 'top_to_bottom', // Not used in radial, but provides fallback
    };
  }

  // Build from features (central topic + branches)
  if (slide.features && slide.features.length > 0) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // Central topic from subtitle or first feature
    const centralTopic = slide.subtitle || slide.title || 'Central Topic';
    nodes.push({
      id: 'center',
      label: centralTopic,
      type: 'service',
      emphasis: true,
    });

    // Features become branches
    slide.features.slice(0, 8).forEach((feature, i) => {
      const nodeId = `branch_${i}`;
      nodes.push({
        id: nodeId,
        label: feature.title,
        type: 'process',
      });

      edges.push({
        from: 'center',
        to: nodeId,
        style: 'solid',
        arrow: 'none',
      });
    });

    return {
      graph_type: 'network_topology',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  // Build from cards
  if (slide.cards && slide.cards.length > 0) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // Central topic
    const centralTopic = slide.subtitle || slide.title || 'Ideas';
    nodes.push({
      id: 'center',
      label: centralTopic,
      type: 'service',
      emphasis: true,
    });

    // Cards become branches
    slide.cards.slice(0, 8).forEach((card, i) => {
      const nodeId = `branch_${i}`;
      nodes.push({
        id: nodeId,
        label: card.title,
        type: 'process',
      });

      edges.push({
        from: 'center',
        to: nodeId,
        style: 'solid',
        arrow: 'none',
      });
    });

    return {
      graph_type: 'network_topology',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  // Build from bullet items
  if (slide.bulletItems && slide.bulletItems.length > 0) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // Central topic
    const centralTopic = slide.subtitle || slide.title || 'Topics';
    nodes.push({
      id: 'center',
      label: centralTopic,
      type: 'service',
      emphasis: true,
    });

    // Bullet items become branches
    slide.bulletItems.slice(0, 8).forEach((item, i) => {
      const nodeId = `branch_${i}`;
      nodes.push({
        id: nodeId,
        label: item,
        type: 'process',
      });

      edges.push({
        from: 'center',
        to: nodeId,
        style: 'solid',
        arrow: 'none',
      });
    });

    return {
      graph_type: 'network_topology',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  // Build from steps
  if (slide.steps && slide.steps.length > 0) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // First step is central, rest are branches
    const centralStep = slide.steps[0];
    nodes.push({
      id: 'center',
      label: centralStep.title || centralStep.label || 'Main Topic',
      type: 'service',
      emphasis: true,
    });

    // Remaining steps become branches
    slide.steps.slice(1, 9).forEach((step, i) => {
      const nodeId = `branch_${i}`;
      nodes.push({
        id: nodeId,
        label: step.title || step.label || `Branch ${i + 1}`,
        type: 'process',
      });

      edges.push({
        from: 'center',
        to: nodeId,
        style: 'solid',
        arrow: 'none',
      });
    });

    return {
      graph_type: 'network_topology',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  return null;
}
