#!/usr/bin/env npx tsx
/**
 * Quality Scorer Training Data Generator
 *
 * Generates training data for the layout quality scoring model.
 * Quality metrics include:
 * - Node overlap ratio
 * - Edge crossing count
 * - Whitespace utilization
 * - Aspect ratio fitness
 * - Node distribution balance
 * - Edge length variance
 *
 * Usage:
 *   npx tsx scripts/generate-quality-training-data.ts [options]
 *
 * Options:
 *   --output <path>   Output file path (default: models/quality-scorer/training_data.jsonl)
 *   --samples <n>     Number of samples to generate (default: 10000)
 *   --seed <n>        Random seed (default: 42)
 */

import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// Import types and layout functions
import type { GraphDefinition, GraphNode, GraphEdge } from '../src/types/index.js';
import { forceLayout } from '../src/graph-engine/force-layout.js';
import { treeLayout } from '../src/graph-engine/tree-layout.js';
import { radialLayout } from '../src/graph-engine/radial-layout.js';
import { layoutGraph } from '../src/graph-engine/dagre-layout.js';
import type { GraphLayout, PositionedNode, PositionedEdge } from '../src/graph-engine/dagre-layout.js';

/**
 * Quality metrics for a layout.
 */
interface QualityMetrics {
  // Node-related metrics
  nodeOverlapRatio: number;      // 0 = no overlap, 1 = complete overlap
  nodeClusteringScore: number;   // 0 = evenly spread, 1 = all clustered
  nodeDistributionBalance: number; // How balanced nodes are across quadrants

  // Edge-related metrics
  edgeCrossingRatio: number;     // Ratio of crossings to max possible
  edgeLengthVariance: number;    // Normalized variance of edge lengths
  edgeBendCount: number;         // Average bends per edge

  // Space utilization
  whitespaceRatio: number;       // Ratio of empty to used space
  aspectRatioFitness: number;    // How well content fits the canvas
  boundingBoxEfficiency: number; // Content area / canvas area

  // Overall computed quality score (0-1, higher is better)
  qualityScore: number;
}

/**
 * Training sample for quality scorer.
 */
interface QualitySample {
  /** Layout type used */
  layoutType: 'dagre' | 'tree' | 'radial' | 'force';
  /** Graph properties */
  graphFeatures: {
    nodeCount: number;
    edgeCount: number;
    density: number;
    hasCycles: boolean;
  };
  /** Layout parameters */
  layoutParams: {
    width: number;
    height: number;
    nodeSpacing?: number;
  };
  /** Quality feature vector */
  features: number[];
  /** Quality score label (0-1) */
  qualityScore: number;
}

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
 * Check if two rectangles overlap.
 */
function rectsOverlap(
  r1: { x: number; y: number; width: number; height: number },
  r2: { x: number; y: number; width: number; height: number }
): boolean {
  return !(
    r1.x + r1.width < r2.x ||
    r2.x + r2.width < r1.x ||
    r1.y + r1.height < r2.y ||
    r2.y + r2.height < r1.y
  );
}

/**
 * Calculate overlap area between two rectangles.
 */
function overlapArea(
  r1: { x: number; y: number; width: number; height: number },
  r2: { x: number; y: number; width: number; height: number }
): number {
  const xOverlap = Math.max(0, Math.min(r1.x + r1.width, r2.x + r2.width) - Math.max(r1.x, r2.x));
  const yOverlap = Math.max(0, Math.min(r1.y + r1.height, r2.y + r2.height) - Math.max(r1.y, r2.y));
  return xOverlap * yOverlap;
}

/**
 * Check if two line segments intersect.
 */
function segmentsIntersect(
  p1: { x: number; y: number },
  p2: { x: number; y: number },
  p3: { x: number; y: number },
  p4: { x: number; y: number }
): boolean {
  const ccw = (A: { x: number; y: number }, B: { x: number; y: number }, C: { x: number; y: number }) => {
    return (C.y - A.y) * (B.x - A.x) > (B.y - A.y) * (C.x - A.x);
  };

  return ccw(p1, p3, p4) !== ccw(p2, p3, p4) && ccw(p1, p2, p3) !== ccw(p1, p2, p4);
}

/**
 * Calculate quality metrics for a layout.
 */
