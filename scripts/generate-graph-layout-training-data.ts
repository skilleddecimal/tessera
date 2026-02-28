#!/usr/bin/env npx tsx
/**
 * Graph Layout Training Data Generator
 *
 * Generates training data for the ML-based graph layout selector.
 * Creates (feature_vector, layout_label) pairs for XGBoost training.
 *
 * Labels: dagre, tree, radial, force
 * Features: 16 graph structure features
 *
 * Usage:
 *   npx tsx scripts/generate-graph-layout-training-data.ts --samples 20000
 */

import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// Types
interface GraphNode {
  id: string;
  label: string;
  type?: string;
  emphasis?: boolean;
}

interface GraphEdge {
  from: string;
  to: string;
}

interface GraphDefinition {
  direction: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

type LayoutType = 'dagre' | 'tree' | 'radial' | 'force';

/**
 * Seeded random number generator for reproducibility.
 */
class SeededRandom {
  private seed: number;

  constructor(seed: number = 42) {
    this.seed = seed;
  }

  next(): number {
    this.seed = (this.seed * 1103515245 + 12345) & 0x7fffffff;
    return this.seed / 0x7fffffff;
  }

  nextInt(min: number, max: number): number {
    return Math.floor(this.next() * (max - min + 1)) + min;
  }

  choice<T>(array: T[]): T {
    return array[Math.floor(this.next() * array.length)];
  }

  shuffle<T>(array: T[]): T[] {
    const result = [...array];
    for (let i = result.length - 1; i > 0; i--) {
      const j = Math.floor(this.next() * (i + 1));
      [result[i], result[j]] = [result[j], result[i]];
    }
    return result;
  }
}

/**
 * Generate a linear chain graph.
 */
function generateLinearGraph(rng: SeededRandom, nodeCount: number): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  for (let i = 0; i < nodeCount; i++) {
    nodes.push({ id: `n${i}`, label: `Step ${i + 1}`, type: 'process' });
    if (i > 0) {
      edges.push({ from: `n${i - 1}`, to: `n${i}` });
    }
  }

  return {
    direction: rng.choice(['top_to_bottom', 'left_to_right']),
    nodes,
    edges,
  };
}

/**
 * Generate a tree graph.
 */
function generateTreeGraph(rng: SeededRandom, depth: number, branching: number): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  let nodeId = 0;
  const queue: Array<{ id: string; level: number }> = [];

  // Root node
  const rootId = `n${nodeId++}`;
  nodes.push({ id: rootId, label: 'Root', type: 'process' });
  queue.push({ id: rootId, level: 0 });

  while (queue.length > 0) {
    const { id: parentId, level } = queue.shift()!;

    if (level >= depth) continue;

    // Add children
    const childCount = rng.nextInt(1, branching);
    for (let i = 0; i < childCount; i++) {
      const childId = `n${nodeId++}`;
      nodes.push({ id: childId, label: `Node ${nodeId}`, type: 'process' });
      edges.push({ from: parentId, to: childId });
      queue.push({ id: childId, level: level + 1 });
    }
  }

  return {
    direction: rng.choice(['top_to_bottom', 'left_to_right']),
    nodes,
    edges,
  };
}

/**
 * Generate a hub-and-spoke graph.
 */
function generateHubSpokeGraph(rng: SeededRandom, spokeCount: number): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  // Hub node
  nodes.push({ id: 'hub', label: 'Central Hub', type: 'service', emphasis: true });

  // Spoke nodes
  for (let i = 0; i < spokeCount; i++) {
    const spokeId = `spoke${i}`;
    nodes.push({ id: spokeId, label: `Spoke ${i + 1}`, type: 'process' });

    // Randomly connect hub to spoke or spoke to hub
    if (rng.next() > 0.5) {
      edges.push({ from: 'hub', to: spokeId });
    } else {
      edges.push({ from: spokeId, to: 'hub' });
    }
  }

  return {
    direction: 'top_to_bottom',
    nodes,
    edges,
  };
}

/**
 * Generate a cyclic graph.
 */
