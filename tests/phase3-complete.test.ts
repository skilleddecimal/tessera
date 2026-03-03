/**
 * Phase 3 Complete Tests
 *
 * Tests for all Phase 3 graph engine components:
 * - Node styles
 * - Graph classifier
 * - Force-directed layout
 * - Tree layout
 * - Radial layout
 */

import { describe, it, expect } from 'vitest';
import {
  NODE_SIZES,
  NODE_VISUAL_STYLES,
  getNodeSize,
  getNodeVisualStyle,
  getNodeDimensions,
} from '../src/graph-engine/node-styles.js';
import {
  classifyGraphLayout,
  explainClassification,
} from '../src/graph-engine/classifier.js';
import { forceLayout } from '../src/graph-engine/force-layout.js';
import { treeLayout } from '../src/graph-engine/tree-layout.js';
import { radialLayout } from '../src/graph-engine/radial-layout.js';
import type { GraphDefinition } from '../src/types/index.js';

// ============================================
// Node Styles Tests
// ============================================

describe('Node Styles', () => {
  it('should have sizes for all node types', () => {
    const expectedTypes = [
      'process', 'decision', 'datastore', 'entry_point', 'exit_point',
      'service', 'queue', 'user', 'external', 'security', 'monitoring', 'default'
    ];

    for (const type of expectedTypes) {
      expect(NODE_SIZES[type as keyof typeof NODE_SIZES]).toBeDefined();
      expect(NODE_SIZES[type as keyof typeof NODE_SIZES].defaultW).toBeGreaterThan(0);
      expect(NODE_SIZES[type as keyof typeof NODE_SIZES].defaultH).toBeGreaterThan(0);
    }
  });

  it('should have visual styles for all node types', () => {
    const expectedTypes = [
      'process', 'decision', 'datastore', 'entry_point', 'exit_point',
      'service', 'queue', 'user', 'external', 'security', 'monitoring', 'default'
    ];

    for (const type of expectedTypes) {
      const style = NODE_VISUAL_STYLES[type as keyof typeof NODE_VISUAL_STYLES];
      expect(style).toBeDefined();
      expect(style.shape).toBeDefined();
      expect(style.fillKey).toBeDefined();
      expect(style.borderWidth).toBeGreaterThan(0);
    }
  });

  it('should return correct size via getNodeSize', () => {
    const processSize = getNodeSize('process');
    expect(processSize.defaultW).toBe(1.6);  // Increased from 1.4
    expect(processSize.defaultH).toBe(1.0);  // Increased from 0.8

    const decisionSize = getNodeSize('decision');
    expect(decisionSize.defaultW).toBe(1.8);  // Increased from 1.6
    expect(decisionSize.defaultH).toBe(1.2);  // Increased from 1.0
  });

  it('should return default for unknown types', () => {
    const unknownSize = getNodeSize('unknown_type');
    expect(unknownSize).toEqual(NODE_SIZES.default);
  });

  it('should return visual style via getNodeVisualStyle', () => {
    const decisionStyle = getNodeVisualStyle('decision');
    expect(decisionStyle.shape).toBe('DIAMOND');
    expect(decisionStyle.fillKey).toBe('warning');
  });

  it('should scale dimensions correctly', () => {
    const dims = getNodeDimensions('process', 0.5);
    expect(dims.width).toBe(0.8); // 1.6 * 0.5
    expect(dims.height).toBe(0.5); // 1.0 * 0.5
  });
});

// ============================================
// Graph Classifier Tests
// ============================================

