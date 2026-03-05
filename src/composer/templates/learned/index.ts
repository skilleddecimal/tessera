/**
 * Learned Templates Module
 *
 * Re-exports all learned template functionality.
 */

// Type definitions
export type {
  ShapeTier,
  ShapeApplicability,
  ComponentRole,
  LearnedComponent,
  LayoutRules,
  LearnedStyle,
  LearnedFunnelStyle,
  ShapeRenderMethod,
  ShapeSelectionResult,
  LearnedShapeProps,
} from './learned-style-types.js';

// Shape selector
export {
  SHAPE_MAP_KEYS,
  TEMPLATE_DEFAULT_SHAPES,
  loadLearnedShapes,
  clearShapeCache,
  getCompatibilityScore,
  selectShapeForTemplate,
  selectShapeSync,
  selectShape,
  pointsToSvgPath,
  scaleSvgPath,
  generateShapeSvg,
  svgToDataUrl,
} from './shape-selector.js';

// Funnel loader
export {
  loadLearnedFunnelStyles,
  getLearnedFunnelStyles,
  clearLearnedStylesCache,
  registerLearnedStyle,
  findBestLearnedStyle,
  renderLearnedFunnelStyle,
  selectLearnedFunnelStyle,
  getLearnedStyleById,
} from './funnel-loader.js';