function generateCyclicGraph(rng: SeededRandom, nodeCount: number, extraEdges: number): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  // Create nodes
  for (let i = 0; i < nodeCount; i++) {
    nodes.push({ id: `n${i}`, label: `Node ${i + 1}`, type: 'process' });
  }

  // Create a cycle
  for (let i = 0; i < nodeCount; i++) {
    edges.push({ from: `n${i}`, to: `n${(i + 1) % nodeCount}` });
  }

  // Add extra random edges
  for (let i = 0; i < extraEdges; i++) {
    const from = rng.nextInt(0, nodeCount - 1);
    let to = rng.nextInt(0, nodeCount - 1);
    while (to === from) {
      to = rng.nextInt(0, nodeCount - 1);
    }
    edges.push({ from: `n${from}`, to: `n${to}` });
  }

  return {
    direction: 'top_to_bottom',
    nodes,
    edges,
  };
}

/**
 * Generate a general DAG (directed acyclic graph).
 */
function generateDAG(rng: SeededRandom, nodeCount: number, density: number): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  // Create nodes
  for (let i = 0; i < nodeCount; i++) {
    nodes.push({ id: `n${i}`, label: `Node ${i + 1}`, type: rng.choice(['process', 'decision', 'datastore']) });
  }

  // Create edges (only from lower to higher index to ensure DAG)
  for (let i = 0; i < nodeCount; i++) {
    for (let j = i + 1; j < nodeCount; j++) {
      if (rng.next() < density) {
        edges.push({ from: `n${i}`, to: `n${j}` });
      }
    }
  }

  return {
    direction: rng.choice(['top_to_bottom', 'left_to_right']),
    nodes,
    edges,
  };
}

/**
 * Generate a disconnected graph.
 */
function generateDisconnectedGraph(rng: SeededRandom, componentCount: number, nodesPerComponent: number): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  for (let c = 0; c < componentCount; c++) {
    const offset = c * nodesPerComponent;

    // Create nodes for this component
    for (let i = 0; i < nodesPerComponent; i++) {
      nodes.push({ id: `n${offset + i}`, label: `C${c + 1} Node ${i + 1}`, type: 'process' });
    }

    // Create edges within component
    for (let i = 0; i < nodesPerComponent - 1; i++) {
      edges.push({ from: `n${offset + i}`, to: `n${offset + i + 1}` });
    }
  }

  return {
    direction: 'top_to_bottom',
    nodes,
    edges,
  };
}

/**
 * Extract features from a graph.
 */
