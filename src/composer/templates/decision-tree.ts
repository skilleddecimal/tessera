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
import { treeLayout } from '../../graph-engine/tree-layout.js';
import { composeGraphElements } from '../../graph-engine/graph-composer.js';

/**
 * Decision tree data structure for narratives.
 */
export interface DecisionTreeData {
  question: string;
  yes_path: { label: string; outcome?: string; next?: DecisionTreeData };
  no_path: { label: string; outcome?: string; next?: DecisionTreeData };
}

/**
 * Compose a decision tree layout.
 *
 * Structure:
 * - Title at top
 * - Root decision node (question) at top
 * - Yes/No branches spreading downward
 * - Outcome nodes at bottom levels
 * - Uses tree layout for automatic positioning
 */
export function composeDecisionTree(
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

  // Build graph from decision tree data
  const graph = buildDecisionTreeGraph(slide);

  if (!graph || graph.nodes.length === 0) {
    // Fallback: show placeholder
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.BODY_START_Y + 1,
      w: SLIDE.CONTENT_W,
      h: 1,
      props: {
        content: '[Decision Tree - Provide steps or graph data]',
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

  // Layout the tree
  const contentStartY = SLIDE.BODY_START_Y;
  const contentH = SLIDE.H - contentStartY - SLIDE.MARGIN;

  const layout = treeLayout(graph, {
    width: SLIDE.CONTENT_W,
    height: contentH,
    direction: 'top_to_bottom',
    siblingSpacing: 0.8,
    levelSpacing: 1.5,
    padding: 0.25,
  });

  // Compose graph elements with offset
  const graphElements = composeGraphElements(layout, meta, {
    startX: SLIDE.MARGIN,
    startY: contentStartY,
    showLabels: true,
    showEdgeLabels: true,
  });

  elements.push(...graphElements);

  return elements;
}

/**
 * Build a GraphDefinition from slide narrative data.
 */
function buildDecisionTreeGraph(slide: SlideNarrative): GraphDefinition | null {
  // Check for graph data first (direct graph definition)
  if (slide.graph && slide.graph.nodes && slide.graph.nodes.length > 0) {
    return slide.graph;
  }

  // Build from steps (each step becomes a decision point)
  if (slide.steps && slide.steps.length > 0) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // First step is the root question
    const rootId = 'root';
    nodes.push({
      id: rootId,
      label: slide.steps[0].title || slide.steps[0].label || 'Decision',
      type: 'decision',
    });

    // Remaining steps are outcomes
    for (let i = 1; i < slide.steps.length; i++) {
      const step = slide.steps[i];
      const nodeId = `node_${i}`;
      const isYes = i === 1; // First child is "Yes" path

      nodes.push({
        id: nodeId,
        label: step.title || step.label || `Option ${i}`,
        type: 'process', // Outcome nodes are process type
      });

      edges.push({
        from: rootId,
        to: nodeId,
        label: isYes ? 'Yes' : 'No',
        style: 'solid',
        arrow: 'end',
      });

      // If there are more than 2 outcomes, connect them to root
      // For more complex trees, we'd need nested structure
    }

    return {
      graph_type: 'decision_tree',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  // Build from features (as yes/no branches)
  if (slide.features && slide.features.length >= 2) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    // Title or first feature becomes root question
    nodes.push({
      id: 'root',
      label: slide.subtitle || 'Decision Point',
      type: 'decision',
    });

    // Features become outcome branches
    nodes.push({
      id: 'yes_outcome',
      label: slide.features[0].title,
      type: 'process',
    });

    nodes.push({
      id: 'no_outcome',
      label: slide.features[1].title,
      type: 'process',
    });

    edges.push({
      from: 'root',
      to: 'yes_outcome',
      label: 'Yes',
      style: 'solid',
      arrow: 'end',
    });

    edges.push({
      from: 'root',
      to: 'no_outcome',
      label: 'No',
      style: 'solid',
      arrow: 'end',
    });

    // Add more levels if more features
    if (slide.features.length > 2) {
      for (let i = 2; i < Math.min(slide.features.length, 6); i++) {
        const parentId = i % 2 === 0 ? 'yes_outcome' : 'no_outcome';
        const nodeId = `level2_${i}`;

        nodes.push({
          id: nodeId,
          label: slide.features[i].title,
          type: 'exit_point', // Final outcomes
        });

        edges.push({
          from: parentId,
          to: nodeId,
          label: i % 2 === 0 ? 'Continue' : 'Alternative',
          style: 'solid',
          arrow: 'end',
        });
      }
    }

    return {
      graph_type: 'decision_tree',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  // Build from cards (similar to features)
  if (slide.cards && slide.cards.length >= 2) {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];

    nodes.push({
      id: 'root',
      label: slide.subtitle || slide.title || 'Choose',
      type: 'decision',
    });

    slide.cards.slice(0, 4).forEach((card, i) => {
      const nodeId = `card_${i}`;
      nodes.push({
        id: nodeId,
        label: card.title,
        type: i < 2 ? 'process' : 'exit_point',
      });

      // Connect first two directly to root as Yes/No
      if (i < 2) {
        edges.push({
          from: 'root',
          to: nodeId,
          label: i === 0 ? 'Yes' : 'No',
          style: 'solid',
          arrow: 'end',
        });
      } else {
        // Connect others as sub-branches
        const parentId = i % 2 === 0 ? 'card_0' : 'card_1';
        edges.push({
          from: parentId,
          to: nodeId,
          style: 'solid',
          arrow: 'end',
        });
      }
    });

    return {
      graph_type: 'decision_tree',
      nodes,
      edges,
      direction: 'top_to_bottom',
    };
  }

  return null;
}