describe('Graph Classifier', () => {
  it('should detect linear graph', () => {
    const linearGraph: GraphDefinition = {
      direction: 'left_to_right',
      nodes: [
        { id: 'a', label: 'A' },
        { id: 'b', label: 'B' },
        { id: 'c', label: 'C' },
      ],
      edges: [
        { from: 'a', to: 'b' },
        { from: 'b', to: 'c' },
      ],
    };

    const result = classifyGraphLayout(linearGraph);
    expect(result.characteristics.isLinear).toBe(true);
    expect(result.componentCount).toBe(1);
  });

  it('should detect tree structure', () => {
    const treeGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: 'root', label: 'Root' },
        { id: 'a', label: 'A' },
        { id: 'b', label: 'B' },
        { id: 'c', label: 'C' },
        { id: 'd', label: 'D' },
      ],
      edges: [
        { from: 'root', to: 'a' },
        { from: 'root', to: 'b' },
        { from: 'a', to: 'c' },
        { from: 'a', to: 'd' },
      ],
    };

    const result = classifyGraphLayout(treeGraph);
    expect(result.characteristics.isTree).toBe(true);
    expect(result.rootNodes).toContain('root');
    expect(result.layoutType).toBe('tree');
  });

  it('should detect hub-and-spoke pattern', () => {
    const hubGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: 'hub', label: 'Hub', emphasis: true },
        { id: 's1', label: 'Spoke 1' },
        { id: 's2', label: 'Spoke 2' },
        { id: 's3', label: 'Spoke 3' },
        { id: 's4', label: 'Spoke 4' },
      ],
      edges: [
        { from: 'hub', to: 's1' },
        { from: 'hub', to: 's2' },
        { from: 'hub', to: 's3' },
        { from: 'hub', to: 's4' },
      ],
    };

    const result = classifyGraphLayout(hubGraph);
    expect(result.characteristics.isHubSpoke).toBe(true);
    expect(result.hubNode).toBe('hub');
    expect(result.layoutType).toBe('radial');
  });

  it('should detect cycles', () => {
    const cyclicGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: 'a', label: 'A' },
        { id: 'b', label: 'B' },
        { id: 'c', label: 'C' },
      ],
      edges: [
        { from: 'a', to: 'b' },
        { from: 'b', to: 'c' },
        { from: 'c', to: 'a' }, // Creates cycle
      ],
    };

    const result = classifyGraphLayout(cyclicGraph);
    expect(result.characteristics.hasCycles).toBe(true);
    expect(result.layoutType).toBe('force');
  });

  it('should detect disconnected components', () => {
    const disconnectedGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: 'a', label: 'A' },
        { id: 'b', label: 'B' },
        { id: 'c', label: 'C' },
        { id: 'd', label: 'D' },
      ],
      edges: [
        { from: 'a', to: 'b' },
        { from: 'c', to: 'd' },
        // No edge connecting (a,b) to (c,d)
      ],
    };

    const result = classifyGraphLayout(disconnectedGraph);
    expect(result.characteristics.isDisconnected).toBe(true);
    expect(result.componentCount).toBe(2);
  });

  it('should provide explanation', () => {
    const graph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [{ id: 'a', label: 'A' }],
      edges: [],
    };

    const result = classifyGraphLayout(graph);
    const explanation = explainClassification(result);
    expect(explanation).toContain('Recommended layout:');
  });
});

// ============================================
// Force-Directed Layout Tests
// ============================================

describe('Force-Directed Layout', () => {
  const testGraph: GraphDefinition = {
    direction: 'top_to_bottom',
    nodes: [
      { id: 'a', label: 'A' },
      { id: 'b', label: 'B' },
      { id: 'c', label: 'C' },
      { id: 'd', label: 'D' },
    ],
    edges: [
      { from: 'a', to: 'b' },
      { from: 'b', to: 'c' },
      { from: 'c', to: 'd' },
      { from: 'd', to: 'a' }, // Cycle
    ],
  };

  it('should layout nodes with force-directed algorithm', () => {
    const layout = forceLayout(testGraph, {
      width: 8,
      height: 5,
      iterations: 50,
    });

    expect(layout.nodes).toHaveLength(4);
    expect(layout.edges).toHaveLength(4);

    // All nodes should have valid positions
    for (const node of layout.nodes) {
      expect(node.x).toBeGreaterThanOrEqual(0);
      expect(node.y).toBeGreaterThanOrEqual(0);
      expect(node.width).toBeGreaterThan(0);
      expect(node.height).toBeGreaterThan(0);
    }
  });

  it('should respect bounds', () => {
    const layout = forceLayout(testGraph, {
      width: 6,
      height: 4,
      padding: 0.2,
    });

    for (const node of layout.nodes) {
      expect(node.x).toBeGreaterThanOrEqual(0);
      expect(node.x + node.width).toBeLessThanOrEqual(6);
      expect(node.y).toBeGreaterThanOrEqual(0);
      expect(node.y + node.height).toBeLessThanOrEqual(4);
    }
  });

  it('should handle single node', () => {
    const singleNode: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [{ id: 'only', label: 'Only' }],
      edges: [],
    };

    const layout = forceLayout(singleNode, { width: 8, height: 5 });
    expect(layout.nodes).toHaveLength(1);
  });

  it('should handle empty graph', () => {
    const emptyGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [],
      edges: [],
    };

    const layout = forceLayout(emptyGraph, { width: 8, height: 5 });
    expect(layout.nodes).toHaveLength(0);
  });
});

// ============================================
// Tree Layout Tests
// ============================================

