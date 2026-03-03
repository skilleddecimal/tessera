/**
 * Dagre Layout Engine
 *
 * Wraps dagre to provide automatic graph layout with proper
 * node positioning and edge routing.
 */

import dagre from 'dagre';
import type {
  GraphDefinition,
  GraphNode,
  GraphEdge,
  GraphGroup,
  GraphDirection,
} from '../types/index.js';
import { getNodeSize, getNodeVisualStyle } from './node-styles.js';

/**
 * Extended dagre node data with our custom properties
 */
interface DagreNodeData {
  x: number;
  y: number;
  width: number;
  height: number;
  node?: GraphNode;
  group?: GraphGroup;
  label?: string;
}

/**
 * Positioned node with calculated coordinates.
 */
export interface PositionedNode {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  node: GraphNode;
}

/**
 * Positioned edge with calculated path points.
 */
export interface PositionedEdge {
  from: string;
  to: string;
  points: Array<{ x: number; y: number }>;
  edge: GraphEdge;
}

/**
 * Positioned group box.
 */
export interface PositionedGroup {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  group: GraphGroup;
}

/**
 * Complete positioned graph layout.
 */
export interface GraphLayout {
  nodes: PositionedNode[];
  edges: PositionedEdge[];
  groups: PositionedGroup[];
  width: number;
  height: number;
}

/**
 * Layout options for the graph engine.
 */
export interface LayoutOptions {
  /** Available width for the graph (inches) */
  width: number;
  /** Available height for the graph (inches) */
  height: number;
  /** Horizontal spacing between nodes */
  nodeSpacingX?: number;
  /** Vertical spacing between nodes */
  nodeSpacingY?: number;
  /** Default node width */
  nodeWidth?: number;
  /** Default node height */
  nodeHeight?: number;
  /** Padding around the graph */
  padding?: number;
}

/**
 * Convert graph direction to dagre rankdir.
 */
function toRankdir(direction: GraphDirection): 'TB' | 'BT' | 'LR' | 'RL' {
  switch (direction) {
    case 'top_to_bottom': return 'TB';
    case 'bottom_to_top': return 'BT';
    case 'left_to_right': return 'LR';
    case 'right_to_left': return 'RL';
    default: return 'TB';
  }
}

/**
 * Calculate node dimensions based on type and content.
 * Uses centralized node styles from node-styles.ts.
 */
function getNodeDimensionsForLayout(
  node: GraphNode,
  defaults: { width: number; height: number }
): { width: number; height: number } {
  const nodeType = node.type || 'default';
  const size = getNodeSize(nodeType);

  // Use the node-styles dimensions, scaled relative to defaults if needed
  const scaleW = defaults.width / 1.4; // 1.4 is the default width in node-styles
  const scaleH = defaults.height / 0.8; // 0.8 is the default height in node-styles

  return {
    width: size.defaultW * scaleW,
    height: size.defaultH * scaleH,
  };
}

/**
 * Layout a graph using dagre.
 *
 * @param graph - The graph definition to layout
 * @param options - Layout options
 * @returns Positioned graph with node and edge coordinates
 */
