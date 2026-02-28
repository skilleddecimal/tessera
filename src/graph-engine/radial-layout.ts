/**
 * Radial Layout (Hub-and-Spoke)
 *
 * Places a central hub node with outer nodes arranged in a circle.
 * Best for star topologies and hierarchies with a clear center.
 */

import type { GraphDefinition, GraphNode, GraphEdge } from '../types/index.js';
import type { GraphLayout, PositionedNode, PositionedEdge, PositionedGroup } from './dagre-layout.js';
import { getNodeSize } from './node-styles.js';

/**
 * Options for radial layout.
 */
export interface RadialLayoutOptions {
  /** Available width for the graph (inches) */
  width: number;
  /** Available height for the graph (inches) */
  height: number;
  /** ID of the hub node (auto-detected if not provided) */
  hubNodeId?: string;
  /** Starting angle in radians (default: -π/2, top) */
  startAngle?: number;
  /** Minimum radius from center */
  minRadius?: number;
  /** Maximum radius from center */
  maxRadius?: number;
  /** Padding around the graph */
  padding?: number;
}

/**
 * Detect the hub node (highest degree).
 */
function detectHubNode(
  nodes: GraphNode[],
  edges: GraphEdge[]
): string | undefined {
  if (nodes.length === 0) return undefined;

  // Count connections for each node
  const degree = new Map<string, number>();
  for (const node of nodes) {
    degree.set(node.id, 0);
  }

  for (const edge of edges) {
    degree.set(edge.from, (degree.get(edge.from) || 0) + 1);
    degree.set(edge.to, (degree.get(edge.to) || 0) + 1);
  }

  // Find node with highest degree
  let maxDegree = 0;
  let hubNode: string | undefined;

  for (const [nodeId, deg] of degree) {
    if (deg > maxDegree) {
      maxDegree = deg;
      hubNode = nodeId;
    }
  }

  // Also check for nodes marked with emphasis
  for (const node of nodes) {
    if (node.emphasis) {
      return node.id;
    }
  }

  return hubNode;
}

/**
 * Sort outer nodes by their connection to hub and other criteria.
 */
function sortOuterNodes(
  outerNodes: GraphNode[],
  hubId: string,
  edges: GraphEdge[]
): GraphNode[] {
  // Get edges from/to hub
  const hubEdges = edges.filter(e => e.from === hubId || e.to === hubId);

  // Sort by: critical path first, then by original order
  return [...outerNodes].sort((a, b) => {
    const aEdge = hubEdges.find(e => e.from === a.id || e.to === a.id);
    const bEdge = hubEdges.find(e => e.from === b.id || e.to === b.id);

    // Critical path edges first
    if (aEdge?.critical_path && !bEdge?.critical_path) return -1;
    if (!aEdge?.critical_path && bEdge?.critical_path) return 1;

    // Entry points first
    if (a.type === 'entry_point' && b.type !== 'entry_point') return -1;
    if (a.type !== 'entry_point' && b.type === 'entry_point') return 1;

    // Exit points last
    if (a.type === 'exit_point' && b.type !== 'exit_point') return 1;
    if (a.type !== 'exit_point' && b.type === 'exit_point') return -1;

    return 0;
  });
}

/**
 * Layout a graph using radial (hub-and-spoke) arrangement.
 */