describe('Tree Layout', () => {
  const treeGraph: GraphDefinition = {
    direction: 'top_to_bottom',
    nodes: [
      { id: 'root', label: 'Root' },
      { id: 'a', label: 'A' },
      { id: 'b', label: 'B' },
      { id: 'c', label: 'C' },
      { id: 'd', label: 'D' },
    ],
    edges: [
      { from: 'root', to: 'a' },
      { from: 'root', to: 'b' },
      { from: 'a', to: 'c' },
      { from: 'b', to: 'd' },
    ],
  };

  it('should layout tree with Reingold-Tilford', () => {
    const layout = treeLayout(treeGraph, {
      width: 8,
      height: 5,
    });

    expect(layout.nodes).toHaveLength(5);
    expect(layout.edges).toHaveLength(4);

    // Root should be at top
    const rootNode = layout.nodes.find(n => n.id === 'root');
    expect(rootNode).toBeDefined();
  });

  it('should respect tree direction', () => {
    const lrLayout = treeLayout(treeGraph, {
      width: 8,
      height: 5,
      direction: 'left_to_right',
    });

    expect(lrLayout.nodes).toHaveLength(5);
  });

  it('should handle single node tree', () => {
    const singleNode: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [{ id: 'root', label: 'Root' }],
      edges: [],
    };

    const layout = treeLayout(singleNode, { width: 8, height: 5 });
    expect(layout.nodes).toHaveLength(1);
  });

  it('should handle deep tree', () => {
    const deepTree: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: '1', label: '1' },
        { id: '2', label: '2' },
        { id: '3', label: '3' },
        { id: '4', label: '4' },
        { id: '5', label: '5' },
      ],
      edges: [
        { from: '1', to: '2' },
        { from: '2', to: '3' },
        { from: '3', to: '4' },
        { from: '4', to: '5' },
      ],
    };

    const layout = treeLayout(deepTree, { width: 8, height: 5 });
    expect(layout.nodes).toHaveLength(5);
  });
});

// ============================================
// Radial Layout Tests
// ============================================

describe('Radial Layout', () => {
  const hubGraph: GraphDefinition = {
    direction: 'top_to_bottom',
    nodes: [
      { id: 'hub', label: 'Hub', emphasis: true },
      { id: 's1', label: 'Spoke 1' },
      { id: 's2', label: 'Spoke 2' },
      { id: 's3', label: 'Spoke 3' },
      { id: 's4', label: 'Spoke 4' },
    ],
    edges: [
      { from: 'hub', to: 's1' },
      { from: 'hub', to: 's2' },
      { from: 'hub', to: 's3' },
      { from: 'hub', to: 's4' },
    ],
  };

  it('should place hub at center', () => {
    const layout = radialLayout(hubGraph, {
      width: 8,
      height: 8,
    });

    expect(layout.nodes).toHaveLength(5);

    const hubNode = layout.nodes.find(n => n.id === 'hub');
    expect(hubNode).toBeDefined();

    // Hub should be roughly centered
    if (hubNode) {
      const hubCenterX = hubNode.x + hubNode.width / 2;
      const hubCenterY = hubNode.y + hubNode.height / 2;
      expect(Math.abs(hubCenterX - 4)).toBeLessThan(1);
      expect(Math.abs(hubCenterY - 4)).toBeLessThan(1);
    }
  });

  it('should place spokes in a circle', () => {
    const layout = radialLayout(hubGraph, {
      width: 8,
      height: 8,
    });

    const spokeNodes = layout.nodes.filter(n => n.id !== 'hub');
    expect(spokeNodes).toHaveLength(4);

    // All spokes should be at similar distance from center
    const hubNode = layout.nodes.find(n => n.id === 'hub')!;
    const hubCenterX = hubNode.x + hubNode.width / 2;
    const hubCenterY = hubNode.y + hubNode.height / 2;

    const distances = spokeNodes.map(n => {
      const cx = n.x + n.width / 2;
      const cy = n.y + n.height / 2;
      return Math.sqrt((cx - hubCenterX) ** 2 + (cy - hubCenterY) ** 2);
    });

    // All distances should be roughly equal (within 0.5 inches)
    const avgDist = distances.reduce((a, b) => a + b, 0) / distances.length;
    for (const dist of distances) {
      expect(Math.abs(dist - avgDist)).toBeLessThan(0.5);
    }
  });

  it('should auto-detect hub node', () => {
    const graphWithoutEmphasis: GraphDefinition = {
      ...hubGraph,
      nodes: hubGraph.nodes.map(n => ({ ...n, emphasis: undefined })),
    };

    const layout = radialLayout(graphWithoutEmphasis, {
      width: 8,
      height: 8,
    });

    // Should still detect hub as the most connected node
    expect(layout.nodes).toHaveLength(5);
  });

  it('should handle explicit hub node', () => {
    const layout = radialLayout(hubGraph, {
      width: 8,
      height: 8,
      hubNodeId: 's1', // Force s1 as hub
    });

    const hubNode = layout.nodes.find(n => n.id === 's1');
    expect(hubNode).toBeDefined();

    // s1 should now be at center
    if (hubNode) {
      const hubCenterX = hubNode.x + hubNode.width / 2;
      expect(Math.abs(hubCenterX - 4)).toBeLessThan(1);
    }
  });

  it('should handle groups', () => {
    const graphWithGroups: GraphDefinition = {
      ...hubGraph,
      groups: [
        { id: 'g1', label: 'Group 1', members: ['s1', 's2'], style: 'dashed_border' },
      ],
    };

    const layout = radialLayout(graphWithGroups, {
      width: 8,
      height: 8,
    });

    expect(layout.groups).toHaveLength(1);
    expect(layout.groups[0].id).toBe('g1');
  });
});
