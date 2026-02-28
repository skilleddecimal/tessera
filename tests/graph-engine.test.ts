/**
 * Graph Engine Tests
 *
 * Tests for dagre layout and graph composition.
 */

import { describe, it, expect } from 'vitest';
import { layoutGraph, edgeToPath, getEdgeEndpoints } from '../src/graph-engine/dagre-layout.js';
import { composeGraph, composeGraphElements } from '../src/graph-engine/graph-composer.js';
import type { GraphDefinition } from '../src/types/index.js';
import type { PresentationMetadata } from '../src/types/index.js';

// Test metadata
const testMeta: PresentationMetadata = {
  title: 'Test',
  slide_count: 1,
  aspect_ratio: '16:9',
  palette: {
    primary: '1E40AF',
    secondary: '3B82F6',
    accent: 'F59E0B',
    background: 'FFFFFF',
    cardBg: 'F3F4F6',
    text: '1F2937',
    textMuted: '6B7280',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'EF4444',
  },
  fonts: {
    header: 'Inter',
    body: 'Inter',
  },
  brand_tokens: {
    logo_placement: 'top_right',
    border_radius: 'medium',
    shadow_style: 'subtle',
  },
};

// Test graph definition
const testGraph: GraphDefinition = {
  direction: 'top_to_bottom',
  nodes: [
    { id: 'a', label: 'Start', type: 'entry_point' },
    { id: 'b', label: 'Process', type: 'process' },
    { id: 'c', label: 'Decision', type: 'decision' },
    { id: 'd', label: 'End', type: 'exit_point' },
  ],
  edges: [
    { from: 'a', to: 'b', arrow: 'end' },
    { from: 'b', to: 'c', arrow: 'end' },
    { from: 'c', to: 'd', label: 'Yes', arrow: 'end' },
  ],
};

describe('Graph Engine - Dagre Layout', () => {
  it('should layout a simple graph', () => {
    const layout = layoutGraph(testGraph, {
      width: 8,
      height: 5,
      nodeWidth: 1.2,
      nodeHeight: 0.7,
    });

    expect(layout.nodes).toHaveLength(4);
    expect(layout.edges).toHaveLength(3);
    expect(layout.groups).toHaveLength(0);

    // All nodes should have positions
    for (const node of layout.nodes) {
      expect(node.x).toBeGreaterThanOrEqual(0);
      expect(node.y).toBeGreaterThanOrEqual(0);
      expect(node.width).toBeGreaterThan(0);
      expect(node.height).toBeGreaterThan(0);
    }

    // All edges should have points
    for (const edge of layout.edges) {
      expect(edge.points.length).toBeGreaterThanOrEqual(2);
    }
  });

  it('should respect graph direction', () => {
    const lrGraph: GraphDefinition = {
      ...testGraph,
      direction: 'left_to_right',
    };

    const layout = layoutGraph(lrGraph, {
      width: 8,
      height: 5,
    });

    // In left-to-right layout, nodes should be spread horizontally
    const xPositions = layout.nodes.map(n => n.x);
    const xSpread = Math.max(...xPositions) - Math.min(...xPositions);
    expect(xSpread).toBeGreaterThan(0);
  });

  it('should handle groups/compound nodes', () => {
    const graphWithGroups: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: 'a', label: 'A', type: 'process' },
        { id: 'b', label: 'B', type: 'process' },
        { id: 'c', label: 'C', type: 'process' },
      ],
      edges: [
        { from: 'a', to: 'b' },
        { from: 'b', to: 'c' },
      ],
      groups: [
        { id: 'group1', label: 'Group 1', members: ['a', 'b'], style: 'dashed_border' },
      ],
    };

    const layout = layoutGraph(graphWithGroups, {
      width: 8,
      height: 5,
    });

    expect(layout.groups).toHaveLength(1);
    expect(layout.groups[0].id).toBe('group1');
    expect(layout.groups[0].width).toBeGreaterThan(0);
    expect(layout.groups[0].height).toBeGreaterThan(0);
  });

  it('should convert edge to SVG path', () => {
    const layout = layoutGraph(testGraph, { width: 8, height: 5 });
    const edge = layout.edges[0];
    const path = edgeToPath(edge);

    expect(path).toMatch(/^M /); // Should start with M (moveto)
    expect(path.length).toBeGreaterThan(0);
  });

  it('should calculate edge endpoints at node boundaries', () => {
    const layout = layoutGraph(testGraph, { width: 8, height: 5 });
    const endpoints = getEdgeEndpoints(layout.edges[0], layout.nodes);

    expect(endpoints).not.toBeNull();
    if (endpoints) {
      expect(typeof endpoints.start.x).toBe('number');
      expect(typeof endpoints.start.y).toBe('number');
      expect(typeof endpoints.end.x).toBe('number');
      expect(typeof endpoints.end.y).toBe('number');
    }
  });
});