export function radialLayout(
  graph: GraphDefinition,
  options: RadialLayoutOptions
): GraphLayout {
  const {
    width,
    height,
    hubNodeId,
    startAngle = -Math.PI / 2, // Start from top
    padding = 0.2,
  } = options;

  const nodes = graph.nodes || [];
  const edges = graph.edges || [];

  if (nodes.length === 0) {
    return { nodes: [], edges: [], groups: [], width: 0, height: 0 };
  }

  // Find or detect hub node
  const hubId = hubNodeId || detectHubNode(nodes, edges);
  const hubGraphNode = nodes.find(n => n.id === hubId);

  if (!hubGraphNode) {
    // Fallback: use first node as hub
    return radialLayout(graph, { ...options, hubNodeId: nodes[0].id });
  }

  // Separate hub from outer nodes
  const outerGraphNodes = nodes.filter(n => n.id !== hubGraphNode.id);
  const sortedOuterNodes = sortOuterNodes(outerGraphNodes, hubGraphNode.id, edges);

  // Calculate center position
  const centerX = width / 2;
  const centerY = height / 2;

  // Calculate radius based on available space and node count
  const availableSpace = Math.min(width, height) - 2 * padding;
  const hubSize = getNodeSize(hubGraphNode.type || 'default');

  // Minimum radius to avoid overlap with hub
  const minRadius = (hubSize.defaultW + hubSize.defaultH) / 2 + 0.3;

  // Maximum radius to fit in bounds
  const maxOuterSize = sortedOuterNodes.length > 0
    ? Math.max(...sortedOuterNodes.map(n => {
        const size = getNodeSize(n.type || 'default');
        return Math.max(size.defaultW, size.defaultH);
      }))
    : 0.5;
  const maxRadius = (availableSpace - maxOuterSize) / 2;

  // Use radius that fits all nodes
  const radius = Math.max(minRadius, Math.min(maxRadius, availableSpace / 3));

  // Position hub at center
  const positionedNodes: PositionedNode[] = [];

  positionedNodes.push({
    id: hubGraphNode.id,
    x: centerX - hubSize.defaultW / 2,
    y: centerY - hubSize.defaultH / 2,
    width: hubSize.defaultW,
    height: hubSize.defaultH,
    node: hubGraphNode,
  });

  // Position outer nodes in a circle
  const angleStep = sortedOuterNodes.length > 0
    ? (2 * Math.PI) / sortedOuterNodes.length
    : 0;

  for (let i = 0; i < sortedOuterNodes.length; i++) {
    const node = sortedOuterNodes[i];
    const size = getNodeSize(node.type || 'default');
    const angle = startAngle + i * angleStep;

    const x = centerX + radius * Math.cos(angle) - size.defaultW / 2;
    const y = centerY + radius * Math.sin(angle) - size.defaultH / 2;

    positionedNodes.push({
      id: node.id,
      x,
      y,
      width: size.defaultW,
      height: size.defaultH,
      node,
    });
  }

  // Create node lookup
  const nodeMap = new Map<string, PositionedNode>();
  for (const node of positionedNodes) {
    nodeMap.set(node.id, node);
  }

  // Calculate edge points (straight lines from center to outer)
  const positionedEdges: PositionedEdge[] = edges.map(edge => {
    const fromNode = nodeMap.get(edge.from);
    const toNode = nodeMap.get(edge.to);

    const points: Array<{ x: number; y: number }> = [];
    if (fromNode && toNode) {
      points.push({
        x: fromNode.x + fromNode.width / 2,
        y: fromNode.y + fromNode.height / 2,
      });
      points.push({
        x: toNode.x + toNode.width / 2,
        y: toNode.y + toNode.height / 2,
      });
    }

    return {
      from: edge.from,
      to: edge.to,
      points,
      edge,
    };
  });

  // Handle groups (arc segments for radial groups)
  const positionedGroups: PositionedGroup[] = [];
  if (graph.groups) {
    for (const group of graph.groups) {
      const memberNodes = group.members
        .map(id => nodeMap.get(id))
        .filter((n): n is PositionedNode => n !== undefined);

      if (memberNodes.length === 0) continue;

      // Calculate bounding box for group
      const minX = Math.min(...memberNodes.map(n => n.x)) - 0.1;
      const minY = Math.min(...memberNodes.map(n => n.y)) - 0.1;
      const maxX = Math.max(...memberNodes.map(n => n.x + n.width)) + 0.1;
      const maxY = Math.max(...memberNodes.map(n => n.y + n.height)) + 0.1;

      positionedGroups.push({
        id: group.id,
        x: minX,
        y: minY,
        width: maxX - minX,
        height: maxY - minY,
        group,
      });
    }
  }

  // Calculate actual bounds
  const allX = positionedNodes.flatMap(n => [n.x, n.x + n.width]);
  const allY = positionedNodes.flatMap(n => [n.y, n.y + n.height]);
  const actualWidth = Math.max(...allX) - Math.min(...allX);
  const actualHeight = Math.max(...allY) - Math.min(...allY);

  return {
    nodes: positionedNodes,
    edges: positionedEdges,
    groups: positionedGroups,
    width: actualWidth,
    height: actualHeight,
  };
}

/**
 * Convenience function for multi-ring radial layout.
 * Places nodes in concentric rings based on distance from hub.
 */
export function multiRingRadialLayout(
  graph: GraphDefinition,
  options: RadialLayoutOptions & { rings?: number }
): GraphLayout {
  const { rings = 2, ...baseOptions } = options;

  // For now, delegate to single-ring layout
  // A full implementation would calculate BFS distance from hub
  // and place nodes in corresponding rings
  return radialLayout(graph, baseOptions);
}