function calculateQualityMetrics(
  layout: GraphLayout,
  canvasWidth: number,
  canvasHeight: number
): QualityMetrics {
  const nodes = layout.nodes;
  const edges = layout.edges;

  // 1. Node overlap ratio
  let totalOverlapArea = 0;
  let totalNodeArea = 0;

  for (let i = 0; i < nodes.length; i++) {
    totalNodeArea += nodes[i].width * nodes[i].height;
    for (let j = i + 1; j < nodes.length; j++) {
      totalOverlapArea += overlapArea(nodes[i], nodes[j]);
    }
  }

  const nodeOverlapRatio = totalNodeArea > 0 ? totalOverlapArea / totalNodeArea : 0;

  // 2. Node clustering score (variance of distances from centroid)
  let centroidX = 0;
  let centroidY = 0;
  for (const node of nodes) {
    centroidX += node.x + node.width / 2;
    centroidY += node.y + node.height / 2;
  }
  if (nodes.length > 0) {
    centroidX /= nodes.length;
    centroidY /= nodes.length;
  }

  let distanceVariance = 0;
  for (const node of nodes) {
    const dx = (node.x + node.width / 2) - centroidX;
    const dy = (node.y + node.height / 2) - centroidY;
    distanceVariance += dx * dx + dy * dy;
  }
  const maxDistance = Math.sqrt(canvasWidth * canvasWidth + canvasHeight * canvasHeight);
  const nodeClusteringScore = nodes.length > 0
    ? Math.sqrt(distanceVariance / nodes.length) / maxDistance
    : 0;

  // 3. Node distribution balance (across quadrants)
  const quadrants = [0, 0, 0, 0];
  for (const node of nodes) {
    const cx = node.x + node.width / 2;
    const cy = node.y + node.height / 2;
    const qx = cx < canvasWidth / 2 ? 0 : 1;
    const qy = cy < canvasHeight / 2 ? 0 : 1;
    quadrants[qy * 2 + qx]++;
  }
  const idealPerQuadrant = nodes.length / 4;
  let balanceError = 0;
  for (const count of quadrants) {
    balanceError += Math.abs(count - idealPerQuadrant);
  }
  const nodeDistributionBalance = nodes.length > 0
    ? 1 - balanceError / (nodes.length * 2)
    : 1;

  // 4. Edge crossing ratio
  let crossingCount = 0;
  const edgeSegments: Array<{
    p1: { x: number; y: number };
    p2: { x: number; y: number };
    edgeIdx: number;
  }> = [];

  for (let i = 0; i < edges.length; i++) {
    const edge = edges[i];
    for (let j = 0; j < edge.points.length - 1; j++) {
      edgeSegments.push({
        p1: edge.points[j],
        p2: edge.points[j + 1],
        edgeIdx: i,
      });
    }
  }

  for (let i = 0; i < edgeSegments.length; i++) {
    for (let j = i + 1; j < edgeSegments.length; j++) {
      if (edgeSegments[i].edgeIdx === edgeSegments[j].edgeIdx) continue;
      if (segmentsIntersect(
        edgeSegments[i].p1, edgeSegments[i].p2,
        edgeSegments[j].p1, edgeSegments[j].p2
      )) {
        crossingCount++;
      }
    }
  }

  const maxCrossings = edges.length > 1 ? (edges.length * (edges.length - 1)) / 2 : 1;
  const edgeCrossingRatio = crossingCount / maxCrossings;

  // 5. Edge length variance
  const edgeLengths: number[] = [];
  for (const edge of edges) {
    let length = 0;
    for (let i = 0; i < edge.points.length - 1; i++) {
      const dx = edge.points[i + 1].x - edge.points[i].x;
      const dy = edge.points[i + 1].y - edge.points[i].y;
      length += Math.sqrt(dx * dx + dy * dy);
    }
    edgeLengths.push(length);
  }

  let edgeLengthVariance = 0;
  if (edgeLengths.length > 0) {
    const avgLength = edgeLengths.reduce((a, b) => a + b, 0) / edgeLengths.length;
    for (const length of edgeLengths) {
      edgeLengthVariance += (length - avgLength) * (length - avgLength);
    }
    edgeLengthVariance = Math.sqrt(edgeLengthVariance / edgeLengths.length);
    edgeLengthVariance /= maxDistance; // Normalize
  }

  // 6. Edge bend count (average number of points - 2 per edge)
  let totalBends = 0;
  for (const edge of edges) {
    totalBends += Math.max(0, edge.points.length - 2);
  }
  const edgeBendCount = edges.length > 0 ? totalBends / edges.length : 0;

  // 7. Whitespace ratio
  const canvasArea = canvasWidth * canvasHeight;
  const usedArea = totalNodeArea;
  const whitespaceRatio = canvasArea > 0 ? 1 - usedArea / canvasArea : 1;

  // 8. Aspect ratio fitness
  const contentWidth = layout.width || canvasWidth;
  const contentHeight = layout.height || canvasHeight;
  const contentAspect = contentWidth / (contentHeight || 1);
  const canvasAspect = canvasWidth / canvasHeight;
  const aspectRatioFitness = 1 - Math.abs(contentAspect - canvasAspect) / Math.max(contentAspect, canvasAspect);

  // 9. Bounding box efficiency
  const boundingBoxEfficiency = (contentWidth * contentHeight) / canvasArea;

  // Calculate overall quality score
  // Weight different factors based on importance
  const weights = {
    overlap: 0.25,        // Very important: no overlaps
    crossing: 0.20,       // Important: minimal edge crossings
    distribution: 0.15,   // Moderate: balanced node distribution
    whitespace: 0.15,     // Moderate: good use of space
    aspectFit: 0.10,      // Less important: aspect ratio fit
    lengthVar: 0.10,      // Less important: consistent edge lengths
    bends: 0.05,          // Minor: fewer bends is better
  };

  const qualityScore = Math.max(0, Math.min(1,
    (1 - nodeOverlapRatio) * weights.overlap +
    (1 - edgeCrossingRatio) * weights.crossing +
    nodeDistributionBalance * weights.distribution +
    (1 - Math.abs(whitespaceRatio - 0.5) * 2) * weights.whitespace + // Ideal: 50% whitespace
    aspectRatioFitness * weights.aspectFit +
    (1 - edgeLengthVariance) * weights.lengthVar +
    (1 - Math.min(edgeBendCount / 3, 1)) * weights.bends
  ));

  return {
    nodeOverlapRatio,
    nodeClusteringScore,
    nodeDistributionBalance,
    edgeCrossingRatio,
    edgeLengthVariance,
    edgeBendCount,
    whitespaceRatio,
    aspectRatioFitness,
    boundingBoxEfficiency,
    qualityScore,
  };
}

