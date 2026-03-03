/**
 * Graph Composer
 *
 * Converts positioned graph layouts into SlideElements
 * for rendering in presentations.
 */

import type {
  SlideElement,
  PresentationMetadata,
  NodeProps,
  EdgeProps,
  GroupBoxProps,
  ShapeProps,
  TextProps,
  ConnectorProps,
} from '../types/index.js';
import {
  layoutGraph,
  getEdgeEndpoints,
  type GraphLayout,
  type PositionedNode,
  type PositionedEdge,
  type PositionedGroup,
} from './dagre-layout.js';
import { TYPE_SCALE } from '../design-system/typography.js';

/**
 * Options for graph composition.
 */
export interface GraphComposerOptions {
  /** Starting X position for the graph area */
  startX: number;
  /** Starting Y position for the graph area */
  startY: number;
  /** Show node labels */
  showLabels?: boolean;
  /** Show edge labels */
  showEdgeLabels?: boolean;
  /** Node style overrides */
  nodeStyle?: Partial<{
    borderWidth: number;
    borderRadius: number;
  }>;
}

/**
 * Get fill color for a node based on its type.
 */
function getNodeFillColor(
  nodeType: string,
  palette: PresentationMetadata['palette']
): string {
  switch (nodeType) {
    case 'decision':
      return palette.warning;
    case 'datastore':
      return palette.success;
    case 'entry_point':
    case 'exit_point':
      return palette.accent;
    case 'external':
      return palette.textMuted;
    case 'security':
      return palette.danger;
    case 'monitoring':
      return palette.secondary;
    case 'user':
      return palette.accent;
    case 'queue':
      return palette.warning;
    case 'service':
    case 'process':
    default:
      return palette.cardBg;
  }
}

/**
 * Get border color for a node based on its type.
 */
function getNodeBorderColor(
  nodeType: string,
  palette: PresentationMetadata['palette']
): string {
  switch (nodeType) {
    case 'external':
      return palette.textMuted;
    case 'security':
      return palette.danger;
    default:
      return palette.accent;
  }
}

/**
 * Get shape type for a node based on its graph node type.
 */
function getNodeShape(nodeType: string): 'ROUNDED_RECTANGLE' | 'DIAMOND' | 'OVAL' {
  switch (nodeType) {
    case 'decision':
      return 'DIAMOND';
    case 'entry_point':
    case 'exit_point':
      return 'OVAL';
    default:
      return 'ROUNDED_RECTANGLE';
  }
}

/**
 * Compose graph layout into slide elements.
 */
export function composeGraphElements(
  layout: GraphLayout,
  meta: PresentationMetadata,
  options: GraphComposerOptions
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const { startX, startY, showLabels = true, showEdgeLabels = true } = options;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `graph_${String(nextId++).padStart(3, '0')}`;

  // 1. Render groups first (background)
  for (const group of layout.groups) {
    elements.push(...composeGroup(group, id, P, startX, startY));
  }

  // 2. Render edges (behind nodes)
  for (const edge of layout.edges) {
    elements.push(...composeEdge(edge, layout.nodes, id, P, startX, startY, showEdgeLabels, F));
  }

  // 3. Render nodes (on top)
  for (const node of layout.nodes) {
    elements.push(...composeNode(node, id, P, F, startX, startY, showLabels));
  }

  return elements;
}

/**
 * Compose a single node into elements.
 */
function composeNode(
  node: PositionedNode,
  id: () => string,
  palette: PresentationMetadata['palette'],
  fonts: PresentationMetadata['fonts'],
  offsetX: number,
  offsetY: number,
  showLabel: boolean
): SlideElement[] {
  const elements: SlideElement[] = [];
  const x = node.x + offsetX;
  const y = node.y + offsetY;
  const nodeType = node.node.type || 'process';

  // Node background shape
  elements.push({
    id: id(),
    type: 'shape',
    x,
    y,
    w: node.width,
    h: node.height,
    props: {
      shape: getNodeShape(nodeType),
      fill: getNodeFillColor(nodeType, palette),
      rectRadius: nodeType === 'decision' ? 0 : 0.08,
      line: {
        color: getNodeBorderColor(nodeType, palette),
        width: node.node.emphasis ? 3 : 2,
        dashType: nodeType === 'external' ? 'dashed' : 'solid',
      },
    } as ShapeProps,
    semantic: {
      role: 'diagram_node',
      weight: node.node.emphasis ? 'primary' : 'secondary',
    },
  });

  // Node label
  if (showLabel && node.node.label) {
    const textColor = ['decision', 'datastore', 'entry_point', 'exit_point', 'security', 'user']
      .includes(nodeType) ? 'FFFFFF' : palette.text;

    elements.push({
      id: id(),
      type: 'text',
      x,
      y: y + (node.node.sublabel ? node.height * 0.25 : node.height * 0.35),
      w: node.width,
      h: node.height * 0.35,
      props: {
        content: node.node.label,
        fontSize: TYPE_SCALE.caption,  // Reduced from body_small for better fit
        fontFace: fonts.body,
        color: textColor,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'diagram_node',
        weight: 'secondary',
      },
    });

    // Sublabel if present
    if (node.node.sublabel) {
      elements.push({
        id: id(),
        type: 'text',
        x,
        y: y + node.height * 0.55,
        w: node.width,
        h: node.height * 0.25,
        props: {
          content: node.node.sublabel,
          fontSize: TYPE_SCALE.micro,  // Reduced from caption for better fit
          fontFace: fonts.body,
          color: textColor,
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'diagram_node',
          weight: 'tertiary',
        },
      });
    }
  }

  return elements;
}

