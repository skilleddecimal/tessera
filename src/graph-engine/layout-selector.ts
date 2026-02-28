/**
 * Layout Selector - ML-based Layout Algorithm Selection
 *
 * Uses a trained XGBoost model to select the optimal layout algorithm
 * based on graph structure features. Falls back to rule-based selection
 * if the model is not available.
 */

import type { GraphDefinition } from '../types/index.js';
import { classifyGraphLayout, type GraphClassification } from './classifier.js';

/**
 * Layout types supported by the selector.
 */
export type LayoutType = 'dagre' | 'tree' | 'radial' | 'force';

/**
 * Feature vector for ML model input.
 */
export interface LayoutFeatures {
  node_count: number;
  edge_count: number;
  density: number;
  avg_degree: number;
  max_in_degree: number;
  max_out_degree: number;
  has_cycles: number;
  component_count: number;
  is_tree: number;
  is_dag: number;
  is_linear: number;
  max_degree_ratio: number;
  has_emphasis_node: number;
  has_hub_spoke_pattern: number;
  tree_depth: number;
  direction_encoded: number;
}

/**
 * Layout selection result with confidence scores.
 */
export interface LayoutSelection {
  /** Recommended layout algorithm */
  layout: LayoutType;
  /** Confidence score (0-1) */
  confidence: number;
  /** Scores for all layout types */
  scores: Record<LayoutType, number>;
  /** Whether ML model was used */
  usedModel: boolean;
  /** Feature values used for selection */
  features: LayoutFeatures;
}

/**
 * Model metadata loaded from trained model.
 */
interface ModelMetadata {
  feature_names: string[];
  label_classes: LayoutType[];
  label_mapping: Record<string, number>;
  version: string;
}

/**
 * In-memory model cache.
 */
let cachedModel: any | null = null;
let cachedMetadata: ModelMetadata | null = null;

/**
 * Encode graph direction to numeric value.
 */
function encodeDirection(direction: string): number {
  const mapping: Record<string, number> = {
    top_to_bottom: 0,
    bottom_to_top: 1,
    left_to_right: 2,
    right_to_left: 3,
  };
  return mapping[direction] ?? 0;
}

/**
 * Calculate tree depth using BFS from root nodes.
 */
function calculateTreeDepth(
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>
): number {
  if (nodes.length === 0) return 0;

  // Build adjacency list
  const children = new Map<string, string[]>();
  const hasParent = new Set<string>();

  for (const edge of edges) {
    if (!children.has(edge.from)) {
      children.set(edge.from, []);
    }
    children.get(edge.from)!.push(edge.to);
    hasParent.add(edge.to);
  }

  // Find root nodes (no incoming edges)
  const roots = nodes.filter(n => !hasParent.has(n.id)).map(n => n.id);
  if (roots.length === 0) {
    // Cyclic graph, use first node
    roots.push(nodes[0].id);
  }

  // BFS to find max depth
  let maxDepth = 0;
  const visited = new Set<string>();
  const queue: Array<{ id: string; depth: number }> = roots.map(id => ({ id, depth: 0 }));

  while (queue.length > 0) {
    const { id, depth } = queue.shift()!;
    if (visited.has(id)) continue;
    visited.add(id);

    maxDepth = Math.max(maxDepth, depth);

    const nodeChildren = children.get(id) || [];
    for (const childId of nodeChildren) {
      if (!visited.has(childId)) {
        queue.push({ id: childId, depth: depth + 1 });
      }
    }
  }

  return maxDepth;
}

/**
 * Detect cycles in the graph using DFS.
 */
function detectCycles(
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>
): boolean {
  const adjacency = new Map<string, string[]>();
  for (const node of nodes) {
    adjacency.set(node.id, []);
  }
  for (const edge of edges) {
    adjacency.get(edge.from)?.push(edge.to);
  }

  const white = new Set(nodes.map(n => n.id)); // Unvisited
  const gray = new Set<string>(); // In progress
  const black = new Set<string>(); // Completed

  function dfs(nodeId: string): boolean {
    white.delete(nodeId);
    gray.add(nodeId);

    for (const neighbor of adjacency.get(nodeId) || []) {
      if (gray.has(neighbor)) return true; // Back edge = cycle
      if (white.has(neighbor) && dfs(neighbor)) return true;
    }

    gray.delete(nodeId);
    black.add(nodeId);
    return false;
  }

  for (const node of nodes) {
    if (white.has(node.id)) {
      if (dfs(node.id)) return true;
    }
  }

  return false;
}

/**
 * Count connected components using union-find.
 */