/**
 * Generate a random graph.
 */
function generateRandomGraph(
  rng: SeededRandom,
  nodeCount: number,
  edgeCount: number,
  allowCycles: boolean
): GraphDefinition {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  const nodeTypes = ['process', 'decision', 'datastore', 'service', 'default'];

  // Generate nodes
  for (let i = 0; i < nodeCount; i++) {
    nodes.push({
      id: `n${i}`,
      label: `Node ${i}`,
      type: rng.choice(nodeTypes),
    });
  }

  // Generate edges
  const possibleEdges: Array<{ from: string; to: string }> = [];
  for (let i = 0; i < nodeCount; i++) {
    for (let j = 0; j < nodeCount; j++) {
      if (i !== j) {
        if (allowCycles || i < j) {
          possibleEdges.push({ from: `n${i}`, to: `n${j}` });
        }
      }
    }
  }

  const shuffledEdges = rng.shuffle(possibleEdges);
  const actualEdgeCount = Math.min(edgeCount, shuffledEdges.length);

  for (let i = 0; i < actualEdgeCount; i++) {
    edges.push({
      from: shuffledEdges[i].from,
      to: shuffledEdges[i].to,
    });
  }

  return {
    direction: rng.choice(['top_to_bottom', 'left_to_right']),
    nodes,
    edges,
  };
}

/**
 * Convert quality metrics to feature array.
 */
function metricsToFeatures(metrics: QualityMetrics): number[] {
  return [
    metrics.nodeOverlapRatio,
    metrics.nodeClusteringScore,
    metrics.nodeDistributionBalance,
    metrics.edgeCrossingRatio,
    metrics.edgeLengthVariance,
    metrics.edgeBendCount,
    metrics.whitespaceRatio,
    metrics.aspectRatioFitness,
    metrics.boundingBoxEfficiency,
  ];
}

/**
 * Generate a single training sample.
 */
