/**
 * Graph Engine Module
 *
 * Provides automatic graph layout using multiple algorithms:
 * - Dagre: Hierarchical DAG layout
 * - Force-directed: Fruchterman-Reingold for general graphs
 * - Tree: Reingold-Tilford for strict trees
 * - Radial: Hub-and-spoke for star topologies
 *
 * Also includes graph classification and styling utilities.
 */

// Dagre layout (hierarchical)
export {
  layoutGraph,
  edgeToPath,
  getEdgeEndpoints,
  type GraphLayout,
  type PositionedNode,
  type PositionedEdge,
  type PositionedGroup,
  type LayoutOptions,
} from './dagre-layout.js';

// Graph composer (converts layout to elements)
export {
  composeGraphElements,
  composeGraph,
  type GraphComposerOptions,
} from './graph-composer.js';

// Node styles and sizing
export {
  NODE_SIZES,
  NODE_VISUAL_STYLES,
  getNodeSize,
  getNodeVisualStyle,
  getNodeDimensions,
  type NodeType,
  type NodeSize,
  type NodeVisualStyle,
} from './node-styles.js';

// Graph classifier
export {
  classifyGraphLayout,
  explainClassification,
  type GraphClassification,
} from './classifier.js';

// Force-directed layout
export {
  forceLayout,
  type ForceLayoutOptions,
} from './force-layout.js';

// Tree layout
export {
  treeLayout,
  type TreeLayoutOptions,
} from './tree-layout.js';

// Radial layout
export {
  radialLayout,
  multiRingRadialLayout,
  type RadialLayoutOptions,
} from './radial-layout.js';

// ML-based layout selector
export {
  selectLayout,
  selectLayoutWithModel,
  extractFeatures,
  getFeatureImportance,
  type LayoutType,
  type LayoutFeatures,
  type LayoutSelection,
} from './layout-selector.js';

// Edge routing
export {
  routeEdges,
  orthogonalRoute,
  smoothPath,
  type Point,
  type NodeBounds,
  type RoutedEdge,
} from './edge-router.js';

// Multi-slide decomposition
export {
  needsDecomposition,
  decomposeGraph,
  getSlideInfo,
  estimateSlideCount,
  type DecomposedGraph,
} from './multi-slide.js';