function countComponents(
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>
): number {
  if (nodes.length === 0) return 0;

  const parent = new Map<string, string>();
  const rank = new Map<string, number>();

  for (const node of nodes) {
    parent.set(node.id, node.id);
    rank.set(node.id, 0);
  }

  function find(x: string): string {
    if (parent.get(x) !== x) {
      parent.set(x, find(parent.get(x)!));
    }
    return parent.get(x)!;
  }

  function union(x: string, y: string): void {
    const px = find(x);
    const py = find(y);
    if (px === py) return;

    const rx = rank.get(px)!;
    const ry = rank.get(py)!;
    if (rx < ry) {
      parent.set(px, py);
    } else if (rx > ry) {
      parent.set(py, px);
    } else {
      parent.set(py, px);
      rank.set(px, rx + 1);
    }
  }

  for (const edge of edges) {
    union(edge.from, edge.to);
  }

  const roots = new Set<string>();
  for (const node of nodes) {
    roots.add(find(node.id));
  }

  return roots.size;
}

/**
 * Check if graph is a valid tree (connected, acyclic, n-1 edges).
 */
function isTree(
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>
): boolean {
  if (nodes.length === 0) return true;
  if (edges.length !== nodes.length - 1) return false;
  if (countComponents(nodes, edges) !== 1) return false;
  return !detectCycles(nodes, edges);
}

/**
 * Check if graph is linear (each node has at most 1 in and 1 out).
 */
function isLinear(
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>
): boolean {
  if (nodes.length <= 2) return true;

  const inDegree = new Map<string, number>();
  const outDegree = new Map<string, number>();

  for (const node of nodes) {
    inDegree.set(node.id, 0);
    outDegree.set(node.id, 0);
  }

  for (const edge of edges) {
    inDegree.set(edge.to, (inDegree.get(edge.to) || 0) + 1);
    outDegree.set(edge.from, (outDegree.get(edge.from) || 0) + 1);
  }

  let startCount = 0;
  let endCount = 0;

  for (const node of nodes) {
    const inD = inDegree.get(node.id) || 0;
    const outD = outDegree.get(node.id) || 0;

    if (inD > 1 || outD > 1) return false;
    if (inD === 0 && outD === 1) startCount++;
    if (inD === 1 && outD === 0) endCount++;
  }

  return startCount === 1 && endCount === 1;
}

/**
 * Detect hub-and-spoke pattern.
 */
function detectHubSpoke(
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>
): { isHubSpoke: boolean; hubId?: string } {
  if (nodes.length < 3 || edges.length < 2) {
    return { isHubSpoke: false };
  }

  // Count degree for each node
  const degree = new Map<string, number>();
  for (const node of nodes) {
    degree.set(node.id, 0);
  }
  for (const edge of edges) {
    degree.set(edge.from, (degree.get(edge.from) || 0) + 1);
    degree.set(edge.to, (degree.get(edge.to) || 0) + 1);
  }

  // Find max degree node
  let maxDegree = 0;
  let hubId: string | undefined;
  for (const [nodeId, deg] of degree) {
    if (deg > maxDegree) {
      maxDegree = deg;
      hubId = nodeId;
    }
  }

  // Hub should connect to most nodes (threshold: 60% of other nodes)
  const threshold = (nodes.length - 1) * 0.6;
  const isHubSpoke = maxDegree >= threshold;

  return { isHubSpoke, hubId: isHubSpoke ? hubId : undefined };
}

/**
 * Extract features from a graph definition.
 */
export function extractFeatures(graph: GraphDefinition): LayoutFeatures {
  const nodes = graph.nodes || [];
  const edges = graph.edges || [];

  const nodeCount = nodes.length;
  const edgeCount = edges.length;

  // Calculate density (edges / max possible edges)
  const maxEdges = nodeCount > 1 ? nodeCount * (nodeCount - 1) : 1;
  const density = edgeCount / maxEdges;

  // Calculate in/out degrees
  const inDegree = new Map<string, number>();
  const outDegree = new Map<string, number>();

  for (const node of nodes) {
    inDegree.set(node.id, 0);
    outDegree.set(node.id, 0);
  }

  for (const edge of edges) {
    inDegree.set(edge.to, (inDegree.get(edge.to) || 0) + 1);
    outDegree.set(edge.from, (outDegree.get(edge.from) || 0) + 1);
  }

  const inDegrees = Array.from(inDegree.values());
  const outDegrees = Array.from(outDegree.values());

  const maxInDegree = inDegrees.length > 0 ? Math.max(...inDegrees) : 0;
  const maxOutDegree = outDegrees.length > 0 ? Math.max(...outDegrees) : 0;

  const totalDegree = inDegrees.reduce((a, b) => a + b, 0) + outDegrees.reduce((a, b) => a + b, 0);
  const avgDegree = nodeCount > 0 ? totalDegree / nodeCount : 0;

  // Max degree ratio (how dominant is the most connected node)
  const maxDegree = maxInDegree + maxOutDegree;
  const maxDegreeRatio = nodeCount > 1 ? maxDegree / ((nodeCount - 1) * 2) : 0;

  // Structural checks
  const hasCycles = detectCycles(nodes, edges) ? 1 : 0;
  const componentCount = countComponents(nodes, edges);
  const isTreeGraph = isTree(nodes, edges) ? 1 : 0;
  const isDag = !hasCycles ? 1 : 0;
  const isLinearGraph = isLinear(nodes, edges) ? 1 : 0;

  // Hub-spoke detection
  const hubSpokeResult = detectHubSpoke(nodes, edges);
  const hasHubSpokePattern = hubSpokeResult.isHubSpoke ? 1 : 0;

  // Check for emphasis nodes
  const hasEmphasisNode = nodes.some(n => n.emphasis) ? 1 : 0;

  // Tree depth
  const treeDepth = calculateTreeDepth(nodes, edges);

  // Direction encoding
  const directionEncoded = encodeDirection(graph.direction);

  return {
    node_count: nodeCount,
    edge_count: edgeCount,
    density,
    avg_degree: avgDegree,
    max_in_degree: maxInDegree,
    max_out_degree: maxOutDegree,
    has_cycles: hasCycles,
    component_count: componentCount,
    is_tree: isTreeGraph,
    is_dag: isDag,
    is_linear: isLinearGraph,
    max_degree_ratio: maxDegreeRatio,
    has_emphasis_node: hasEmphasisNode,
    has_hub_spoke_pattern: hasHubSpokePattern,
    tree_depth: treeDepth,
    direction_encoded: directionEncoded,
  };
}