function generateSample(
  rng: SeededRandom,
  sampleId: number
): QualitySample | null {
  // Vary graph size
  const nodeCount = rng.nextInt(3, 20);
  const maxEdges = nodeCount * (nodeCount - 1);
  const density = rng.next() * 0.5 + 0.1; // 10-60% density
  const edgeCount = Math.min(Math.floor(maxEdges * density), nodeCount * 3);
  const hasCycles = rng.next() > 0.5;

  // Generate graph
  const graph = generateRandomGraph(rng, nodeCount, edgeCount, hasCycles);

  // Vary layout parameters
  const width = rng.nextInt(6, 12);
  const height = rng.nextInt(4, 8);

  // Choose layout type randomly
  const layoutTypes: Array<'dagre' | 'tree' | 'radial' | 'force'> = ['dagre', 'tree', 'radial', 'force'];
  const layoutType = rng.choice(layoutTypes);

  // Apply layout
  let layout: GraphLayout;
  try {
    switch (layoutType) {
      case 'dagre':
        layout = layoutGraph(graph, { width, height });
        break;
      case 'tree':
        layout = treeLayout(graph, { width, height });
        break;
      case 'radial':
        layout = radialLayout(graph, { width, height });
        break;
      case 'force':
        layout = forceLayout(graph, { width, height, iterations: 50 });
        break;
    }
  } catch (e) {
    // Skip failed layouts
    return null;
  }

  // Calculate quality metrics
  const metrics = calculateQualityMetrics(layout, width, height);

  return {
    layoutType,
    graphFeatures: {
      nodeCount,
      edgeCount,
      density,
      hasCycles,
    },
    layoutParams: {
      width,
      height,
    },
    features: metricsToFeatures(metrics),
    qualityScore: metrics.qualityScore,
  };
}

/**
 * Main function.
 */
async function main() {
  const args = process.argv.slice(2);

  let outputPath = path.join(__dirname, '..', 'models', 'quality-scorer', 'training_data.jsonl');
  let sampleCount = 10000;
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
Quality Scorer Training Data Generator

Usage:
  npx tsx scripts/generate-quality-training-data.ts [options]

Options:
  --output, -o <path>   Output file path
  --samples, -n <n>     Number of samples (default: 10000)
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

  console.log('Quality Scorer Training Data Generator');
  console.log('======================================');
  console.log(`Output: ${outputPath}`);
  console.log(`Samples: ${sampleCount}`);
  console.log(`Seed: ${seed}`);
  console.log();

  const rng = new SeededRandom(seed);
  const output = fs.createWriteStream(outputPath);

  let generated = 0;
  let skipped = 0;
  const layoutCounts: Record<string, number> = { dagre: 0, tree: 0, radial: 0, force: 0 };
  const qualityDistribution = { low: 0, medium: 0, high: 0 };

  const startTime = Date.now();

  for (let i = 0; i < sampleCount + skipped && generated < sampleCount; i++) {
    const sample = generateSample(rng, i);

    if (!sample) {
      skipped++;
      continue;
    }

    // Write JSONL record
    output.write(JSON.stringify(sample) + '\n');
    generated++;
    layoutCounts[sample.layoutType]++;

    // Track quality distribution
    if (sample.qualityScore < 0.4) {
      qualityDistribution.low++;
    } else if (sample.qualityScore < 0.7) {
      qualityDistribution.medium++;
    } else {
      qualityDistribution.high++;
    }

    // Progress report
    if (generated % 1000 === 0) {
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
  console.log(`  Skipped: ${skipped}`);
  console.log(`  Time: ${totalTime.toFixed(1)}s`);
  console.log();
  console.log('Layout distribution:');
  for (const [layout, count] of Object.entries(layoutCounts)) {
    console.log(`  ${layout}: ${count} (${(100 * count / generated).toFixed(1)}%)`);
  }
  console.log();
  console.log('Quality distribution:');
  console.log(`  Low (<0.4): ${qualityDistribution.low} (${(100 * qualityDistribution.low / generated).toFixed(1)}%)`);
  console.log(`  Medium (0.4-0.7): ${qualityDistribution.medium} (${(100 * qualityDistribution.medium / generated).toFixed(1)}%)`);
  console.log(`  High (>0.7): ${qualityDistribution.high} (${(100 * qualityDistribution.high / generated).toFixed(1)}%)`);
  console.log();
  console.log(`Output written to: ${outputPath}`);
}

main().catch(console.error);