export function layoutGraph(
  graph: GraphDefinition,
  options: LayoutOptions
): GraphLayout {
  const {
    width,
    height,
    nodeSpacingX = 0.8,
    nodeSpacingY = 0.6,
    nodeWidth = 1.4,
    nodeHeight = 0.8,
    padding = 0.2,
  } = options;

  // Create dagre graph
  const g = new dagre.graphlib.Graph({ compound: true });

  // Set graph options
  g.setGraph({
    rankdir: toRankdir(graph.direction),
    nodesep: nodeSpacingX * 72, // Convert inches to points
    ranksep: nodeSpacingY * 72,
    marginx: padding * 72,
    marginy: padding * 72,
  });

  // Default edge label (required by dagre)
  g.setDefaultEdgeLabel(() => ({}));

  // Add nodes
  for (const node of graph.nodes) {
    const dims = getNodeDimensionsForLayout(node, { width: nodeWidth, height: nodeHeight });
    g.setNode(node.id, {
      width: dims.width * 72, // inches to points
      height: dims.height * 72,
      node,
    });
  }

  // Add groups as parent nodes (compound graph)
  if (graph.groups) {
    for (const group of graph.groups) {
      g.setNode(group.id, {
        clusterLabelPos: 'top',
        label: group.label,
        group,
      });
      // Set parent for member nodes
      for (const memberId of group.members) {
        g.setParent(memberId, group.id);
      }
    }
  }

  // Add edges
  for (const edge of graph.edges) {
    g.setEdge(edge.from, edge.to, { edge });
  }

  // Run dagre layout
  dagre.layout(g);

  // Get graph dimensions from dagre
  const graphInfo = g.graph();
  const dagreWidth = (graphInfo.width || 0) / 72; // points to inches
  const dagreHeight = (graphInfo.height || 0) / 72;

  // Calculate scale to fit in available space
  const scaleX = (width - 2 * padding) / dagreWidth;
  const scaleY = (height - 2 * padding) / dagreHeight;
  const scale = Math.min(scaleX, scaleY, 1); // Don't scale up, only down

  // Calculate offset to center the graph
  const scaledWidth = dagreWidth * scale;
  const scaledHeight = dagreHeight * scale;
  const offsetX = (width - scaledWidth) / 2;
  const offsetY = (height - scaledHeight) / 2;

  // Extract positioned nodes
  const positionedNodes: PositionedNode[] = [];
  for (const nodeId of g.nodes()) {
    const nodeData = g.node(nodeId) as DagreNodeData | undefined;
    if (!nodeData || !nodeData.node) continue; // Skip group nodes

    const node = nodeData.node;
    const dims = getNodeDimensionsForLayout(node, { width: nodeWidth, height: nodeHeight });

    // Convert from dagre coordinates (center-based, points) to our coordinates (top-left, inches)
    const x = ((nodeData.x - nodeData.width / 2) / 72) * scale + offsetX;
    const y = ((nodeData.y - nodeData.height / 2) / 72) * scale + offsetY;
    const w = dims.width * scale;
    const h = dims.height * scale;

    positionedNodes.push({
      id: nodeId,
      x,
      y,
      width: w,
      height: h,
      node,
    });
  }

  // Extract positioned edges
  const positionedEdges: PositionedEdge[] = [];
  for (const edgeObj of g.edges()) {
    const edgeData = g.edge(edgeObj);
    if (!edgeData || !edgeData.edge) continue;

    const edge = edgeData.edge as GraphEdge;
    const points = (edgeData.points || []).map((p: { x: number; y: number }) => ({
      x: (p.x / 72) * scale + offsetX,
      y: (p.y / 72) * scale + offsetY,
    }));

    positionedEdges.push({
      from: edgeObj.v,
      to: edgeObj.w,
      points,
      edge,
    });
  }

  // Extract positioned groups
  const positionedGroups: PositionedGroup[] = [];
  if (graph.groups) {
    for (const group of graph.groups) {
      const groupData = g.node(group.id);
      if (!groupData) continue;

      const x = ((groupData.x - (groupData.width || 0) / 2) / 72) * scale + offsetX;
      const y = ((groupData.y - (groupData.height || 0) / 2) / 72) * scale + offsetY;
      const w = ((groupData.width || 0) / 72) * scale;
      const h = ((groupData.height || 0) / 72) * scale;

      positionedGroups.push({
        id: group.id,
        x,
        y,
        width: w,
        height: h,
        group,
      });
    }
  }

  return {
    nodes: positionedNodes,
    edges: positionedEdges,
    groups: positionedGroups,
    width: scaledWidth,
    height: scaledHeight,
  };
}

/**
 * Calculate edge path as SVG-like path string.
 * Useful for debugging or alternative rendering.
 */
