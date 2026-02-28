/**
 * Graph Classifier
 *
 * Analyzes graph structure to determine the best layout algorithm.
 * Detects patterns: linear, tree, hub-spoke, cyclic, general.
 */

import type { GraphDefinition, GraphNode, GraphEdge } from '../types/index.js';

/**
 * Classification result for a graph.
 */
export interface GraphClassification {
  /** Primary layout type to use */
  layoutType: 'dagre' | 'tree' | 'radial' | 'force';
  /** Graph structure characteristics */
  characteristics: {
    isLinear: boolean;
    isTree: boolean;
    isHubSpoke: boolean;
    hasCycles: boolean;
    isDisconnected: boolean;
  };
  /** Detected hub node (if hub-spoke pattern) */
  hubNode?: string;
  /** Root nodes (if tree structure) */
  rootNodes: string[];
  /** Number of connected components */
  componentCount: number;
}

/**
 * Build adjacency list from edges.
 */
function buildAdjacencyList(
  nodes: GraphNode[],
  edges: GraphEdge[]
): Map<string, Set<string>> {
  const adj = new Map<string, Set<string>>();

  // Initialize all nodes
  for (const node of nodes) {
    adj.set(node.id, new Set());
  }

  // Add edges (directed)
  for (const edge of edges) {
    const fromSet = adj.get(edge.from);
    if (fromSet) {
      fromSet.add(edge.to);
    }
  }

  return adj;
}

/**
 * Build undirected adjacency list.
 */
function buildUndirectedAdjacencyList(
  nodes: GraphNode[],
  edges: GraphEdge[]
): Map<string, Set<string>> {
  const adj = new Map<string, Set<string>>();

  for (const node of nodes) {
    adj.set(node.id, new Set());
  }

  for (const edge of edges) {
    adj.get(edge.from)?.add(edge.to);
    adj.get(edge.to)?.add(edge.from);
  }

  return adj;
}

/**
 * Count in-degree and out-degree for each node.
 */
function computeDegrees(
  nodes: GraphNode[],
  edges: GraphEdge[]
): Map<string, { inDegree: number; outDegree: number }> {
  const degrees = new Map<string, { inDegree: number; outDegree: number }>();

  for (const node of nodes) {
    degrees.set(node.id, { inDegree: 0, outDegree: 0 });
  }

  for (const edge of edges) {
    const fromDeg = degrees.get(edge.from);
    const toDeg = degrees.get(edge.to);
    if (fromDeg) fromDeg.outDegree++;
    if (toDeg) toDeg.inDegree++;
  }

  return degrees;
}

/**
 * Find connected components using BFS.
 */
function findConnectedComponents(
  nodes: GraphNode[],
  adj: Map<string, Set<string>>
): string[][] {
  const visited = new Set<string>();
  const components: string[][] = [];

  for (const node of nodes) {
    if (visited.has(node.id)) continue;

    const component: string[] = [];
    const queue = [node.id];

    while (queue.length > 0) {
      const current = queue.shift()!;
      if (visited.has(current)) continue;

      visited.add(current);
      component.push(current);

      const neighbors = adj.get(current);
      if (neighbors) {
        for (const neighbor of neighbors) {
          if (!visited.has(neighbor)) {
            queue.push(neighbor);
          }
        }
      }
    }

    if (component.length > 0) {
      components.push(component);
    }
  }

  return components;
}

/**
 * Detect if the graph has cycles using DFS.
 */
function hasCycles(
  nodes: GraphNode[],
  adj: Map<string, Set<string>>
): boolean {
  const WHITE = 0; // Not visited
  const GRAY = 1;  // In current path
  const BLACK = 2; // Fully processed

  const color = new Map<string, number>();
  for (const node of nodes) {
    color.set(node.id, WHITE);
  }

  function dfs(nodeId: string): boolean {
    color.set(nodeId, GRAY);

    const neighbors = adj.get(nodeId);
    if (neighbors) {
      for (const neighbor of neighbors) {
        if (color.get(neighbor) === GRAY) {
          return true; // Back edge found = cycle
        }
        if (color.get(neighbor) === WHITE && dfs(neighbor)) {
          return true;
        }
      }
    }

    color.set(nodeId, BLACK);
    return false;
  }

  for (const node of nodes) {
    if (color.get(node.id) === WHITE && dfs(node.id)) {
      return true;
    }
  }

  return false;
}

/**
 * Check if graph is a linear chain.
 */
function isLinearGraph(
  nodes: GraphNode[],
  degrees: Map<string, { inDegree: number; outDegree: number }>
): boolean {
  if (nodes.length < 2) return true;

  let startCount = 0;
  let endCount = 0;
  let middleCount = 0;

  for (const node of nodes) {
    const deg = degrees.get(node.id);
    if (!deg) continue;

    const totalIn = deg.inDegree;
    const totalOut = deg.outDegree;

    if (totalIn === 0 && totalOut === 1) {
      startCount++;
    } else if (totalIn === 1 && totalOut === 0) {
      endCount++;
    } else if (totalIn === 1 && totalOut === 1) {
      middleCount++;
    } else {
      return false; // Branching detected
    }
  }

  return startCount === 1 && endCount === 1 && middleCount === nodes.length - 2;
}

/**
 * Check if graph is a tree (connected, no cycles, single root).
 */