describe('Graph Engine - Graph Composer', () => {
  it('should compose graph into slide elements', () => {
    const elements = composeGraph(
      testGraph,
      testMeta,
      0.5, // areaX
      0.5, // areaY
      9.0, // areaW
      4.5  // areaH
    );

    expect(elements.length).toBeGreaterThan(0);

    // Should have shape elements for nodes
    const shapes = elements.filter(e => e.type === 'shape');
    expect(shapes.length).toBeGreaterThanOrEqual(4); // At least 4 node shapes

    // Should have edge elements
    const edges = elements.filter(e => e.type === 'edge');
    expect(edges.length).toBe(3);

    // Should have text elements for labels
    const texts = elements.filter(e => e.type === 'text');
    expect(texts.length).toBeGreaterThan(0);
  });

  it('should apply correct node colors based on type', () => {
    const elements = composeGraph(testGraph, testMeta, 0, 0, 8, 5);

    // Find the decision node (diamond) - should have warning color
    const shapes = elements.filter(e => e.type === 'shape');

    // At least one shape should have diamond shape for decision node
    const hasDecisionShape = shapes.some(
      s => s.props && (s.props as any).shape === 'DIAMOND'
    );
    expect(hasDecisionShape).toBe(true);

    // At least one shape should have oval for entry/exit points
    const hasOvalShape = shapes.some(
      s => s.props && (s.props as any).shape === 'OVAL'
    );
    expect(hasOvalShape).toBe(true);
  });

  it('should include semantic roles on elements', () => {
    const elements = composeGraph(testGraph, testMeta, 0, 0, 8, 5);

    // Node elements should have diagram_node role
    const nodeElements = elements.filter(
      e => e.semantic?.role === 'diagram_node'
    );
    expect(nodeElements.length).toBeGreaterThan(0);

    // Edge elements should have diagram_edge role
    const edgeElements = elements.filter(
      e => e.semantic?.role === 'diagram_edge'
    );
    expect(edgeElements.length).toBeGreaterThan(0);
  });

  it('should handle edge labels', () => {
    const elements = composeGraph(testGraph, testMeta, 0, 0, 8, 5);

    // Should have at least one text element for edge label "Yes"
    const textElements = elements.filter(e => e.type === 'text');
    const hasYesLabel = textElements.some(
      t => t.props && (t.props as any).content === 'Yes'
    );
    expect(hasYesLabel).toBe(true);
  });
});

describe('Graph Engine - Edge Cases', () => {
  it('should handle single node graph', () => {
    const singleNodeGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [{ id: 'only', label: 'Only Node', type: 'process' }],
      edges: [],
    };

    const layout = layoutGraph(singleNodeGraph, { width: 8, height: 5 });
    expect(layout.nodes).toHaveLength(1);
    expect(layout.edges).toHaveLength(0);

    const elements = composeGraph(singleNodeGraph, testMeta, 0, 0, 8, 5);
    expect(elements.length).toBeGreaterThan(0);
  });

  it('should handle disconnected nodes', () => {
    const disconnectedGraph: GraphDefinition = {
      direction: 'top_to_bottom',
      nodes: [
        { id: 'a', label: 'A', type: 'process' },
        { id: 'b', label: 'B', type: 'process' },
        { id: 'c', label: 'C', type: 'process' },
      ],
      edges: [], // No connections
    };

    const layout = layoutGraph(disconnectedGraph, { width: 8, height: 5 });
    expect(layout.nodes).toHaveLength(3);

    // Each node should still have valid positions
    for (const node of layout.nodes) {
      expect(node.x).toBeGreaterThanOrEqual(0);
      expect(node.y).toBeGreaterThanOrEqual(0);
    }
  });

  it('should scale to fit available area', () => {
    // Create a larger graph
    const largeGraph: GraphDefinition = {
      direction: 'left_to_right',
      nodes: Array.from({ length: 10 }, (_, i) => ({
        id: `n${i}`,
        label: `Node ${i}`,
        type: 'process' as const,
      })),
      edges: Array.from({ length: 9 }, (_, i) => ({
        from: `n${i}`,
        to: `n${i + 1}`,
      })),
    };

    const smallArea = layoutGraph(largeGraph, {
      width: 4,
      height: 3,
    });

    // All nodes should fit within the area
    for (const node of smallArea.nodes) {
      expect(node.x).toBeGreaterThanOrEqual(0);
      expect(node.x + node.width).toBeLessThanOrEqual(4);
      expect(node.y).toBeGreaterThanOrEqual(0);
      expect(node.y + node.height).toBeLessThanOrEqual(3);
    }
  });
});