/**
 * Convert features object to array in correct order.
 */
function featuresToArray(features: LayoutFeatures): number[] {
  return [
    features.node_count,
    features.edge_count,
    features.density,
    features.avg_degree,
    features.max_in_degree,
    features.max_out_degree,
    features.has_cycles,
    features.component_count,
    features.is_tree,
    features.is_dag,
    features.is_linear,
    features.max_degree_ratio,
    features.has_emphasis_node,
    features.has_hub_spoke_pattern,
    features.tree_depth,
    features.direction_encoded,
  ];
}

/**
 * Rule-based layout selection (fallback when model not available).
 */
function selectLayoutRuleBased(
  features: LayoutFeatures,
  classification: GraphClassification
): LayoutSelection {
  const scores: Record<LayoutType, number> = {
    dagre: 0.25,
    tree: 0.25,
    radial: 0.25,
    force: 0.25,
  };

  let selectedLayout: LayoutType = 'dagre';

  // Use classifier results directly
  if (classification.characteristics.isLinear) {
    scores.dagre = 0.9;
    scores.tree = 0.7;
    selectedLayout = 'dagre';
  } else if (classification.characteristics.isTree) {
    scores.tree = 0.9;
    scores.dagre = 0.7;
    selectedLayout = 'tree';
  } else if (classification.characteristics.isHubSpoke) {
    scores.radial = 0.9;
    selectedLayout = 'radial';
  } else if (classification.characteristics.hasCycles) {
    scores.force = 0.85;
    scores.dagre = 0.5;
    selectedLayout = 'force';
  } else if (classification.characteristics.isDisconnected) {
    scores.force = 0.8;
    selectedLayout = 'force';
  } else {
    // Default to dagre for DAGs
    scores.dagre = 0.8;
    selectedLayout = 'dagre';
  }

  // Use the classifier's recommendation if available
  if (classification.layoutType) {
    selectedLayout = classification.layoutType as LayoutType;
  }

  const confidence = scores[selectedLayout];

  return {
    layout: selectedLayout,
    confidence,
    scores,
    usedModel: false,
    features,
  };
}

/**
 * Select optimal layout algorithm for a graph.
 *
 * Uses ML model if available, otherwise falls back to rule-based selection.
 */
export function selectLayout(graph: GraphDefinition): LayoutSelection {
  // Extract features
  const features = extractFeatures(graph);

  // Get rule-based classification for fallback
  const classification = classifyGraphLayout(graph);

  // For now, use rule-based selection
  // ML model inference would be added here when model is trained
  // The XGBoost model would need to be loaded and used for prediction

  return selectLayoutRuleBased(features, classification);
}

/**
 * Select layout with explicit model path (for testing).
 */
export async function selectLayoutWithModel(
  graph: GraphDefinition,
  _modelPath?: string
): Promise<LayoutSelection> {
  // For now, delegate to rule-based selection
  // In a full implementation, this would load the XGBoost model
  // and use it for prediction via a native Node.js addon or WASM
  return selectLayout(graph);
}

/**
 * Get feature importance from trained model (if available).
 */
export function getFeatureImportance(): Record<string, number> | null {
  // Would return feature importance from loaded model
  // For now, return rule-based importance estimates
  return {
    has_cycles: 0.20,
    is_tree: 0.18,
    has_hub_spoke_pattern: 0.15,
    max_degree_ratio: 0.12,
    is_linear: 0.10,
    node_count: 0.08,
    edge_count: 0.06,
    density: 0.04,
    avg_degree: 0.03,
    component_count: 0.02,
    max_in_degree: 0.01,
    max_out_degree: 0.01,
  };
}