export function edgeToPath(edge: PositionedEdge): string {
  if (edge.points.length === 0) return '';

  const [start, ...rest] = edge.points;
  let path = `M ${start.x} ${start.y}`;

  if (rest.length === 0) {
    return path;
  }

  // Use quadratic bezier for smooth curves through control points
  for (let i = 0; i < rest.length - 1; i++) {
    const current = rest[i];
    const next = rest[i + 1];
    const midX = (current.x + next.x) / 2;
    const midY = (current.y + next.y) / 2;
    path += ` Q ${current.x} ${current.y} ${midX} ${midY}`;
  }

  // Final line to last point
  const last = rest[rest.length - 1];
  path += ` L ${last.x} ${last.y}`;

  return path;
}

/**
 * Get edge endpoints adjusted for node boundaries.
 * Returns the actual start and end points where arrows should connect.
 */
export function getEdgeEndpoints(
  edge: PositionedEdge,
  nodes: PositionedNode[]
): { start: { x: number; y: number }; end: { x: number; y: number } } | null {
  const fromNode = nodes.find(n => n.id === edge.from);
  const toNode = nodes.find(n => n.id === edge.to);

  if (!fromNode || !toNode || edge.points.length < 2) {
    return null;
  }

  // Calculate intersection with node boundaries
  const fromCenter = {
    x: fromNode.x + fromNode.width / 2,
    y: fromNode.y + fromNode.height / 2,
  };
  const toCenter = {
    x: toNode.x + toNode.width / 2,
    y: toNode.y + toNode.height / 2,
  };

  // Get direction to second point (for start) and second-to-last point (for end)
  const secondPoint = edge.points[1] || edge.points[0];
  const secondLastPoint = edge.points[edge.points.length - 2] || edge.points[edge.points.length - 1];

  // Calculate start point on fromNode boundary
  const startAngle = Math.atan2(secondPoint.y - fromCenter.y, secondPoint.x - fromCenter.x);
  const start = getNodeBoundaryPoint(fromNode, startAngle);

  // Calculate end point on toNode boundary
  const endAngle = Math.atan2(secondLastPoint.y - toCenter.y, secondLastPoint.x - toCenter.x) + Math.PI;
  const end = getNodeBoundaryPoint(toNode, endAngle);

  return { start, end };
}

/**
 * Get point on node boundary given an angle from center.
 * Handles different shapes: DIAMOND, OVAL, and RECTANGLE.
 */
function getNodeBoundaryPoint(
  node: PositionedNode,
  angle: number
): { x: number; y: number } {
  const cx = node.x + node.width / 2;
  const cy = node.y + node.height / 2;
  const hw = node.width / 2;
  const hh = node.height / 2;

  // Get shape type from node style
  const nodeType = node.node?.type || 'default';
  const style = getNodeVisualStyle(nodeType);
  const shape = style.shape;

  const cosAngle = Math.cos(angle);
  const sinAngle = Math.sin(angle);

  let x: number, y: number;

  if (shape === 'DIAMOND') {
    // Diamond: rotated 45° square, edges at 45° angles
    // For a diamond, the boundary is at |x-cx|/hw + |y-cy|/hh = 1
    // Given angle, find intersection with diamond edges
    const absCos = Math.abs(cosAngle);
    const absSin = Math.abs(sinAngle);

    // Distance along ray to diamond edge
    const t = 1 / (absCos / hw + absSin / hh);

    x = cx + cosAngle * t;
    y = cy + sinAngle * t;
  } else if (shape === 'OVAL') {
    // Ellipse: x = cx + hw*cos(θ), y = cy + hh*sin(θ)
    // Find the parameter for the given angle
    x = cx + hw * cosAngle;
    y = cy + hh * sinAngle;
  } else {
    // Rectangle: find intersection with rectangle edges
    const tanAngle = Math.tan(angle);

    // Check which edge we intersect
    if (Math.abs(cosAngle) * hh > Math.abs(sinAngle) * hw) {
      // Intersects left or right edge
      x = cx + (cosAngle > 0 ? hw : -hw);
      y = cy + (cosAngle > 0 ? hw : -hw) * tanAngle;
    } else {
      // Intersects top or bottom edge
      y = cy + (sinAngle > 0 ? hh : -hh);
      x = cx + (sinAngle > 0 ? hh : -hh) / tanAngle;
    }
  }

  return { x, y };
}