/**
 * Compose a single edge into elements.
 */
function composeEdge(
  edge: PositionedEdge,
  nodes: PositionedNode[],
  id: () => string,
  palette: PresentationMetadata['palette'],
  offsetX: number,
  offsetY: number,
  showLabel: boolean,
  fonts: PresentationMetadata['fonts']
): SlideElement[] {
  const elements: SlideElement[] = [];

  if (edge.points.length < 2) return elements;

  // Get adjusted endpoints at node boundaries
  const endpoints = getEdgeEndpoints(edge, nodes);
  if (!endpoints) return elements;

  // Adjust points for offset
  const adjustedStart = {
    x: endpoints.start.x + offsetX,
    y: endpoints.start.y + offsetY,
  };
  const adjustedEnd = {
    x: endpoints.end.x + offsetX,
    y: endpoints.end.y + offsetY,
  };

  // For now, we draw a simple line from start to end
  // In a more advanced version, we could draw bezier curves through waypoints
  const color = edge.edge.critical_path ? palette.accent : palette.textMuted;
  const weight = edge.edge.critical_path ? 3 : 2;

  // Calculate line dimensions
  const minX = Math.min(adjustedStart.x, adjustedEnd.x);
  const minY = Math.min(adjustedStart.y, adjustedEnd.y);
  const lineW = Math.abs(adjustedEnd.x - adjustedStart.x) || 0.01;
  const lineH = Math.abs(adjustedEnd.y - adjustedStart.y) || 0.01;

  // Edge props for the connector
  elements.push({
    id: id(),
    type: 'edge',
    x: minX,
    y: minY,
    w: lineW,
    h: lineH,
    props: {
      from_node: edge.from,
      to_node: edge.to,
      waypoints: edge.points.map(p => ({ x: p.x + offsetX, y: p.y + offsetY })),
      label: edge.edge.label,
      style: edge.edge.style || 'solid',
      arrow: edge.edge.arrow || 'end',
      critical_path: edge.edge.critical_path,
    } as EdgeProps,
    semantic: {
      role: 'diagram_edge',
      weight: edge.edge.critical_path ? 'primary' : 'decorative',
    },
  });

  // Edge label (if present and showLabel)
  if (showLabel && edge.edge.label && edge.points.length >= 2) {
    // Position label offset from edge line to avoid node overlap
    const startPt = edge.points[0];
    const endPt = edge.points[edge.points.length - 1];

    // Calculate midpoint
    const midX = (startPt.x + endPt.x) / 2;
    const midY = (startPt.y + endPt.y) / 2;

    // Calculate perpendicular offset direction
    const dx = endPt.x - startPt.x;
    const dy = endPt.y - startPt.y;
    const len = Math.sqrt(dx * dx + dy * dy);

    // Perpendicular unit vector (rotate 90 degrees)
    const perpX = len > 0 ? -dy / len : 0;
    const perpY = len > 0 ? dx / len : 1;

    // Offset the label perpendicular to the edge (0.2 inches away)
    const labelOffset = 0.2;
    const labelX = midX + perpX * labelOffset + offsetX - 0.3;
    const labelY = midY + perpY * labelOffset + offsetY - 0.1;

    elements.push({
      id: id(),
      type: 'text',
      x: labelX,
      y: labelY,
      w: 0.6,
      h: 0.22,
      props: {
        content: edge.edge.label,
        fontSize: TYPE_SCALE.micro,
        fontFace: fonts.body,
        color: palette.textMuted,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'diagram_edge',
        weight: 'tertiary',
      },
    });
  }

  return elements;
}

/**
 * Compose a group box into elements.
 */
function composeGroup(
  group: PositionedGroup,
  id: () => string,
  palette: PresentationMetadata['palette'],
  offsetX: number,
  offsetY: number
): SlideElement[] {
  const elements: SlideElement[] = [];
  const x = group.x + offsetX;
  const y = group.y + offsetY;

  const style = group.group.style || 'dashed_border';
  const borderStyle = style === 'dashed_border' ? 'dashed' : 'solid';
  const fill = style === 'shaded' ? palette.cardBg : undefined;

  // Group box
  elements.push({
    id: id(),
    type: 'group_box',
    x,
    y,
    w: group.width,
    h: group.height,
    props: {
      label: group.group.label,
      fill,
      borderColor: palette.textMuted,
      borderStyle,
      labelPosition: 'top',
      padding: 0.1,
    } as GroupBoxProps,
    semantic: {
      role: 'graph_group',
      weight: 'decorative',
    },
  });

  return elements;
}

/**
 * Compose a complete graph definition into elements.
 * This is the main entry point for graph rendering.
 */
export function composeGraph(
  graph: import('../types/index.js').GraphDefinition,
  meta: PresentationMetadata,
  areaX: number,
  areaY: number,
  areaW: number,
  areaH: number
): SlideElement[] {
  // Layout the graph
  const layout = layoutGraph(graph, {
    width: areaW,
    height: areaH,
    nodeSpacingX: 0.6,
    nodeSpacingY: 0.5,
    nodeWidth: 1.2,
    nodeHeight: 0.7,
    padding: 0.15,
  });

  // Compose into elements
  return composeGraphElements(layout, meta, {
    startX: areaX,
    startY: areaY,
    showLabels: true,
    showEdgeLabels: true,
  });
}
