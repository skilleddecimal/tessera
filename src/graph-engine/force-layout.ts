/**
 * Force-Directed Layout (Fruchterman-Reingold)
 *
 * Implements the Fruchterman-Reingold force-directed graph layout algorithm.
 * Good for general graphs, especially those with cycles or complex connectivity.
 */

import type { GraphDefinition, GraphNode, GraphEdge } from '../types/index.js';
import type { GraphLayout, PositionedNode, PositionedEdge, PositionedGroup } from './dagre-layout.js';
import { getNodeSize } from './node-styles.js';

/**
 * Options for force-directed layout.
 */
export interface ForceLayoutOptions {
  /** Available width for the graph (inches) */
  width: number;
  /** Available height for the graph (inches) */
  height: number;
  /** Number of iterations */
  iterations?: number;
  /** Cooling factor (0-1, typically 0.95) */
  coolingFactor?: number;
  /** Initial temperature */
  initialTemp?: number;
  /** Padding around the graph */
  padding?: number;
}

/**
 * Internal node with position and displacement.
 */
interface ForceNode {
  id: string;
  x: number;
  y: number;
  dx: number;
  dy: number;
  width: number;
  height: number;
  node: GraphNode;
}

/**
 * Calculate distance between two nodes.
 */
function distance(a: ForceNode, b: ForceNode): number {
  const dx = a.x - b.x;
  const dy = a.y - b.y;
  return Math.sqrt(dx * dx + dy * dy) || 0.001; // Avoid division by zero
}

/**
 * Calculate repulsive force between two nodes.
 * F_rep = k^2 / d
 */
function repulsiveForce(d: number, k: number): number {
  return (k * k) / d;
}

/**
 * Calculate attractive force for connected nodes.
 * F_attr = d^2 / k
 */
function attractiveForce(d: number, k: number): number {
  return (d * d) / k;
}

/**
 * Clamp a value between min and max.
 */
function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

/**
 * Layout a graph using Fruchterman-Reingold force-directed algorithm.
 */
export function forceLayout(
  graph: GraphDefinition,
  options: ForceLayoutOptions
): GraphLayout {
  const {
    width,
    height,
    iterations = 100,
    coolingFactor = 0.95,
    initialTemp = Math.max(width, height) / 2,
    padding = 0.2,
  } = options;

  const nodes = graph.nodes || [];
  const edges = graph.edges || [];

  if (nodes.length === 0) {
    return { nodes: [], edges: [], groups: [], width: 0, height: 0 };
  }

  // Calculate ideal edge length based on area
  const area = (width - 2 * padding) * (height - 2 * padding);
  const k = Math.sqrt(area / nodes.length);

  // Initialize nodes with random positions
  const forceNodes: ForceNode[] = nodes.map((node, i) => {
    const size = getNodeSize(node.type || 'default');
    // Initialize in a circle to avoid overlap
    const angle = (2 * Math.PI * i) / nodes.length;
    const radius = Math.min(width, height) / 4;
    return {
      id: node.id,
      x: width / 2 + radius * Math.cos(angle),
      y: height / 2 + radius * Math.sin(angle),
      dx: 0,
      dy: 0,
      width: size.defaultW,
      height: size.defaultH,
      node,
    };
  });

  // Create node lookup
  const nodeMap = new Map<string, ForceNode>();
  for (const node of forceNodes) {
    nodeMap.set(node.id, node);
  }

  // Run iterations
  let temp = initialTemp;

  for (let iter = 0; iter < iterations; iter++) {
    // Reset displacements
    for (const node of forceNodes) {
      node.dx = 0;
      node.dy = 0;
    }

    // Calculate repulsive forces (all pairs)
    for (let i = 0; i < forceNodes.length; i++) {
      for (let j = i + 1; j < forceNodes.length; j++) {
        const u = forceNodes[i];
        const v = forceNodes[j];
        const d = distance(u, v);
        const force = repulsiveForce(d, k);

        // Direction from v to u
        const dx = (u.x - v.x) / d;
        const dy = (u.y - v.y) / d;

        // Apply force to both nodes (opposite directions)
        u.dx += dx * force;
        u.dy += dy * force;
        v.dx -= dx * force;
        v.dy -= dy * force;
      }
    }

    // Calculate attractive forces (connected pairs)
    for (const edge of edges) {
      const u = nodeMap.get(edge.from);
      const v = nodeMap.get(edge.to);
      if (!u || !v) continue;

      const d = distance(u, v);
      const force = attractiveForce(d, k);

      // Direction from u to v
      const dx = (v.x - u.x) / d;
      const dy = (v.y - u.y) / d;

      // Apply force to both nodes
      u.dx += dx * force;
      u.dy += dy * force;
      v.dx -= dx * force;
      v.dy -= dy * force;
    }

    // Apply displacements with temperature limiting
    for (const node of forceNodes) {
      const dispLen = Math.sqrt(node.dx * node.dx + node.dy * node.dy) || 0.001;
      const cappedDisp = Math.min(dispLen, temp);

      node.x += (node.dx / dispLen) * cappedDisp;
      node.y += (node.dy / dispLen) * cappedDisp;

      // Keep within bounds
      node.x = clamp(node.x, padding + node.width / 2, width - padding - node.width / 2);
      node.y = clamp(node.y, padding + node.height / 2, height - padding - node.height / 2);
    }

    // Cool down
    temp *= coolingFactor;
  }

  // Convert to PositionedNode format (top-left coordinates)
  const positionedNodes: PositionedNode[] = forceNodes.map(fn => ({
    id: fn.id,
    x: fn.x - fn.width / 2,
    y: fn.y - fn.height / 2,
    width: fn.width,
    height: fn.height,
    node: fn.node,
  }));

  // Calculate edge points
  const positionedEdges: PositionedEdge[] = edges.map(edge => {
    const fromNode = forceNodes.find(n => n.id === edge.from);
    const toNode = forceNodes.find(n => n.id === edge.to);

    const points: Array<{ x: number; y: number }> = [];
    if (fromNode && toNode) {
      points.push({ x: fromNode.x, y: fromNode.y });
      points.push({ x: toNode.x, y: toNode.y });
    }

    return {
      from: edge.from,
      to: edge.to,
      points,
      edge,
    };
  });

  // Handle groups (position based on member nodes)
  const positionedGroups: PositionedGroup[] = [];
  if (graph.groups) {
    for (const group of graph.groups) {
      const memberNodes = group.members
        .map(id => forceNodes.find(n => n.id === id))
        .filter((n): n is ForceNode => n !== undefined);

      if (memberNodes.length === 0) continue;

      // Calculate bounding box
      const minX = Math.min(...memberNodes.map(n => n.x - n.width / 2)) - 0.1;
      const minY = Math.min(...memberNodes.map(n => n.y - n.height / 2)) - 0.1;
      const maxX = Math.max(...memberNodes.map(n => n.x + n.width / 2)) + 0.1;
      const maxY = Math.max(...memberNodes.map(n => n.y + n.height / 2)) + 0.1;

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