function extractFeatures(graph: GraphDefinition): number[] {
  const nodes = graph.nodes || [];
  const edges = graph.edges || [];

  const nodeCount = nodes.length;
  const edgeCount = edges.length;

  // Calculate density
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

  // Max degree ratio
  const maxDegree = maxInDegree + maxOutDegree;
  const maxDegreeRatio = nodeCount > 1 ? maxDegree / ((nodeCount - 1) * 2) : 0;

  // Detect cycles
  function detectCycles(): boolean {
    const white = new Set(nodes.map(n => n.id));
    const gray = new Set<string>();
    const adjacency = new Map<string, string[]>();

    for (const node of nodes) {
      adjacency.set(node.id, []);
    }
    for (const edge of edges) {
      adjacency.get(edge.from)?.push(edge.to);
    }

    function dfs(nodeId: string): boolean {
      white.delete(nodeId);
      gray.add(nodeId);
      for (const neighbor of adjacency.get(nodeId) || []) {
        if (gray.has(neighbor)) return true;
        if (white.has(neighbor) && dfs(neighbor)) return true;
      }
      gray.delete(nodeId);
      return false;
    }

    for (const node of nodes) {
      if (white.has(node.id) && dfs(node.id)) return true;
    }
    return false;
  }

  // Count components
  function countComponents(): number {
    if (nodes.length === 0) return 0;

    const parent = new Map<string, string>();
    for (const node of nodes) {
      parent.set(node.id, node.id);
    }

    function find(x: string): string {
      if (parent.get(x) !== x) {
        parent.set(x, find(parent.get(x)!));
      }
      return parent.get(x)!;
    }

    function union(x: string, y: string): void {
      parent.set(find(x), find(y));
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

  // Check if tree
  function isTree(): boolean {
    if (nodes.length === 0) return true;
    if (edges.length !== nodes.length - 1) return false;
    if (countComponents() !== 1) return false;
    return !detectCycles();
  }

  // Check if linear
  function isLinear(): boolean {
    if (nodes.length <= 2) return true;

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

  // Detect hub-spoke
  function detectHubSpoke(): boolean {
    if (nodes.length < 4) return false;

    let maxDeg = 0;
    let hubId: string | undefined;

    for (const node of nodes) {
      const deg = (inDegree.get(node.id) || 0) + (outDegree.get(node.id) || 0);
      if (deg > maxDeg) {
        maxDeg = deg;
        hubId = node.id;
      }
    }

    if (!hubId) return false;

    // Count spokes (nodes with degree 1 connected to hub)
    let spokeCount = 0;
    for (const node of nodes) {
      if (node.id === hubId) continue;
      const deg = (inDegree.get(node.id) || 0) + (outDegree.get(node.id) || 0);
      if (deg === 1) spokeCount++;
    }

    return spokeCount >= 3 && spokeCount >= (nodes.length - 1) * 0.6;
  }

  // Calculate tree depth
  function calculateTreeDepth(): number {
    if (nodes.length === 0) return 0;

    const children = new Map<string, string[]>();
    const hasParent = new Set<string>();

    for (const edge of edges) {
      if (!children.has(edge.from)) {
        children.set(edge.from, []);
      }
      children.get(edge.from)!.push(edge.to);
      hasParent.add(edge.to);
    }

    const roots = nodes.filter(n => !hasParent.has(n.id)).map(n => n.id);
    if (roots.length === 0) roots.push(nodes[0].id);

    let maxDepth = 0;
    const visited = new Set<string>();
    const queue: Array<{ id: string; depth: number }> = roots.map(id => ({ id, depth: 0 }));

    while (queue.length > 0) {
      const { id, depth } = queue.shift()!;
      if (visited.has(id)) continue;
      visited.add(id);

      maxDepth = Math.max(maxDepth, depth);

      for (const childId of children.get(id) || []) {
        if (!visited.has(childId)) {
          queue.push({ id: childId, depth: depth + 1 });
        }
      }
    }

    return maxDepth;
  }

  // Encode direction
  function encodeDirection(): number {
    const mapping: Record<string, number> = {
      top_to_bottom: 0,
      bottom_to_top: 1,
      left_to_right: 2,
      right_to_left: 3,
    };
    return mapping[graph.direction] ?? 0;
  }

  const hasCycles = detectCycles() ? 1 : 0;
  const componentCount = countComponents();
  const isTreeGraph = isTree() ? 1 : 0;
  const isDag = !hasCycles ? 1 : 0;
  const isLinearGraph = isLinear() ? 1 : 0;
  const hasHubSpokePattern = detectHubSpoke() ? 1 : 0;
  const hasEmphasisNode = nodes.some(n => n.emphasis) ? 1 : 0;
  const treeDepth = calculateTreeDepth();
  const directionEncoded = encodeDirection();

  return [
    nodeCount,
    edgeCount,
    density,
    avgDegree,
    maxInDegree,
    maxOutDegree,
    hasCycles,
    componentCount,
    isTreeGraph,
    isDag,
    isLinearGraph,
    maxDegreeRatio,
    hasEmphasisNode,
    hasHubSpokePattern,
    treeDepth,
    directionEncoded,
  ];
}

/**
 * Determine the ideal layout for a graph.
 */
function determineIdealLayout(graph: GraphDefinition): LayoutType {
  const features = extractFeatures(graph);
  const [
    _nodeCount,
    _edgeCount,
    _density,
    _avgDegree,
    _maxInDegree,
    _maxOutDegree,
    hasCycles,
    componentCount,
    isTree,
    _isDag,
    isLinear,
    _maxDegreeRatio,
    _hasEmphasisNode,
    hasHubSpoke,
  ] = features;

  if (hasCycles) return 'force';
  if (isLinear) return 'dagre';
  if (hasHubSpoke) return 'radial';
  if (isTree) return 'tree';
  if (componentCount > 1) return 'force';
  return 'dagre';
}

/**
 * Generate a training sample.
 */
function generateSample(rng: SeededRandom): { features: number[]; layout: LayoutType } | null {
  // Choose graph type with weighted distribution
  const graphType = rng.choice([
    'linear', 'linear',        // 2x weight for linear
    'tree', 'tree', 'tree',    // 3x weight for tree
    'hub_spoke', 'hub_spoke',  // 2x weight for hub-spoke
    'cyclic', 'cyclic',        // 2x weight for cyclic
    'dag', 'dag', 'dag',       // 3x weight for DAG
    'disconnected',            // 1x weight for disconnected
  ]);

  let graph: GraphDefinition;

  switch (graphType) {
    case 'linear':
      graph = generateLinearGraph(rng, rng.nextInt(3, 8));
      break;
    case 'tree':
      graph = generateTreeGraph(rng, rng.nextInt(2, 4), rng.nextInt(2, 4));
      break;
    case 'hub_spoke':
      graph = generateHubSpokeGraph(rng, rng.nextInt(4, 10));
      break;
    case 'cyclic':
      graph = generateCyclicGraph(rng, rng.nextInt(3, 8), rng.nextInt(1, 5));
      break;
    case 'dag':
      graph = generateDAG(rng, rng.nextInt(4, 12), rng.next() * 0.3 + 0.1);
      break;
    case 'disconnected':
      graph = generateDisconnectedGraph(rng, rng.nextInt(2, 4), rng.nextInt(2, 4));
      break;
    default:
      return null;
  }

  const features = extractFeatures(graph);
  const layout = determineIdealLayout(graph);

  return { features, layout };
}

/**
 * Main function.
 */
async function main() {
  const args = process.argv.slice(2);

  let outputPath = path.join(__dirname, '..', 'models', 'graph-layout-selector', 'training_data.jsonl');
  let sampleCount = 20000;
  let seed = 42;

  // Parse arguments
  for (let i = 0; i < args.length; i++) {
    switch (args[i]) {
      case '--output':
      case '-o':
        outputPath = args[++i];
        break;
      case '--samples':
      case '-n':
        sampleCount = parseInt(args[++i], 10);
        break;
      case '--seed':
      case '-s':
        seed = parseInt(args[++i], 10);
        break;
      case '--help':
      case '-h':
        console.log(`
Graph Layout Training Data Generator

Usage:
  npx tsx scripts/generate-graph-layout-training-data.ts [options]

Options:
  --output, -o <path>   Output file path
  --samples, -n <n>     Number of samples (default: 20000)
  --seed, -s <n>        Random seed (default: 42)
  --help, -h            Show this help
`);
        process.exit(0);
    }
  }

  // Ensure output directory exists
  const outputDir = path.dirname(outputPath);
  if (!fs.existsSync(outputDir)) {
    fs.mkdirSync(outputDir, { recursive: true });
  }

  console.log('Graph Layout Training Data Generator');
  console.log('====================================');
  console.log(`Output: ${outputPath}`);
  console.log(`Samples: ${sampleCount}`);
  console.log(`Seed: ${seed}`);
  console.log();

  const rng = new SeededRandom(seed);
  const output = fs.createWriteStream(outputPath);

  let generated = 0;
  const layoutCounts: Record<string, number> = { dagre: 0, tree: 0, radial: 0, force: 0 };

  const startTime = Date.now();

  for (let i = 0; i < sampleCount; i++) {
    const sample = generateSample(rng);

    if (!sample) continue;

    // Write JSONL record
    output.write(JSON.stringify(sample) + '\n');
    generated++;
    layoutCounts[sample.layout]++;

    // Progress report
    if (generated % 5000 === 0) {
      const elapsed = (Date.now() - startTime) / 1000;
      const rate = generated / elapsed;
      console.log(`Generated ${generated}/${sampleCount} samples (${rate.toFixed(1)}/sec)`);
    }
  }

  output.end();

  const totalTime = (Date.now() - startTime) / 1000;

  console.log();
  console.log('Generation complete!');
  console.log(`  Total samples: ${generated}`);
  console.log(`  Time: ${totalTime.toFixed(2)}s`);
  console.log();
  console.log('Layout distribution:');
  for (const [layout, count] of Object.entries(layoutCounts)) {
    console.log(`  ${layout}: ${count} (${(100 * count / generated).toFixed(1)}%)`);
  }
  console.log();
  console.log(`Output written to: ${outputPath}`);
}

main().catch(console.error);