function isTreeGraph(
  nodes: GraphNode[],
  edges: GraphEdge[],
  degrees: Map<string, { inDegree: number; outDegree: number }>,
  componentCount: number
): { isTree: boolean; roots: string[] } {
  // Must be connected
  if (componentCount !== 1) {
    return { isTree: false, roots: [] };
  }

  // Edge count must be n-1 for a tree
  if (edges.length !== nodes.length - 1) {
    return { isTree: false, roots: [] };
  }

  // Find root nodes (in-degree 0)
  const roots: string[] = [];
  for (const node of nodes) {
    const deg = degrees.get(node.id);
    if (deg && deg.inDegree === 0) {
      roots.push(node.id);
    }
  }

  // Tree should have exactly one root
  return { isTree: roots.length === 1, roots };
}

/**
 * Check if graph is hub-and-spoke pattern.
 */
function isHubSpokeGraph(
  nodes: GraphNode[],
  edges: GraphEdge[],
  undirectedAdj: Map<string, Set<string>>
): { isHubSpoke: boolean; hubNode?: string } {
  if (nodes.length < 3) {
    return { isHubSpoke: false };
  }

  // Find node with highest degree
  let maxDegree = 0;
  let hubCandidate: string | undefined;

  for (const node of nodes) {
    const neighbors = undirectedAdj.get(node.id);
    const degree = neighbors?.size || 0;
    if (degree > maxDegree) {
      maxDegree = degree;
      hubCandidate = node.id;
    }
  }

  if (!hubCandidate) {
    return { isHubSpoke: false };
  }

  // Hub should connect to most/all other nodes
  const hubNeighbors = undirectedAdj.get(hubCandidate);
  const hubDegree = hubNeighbors?.size || 0;

  // Spoke nodes should only connect to hub (degree 1)
  let spokeCount = 0;
  for (const node of nodes) {
    if (node.id === hubCandidate) continue;
    const neighbors = undirectedAdj.get(node.id);
    if (neighbors?.size === 1 && neighbors.has(hubCandidate)) {
      spokeCount++;
    }
  }

  // At least 60% of non-hub nodes should be pure spokes
  // Also require at least 3 spokes to distinguish from linear chains
  const nonHubCount = nodes.length - 1;
  const isHubSpoke = spokeCount >= 3 && spokeCount >= nonHubCount * 0.6 && hubDegree >= nonHubCount * 0.6;

  return { isHubSpoke, hubNode: isHubSpoke ? hubCandidate : undefined };
}

/**
 * Classify a graph to determine the best layout algorithm.
 */
export function classifyGraphLayout(graph: GraphDefinition): GraphClassification {
  const { nodes, edges } = graph;

  if (!nodes || nodes.length === 0) {
    return {
      layoutType: 'dagre',
      characteristics: {
        isLinear: false,
        isTree: false,
        isHubSpoke: false,
        hasCycles: false,
        isDisconnected: true,
      },
      rootNodes: [],
      componentCount: 0,
    };
  }

  const edgeList = edges || [];
  const directedAdj = buildAdjacencyList(nodes, edgeList);
  const undirectedAdj = buildUndirectedAdjacencyList(nodes, edgeList);
  const degrees = computeDegrees(nodes, edgeList);
  const components = findConnectedComponents(nodes, undirectedAdj);
  const componentCount = components.length;
  const cyclic = hasCycles(nodes, directedAdj);

  const isLinear = isLinearGraph(nodes, degrees);
  const { isTree, roots } = isTreeGraph(nodes, edgeList, degrees, componentCount);
  const { isHubSpoke, hubNode } = isHubSpokeGraph(nodes, edgeList, undirectedAdj);

  // Determine best layout algorithm
  let layoutType: GraphClassification['layoutType'] = 'dagre';

  if (cyclic) {
    // Force-directed works well for cyclic graphs
    layoutType = 'force';
  } else if (isLinear) {
    // Linear chains work best with dagre
    layoutType = 'dagre';
  } else if (isHubSpoke) {
    // Hub-spoke patterns work best with radial layout
    // (check before tree since hub-spoke is also technically a tree)
    layoutType = 'radial';
  } else if (isTree) {
    layoutType = 'tree';
  } else if (componentCount > 1) {
    // Disconnected graphs work better with force layout
    layoutType = 'force';
  } else {
    // Default to dagre for DAGs and general hierarchies
    layoutType = 'dagre';
  }

  return {
    layoutType,
    characteristics: {
      isLinear,
      isTree,
      isHubSpoke,
      hasCycles: cyclic,
      isDisconnected: componentCount > 1,
    },
    hubNode,
    rootNodes: roots,
    componentCount,
  };
}

/**
 * Get layout recommendation with explanation.
 */
export function explainClassification(classification: GraphClassification): string {
  const { layoutType, characteristics, componentCount } = classification;

  const reasons: string[] = [];

  if (characteristics.isLinear) {
    reasons.push('linear chain structure');
  }
  if (characteristics.isTree) {
    reasons.push('tree hierarchy');
  }
  if (characteristics.isHubSpoke) {
    reasons.push('hub-and-spoke pattern');
  }
  if (characteristics.hasCycles) {
    reasons.push('contains cycles');
  }
  if (characteristics.isDisconnected) {
    reasons.push(`${componentCount} disconnected components`);
  }

  const explanation = reasons.length > 0
    ? `Detected: ${reasons.join(', ')}.`
    : 'General directed graph.';

  return `${explanation} Recommended layout: ${layoutType}.`;
}
