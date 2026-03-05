// Composition Algorithms - Re-exports

export {
  equalDistribute,
  equalDistributeVertical,
  equalDistributeCentered,
  type HorizontalItem,
  type VerticalItem,
} from './equal-distribute.js';

export {
  gridLayout,
  autoGridLayout,
  calculateOptimalGrid,
  getCellPosition,
  type GridCell,
} from './grid-layout.js';

export {
  weightedSplit,
  weightedSplitVertical,
  threeWaySplit,
  SPLIT_RATIOS,
  type SplitZone,
  type HorizontalSplit,
  type VerticalSplit,
} from './weighted-split.js';

export {
  verticalStack,
  verticalStackEqual,
  verticalStackWeighted,
  stackTotalHeight,
  fitStack,
  type StackedItem,
} from './vertical-stack.js';

export {
  centerHorizontal,
  centerVertical,
  centerBoth,
  centerOnSlide,
  alignLeft,
  alignRight,
  alignTop,
  alignBottom,
  anchorPosition,
  type CenteredPosition,
  type AnchorPoint,
} from './centering.js';

export {
  radialDistribute,
  semicircleDistribute,
  arcDistribute,
  concentricDistribute,
  calculateOptimalRadius,
  toDegrees,
  toRadians,
  angleBetween,
  distanceBetween,
  type RadialPosition,
} from './radial-distribute.js';

export {
  proportionalSize,
  proportionalSizeLog,
  proportionalSizeSqrt,
  normalizeToTotal,
  toPercentages,
  clampSizes,
  pyramidWidths,
  stepHeights,
} from './proportional-size.js';

// Visual Polish Algorithms

export {
  interpolateColor,
  buildGradientStack,
  buildSimpleGradient,
  buildTripleGradient,
  buildGradientCard,
  gradientAccentBar,
  gradientGlowCircle,
  type GradientDirection,
  type GradientStop,
  type GradientConfig,
} from './gradient-fill.js';

export {
  buildShadowLayers,
  buildGlow,
  buildContactShadow,
  applyShadowElevation,
  autoShadow,
  heroCardShadow,
  SHADOW_LAYERS,
  ELEVATION_PRESETS,
  type ShadowLayer,
  type ShadowElevation,
  type ShadowPresetName,
} from './shadow-layers.js';

export {
  buildGlassCard,
  buildGradientGlassCard,
  buildNeumorphCard,
  GLASS_PRESETS,
  type GlassConfig,
} from './glassmorphism.js';

export {
  buildHorizontalLine,
  buildVerticalLine,
  buildDiagonalLine,
  buildElbowConnector,
  buildCurvedConnector,
  buildAccentBar,
  buildDottedSeparator,
  buildGradientLine,
  mapDashPattern,
  LINE_PRESETS,
  type LineConfig,
  type LineCap,
  type ArrowStyle,
  type DashPattern,
} from './line-styles.js';

export {
  getZLayer,
  sortByZLayer,
  groupByZLayer,
  applyZLayerProperties,
  buildWithDepth,
  elevate,
  createDimOverlay,
  calculateVisualPriority,
  Z_LAYER,
  LAYER_CONFIGS,
  type ZLayerLevel,
  type LayerConfig,
} from './depth-layers.js';

export {
  buildPillBadge,
  buildStatusDot,
  buildProgressBar,
  buildCircularProgress,
  buildCornerAccent,
  buildStarRating,
  buildStepNumber,
  buildCheckMark,
  buildDotPattern,
  accentDot,
  titleAccentBar,
  squircleIconBg,
  sectionDivider,
  getCardBorderProps,
  applyTypographyRefinements,
  TYPOGRAPHY,
  type AccentPalette,
} from './micro-polish.js';

export {
  buildGridPattern,
  buildDotGrid,
  buildCornerDecorations,
  buildGradientMesh,
  buildBlobDecoration,
  buildWavePattern,
  buildDiagonalStripes,
  buildNoiseTexture,
  buildVignette,
} from './background-patterns.js';

export {
  buildStyledText,
  buildOverline,
  buildPullQuote,
  buildDropCap,
  buildHighlightedText,
  buildUnderlinedText,
  buildAccentedBlock,
  calculateFitFontSize,
  TYPOGRAPHY_STYLES,
  type TypographyStyle,
} from './typography-polish.js';

// Composite Shape Helpers

export {
  // Individual builders
  buildBadge,
  buildLabeledShape,
  buildArrowConnector,
  buildCard,
  buildStepIndicator,
  buildCustomPolygon,
  // Smart router (returns CompositeResult)
  buildShape,
  detectShapeTier,
  detectCompositeType,
  canUseBuiltIn,
  requiresComposite,
  requiresCustomGeometry,
  // Composite utilities
  unwrapComposite,
  moveComposite,
  scaleComposite,
  compositesOverlap,
  findCompositeElements,
  isPartOfComposite,
  getCompositeId,
  cloneComposite,
  calculateBounds,
  // ID management
  resetIdCounter,
  resetCompositeIdCounter,
  // Presets
  COMPOSITE_PRESETS,
  // Types - configs
  type BaseCompositeConfig,
  type BadgeConfig,
  type LabeledShapeConfig,
  type ArrowConnectorConfig,
  type CardConfig,
  type StepIndicatorConfig,
  type PolygonConfig,
  type SmartShapeConfig,
  // Types - composite result
  type CompositeResult,
  type CompositeBounds,
  type CompositeType,
  type ShapeTier,
} from './composite-shapes.js';

// Shape Registry & Matching

export {
  // Registry class
  ShapeRegistry,
  getShapeRegistry,
  // Fingerprint utilities
  createFingerprint,
  detectCategory,
  exportRegistryToJson,
  // Types
  type ShapeFingerprint,
  type ShapeCategory,
  type RegisteredShape,
  type RegisteredTemplate,
  type TemplateCategory,
  type RegisteredTemplateStyle,
  type ShapeMatchResult,
} from './shape-registry.js';

export {
  // Matcher class
  ShapeMatcher,
  getShapeMatcher,
  // Convenience functions
  identifyShape,
  identifyShapes,
  quickMatchShape,
  // Integration helpers
  buildFromExtracted,
  analyzeForBuilding,
  // Types
  type ExtractedShapeData,
  type ShapeIdentification,
  type BatchIdentificationResult,
} from './shape-matcher.js';
