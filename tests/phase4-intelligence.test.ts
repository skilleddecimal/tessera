/**
 * Phase 4 Intelligence Tests
 *
 * Tests for ML-based layout selection and quality scoring.
 */

import { describe, it, expect } from 'vitest';
import {
  selectLayout,
  extractFeatures,
  getFeatureImportance,
} from '../src/graph-engine/layout-selector.js';
import type { GraphDefinition } from '../src/types/index.js';

describe('Layout Selector', () => {
  describe('extractFeatures', () => {
    it('should extract features from a simple graph', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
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

      const features = extractFeatures(graph);

      expect(features.node_count).toBe(3);
      expect(features.edge_count).toBe(2);
      expect(features.has_cycles).toBe(0);
      expect(features.is_linear).toBe(1);
      expect(features.component_count).toBe(1);
    });

    it('should detect cycles', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'a', label: 'A' },
          { id: 'b', label: 'B' },
          { id: 'c', label: 'C' },
        ],
        edges: [
          { from: 'a', to: 'b' },
          { from: 'b', to: 'c' },
          { from: 'c', to: 'a' }, // Cycle
        ],
      };

      const features = extractFeatures(graph);
      expect(features.has_cycles).toBe(1);
      expect(features.is_dag).toBe(0);
    });

    it('should detect tree structure', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'root', label: 'Root' },
          { id: 'a', label: 'A' },
          { id: 'b', label: 'B' },
          { id: 'c', label: 'C' },
        ],
        edges: [
          { from: 'root', to: 'a' },
          { from: 'root', to: 'b' },
          { from: 'a', to: 'c' },
        ],
      };

      const features = extractFeatures(graph);
      expect(features.is_tree).toBe(1);
      expect(features.tree_depth).toBe(2);
    });

    it('should detect hub-spoke pattern', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'hub', label: 'Hub' },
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

      const features = extractFeatures(graph);
      expect(features.has_hub_spoke_pattern).toBe(1);
    });

    it('should detect disconnected components', () => {
      const graph: GraphDefinition = {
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
        ],
      };

      const features = extractFeatures(graph);
      expect(features.component_count).toBe(2);
    });

    it('should encode direction correctly', () => {
      const graph: GraphDefinition = {
        direction: 'left_to_right',
        nodes: [{ id: 'a', label: 'A' }],
        edges: [],
      };

      const features = extractFeatures(graph);
      expect(features.direction_encoded).toBe(2);
    });
  });

  describe('selectLayout', () => {
    it('should recommend dagre for linear graphs', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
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

      const selection = selectLayout(graph);
      expect(selection.layout).toBe('dagre');
      expect(selection.confidence).toBeGreaterThan(0.5);
      expect(selection.usedModel).toBe(false); // Rule-based fallback
    });

    it('should recommend tree for tree structures', () => {
      const graph: GraphDefinition = {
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

      const selection = selectLayout(graph);
      expect(selection.layout).toBe('tree');
    });

    it('should recommend radial for hub-spoke patterns', () => {
      const graph: GraphDefinition = {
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

      const selection = selectLayout(graph);
      expect(selection.layout).toBe('radial');
    });

    it('should recommend force for cyclic graphs', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'a', label: 'A' },
          { id: 'b', label: 'B' },
          { id: 'c', label: 'C' },
        ],
        edges: [
          { from: 'a', to: 'b' },
          { from: 'b', to: 'c' },
          { from: 'c', to: 'a' },
        ],
      };

      const selection = selectLayout(graph);
      expect(selection.layout).toBe('force');
    });

    it('should include feature values in result', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'a', label: 'A' },
          { id: 'b', label: 'B' },
        ],
        edges: [{ from: 'a', to: 'b' }],
      };

      const selection = selectLayout(graph);
      expect(selection.features).toBeDefined();
      expect(selection.features.node_count).toBe(2);
      expect(selection.features.edge_count).toBe(1);
    });

    it('should include scores for all layout types', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [{ id: 'a', label: 'A' }],
        edges: [],
      };

      const selection = selectLayout(graph);
      expect(selection.scores).toBeDefined();
      expect(selection.scores.dagre).toBeDefined();
      expect(selection.scores.tree).toBeDefined();
      expect(selection.scores.radial).toBeDefined();
      expect(selection.scores.force).toBeDefined();
    });
  });

  describe('getFeatureImportance', () => {
    it('should return feature importance estimates', () => {
      const importance = getFeatureImportance();
      expect(importance).not.toBeNull();

      if (importance) {
        expect(importance.has_cycles).toBeDefined();
        expect(importance.is_tree).toBeDefined();
        expect(importance.has_hub_spoke_pattern).toBeDefined();

        // Sum should roughly equal 1
        const sum = Object.values(importance).reduce((a, b) => a + b, 0);
        expect(sum).toBeGreaterThan(0.9);
        expect(sum).toBeLessThan(1.1);
      }
    });
  });

  describe('edge cases', () => {
    it('should handle empty graph', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [],
        edges: [],
      };

      const features = extractFeatures(graph);
      expect(features.node_count).toBe(0);
      expect(features.edge_count).toBe(0);

      const selection = selectLayout(graph);
      expect(selection.layout).toBeDefined();
    });

    it('should handle single node', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [{ id: 'single', label: 'Single' }],
        edges: [],
      };

      const features = extractFeatures(graph);
      expect(features.node_count).toBe(1);
      expect(features.is_tree).toBe(1);
      expect(features.is_linear).toBe(1);
    });

    it('should handle nodes with emphasis', () => {
      const graph: GraphDefinition = {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'a', label: 'A', emphasis: true },
          { id: 'b', label: 'B' },
        ],
        edges: [{ from: 'a', to: 'b' }],
      };

      const features = extractFeatures(graph);
      expect(features.has_emphasis_node).toBe(1);
    });
  });
});
