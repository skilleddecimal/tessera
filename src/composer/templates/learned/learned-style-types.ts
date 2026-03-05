/**
 * Type definitions for learned template styles.
 *
 * These types bridge the Python learning system (which extracts templates from PPTX)
 * with the TypeScript composer (which generates slides).
 */

// ═══════════════════════════════════════════════════════════════════════════════
// Shape Applicability (mirrors Python ShapeApplicability)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Shape tier classification.
 * Tier 1 = Universal (works anywhere)
 * Tier 2 = Template-Specific (works on certain templates)
 * Tier 3 = Unique (only works on source design)
 */
export type ShapeTier = 1 | 2 | 3;

export interface ShapeApplicability {
  tier: ShapeTier;
  tierName: 'Universal' | 'Template-Specific' | 'Unique';
  allowedTemplates: string[];      // Templates where shape can be used
  disallowedTemplates: string[];   // Templates where shape should NOT be used
  preferredTemplates: string[];    // Templates where shape looks best
  orientation: 'horizontal' | 'vertical' | 'any';
  minCount: number;                // Minimum items for shape to look good
  maxCount: number;                // Maximum before it looks crowded
  sourceTemplate: string;          // Original template (for tier 3)
  userClassified: boolean;         // True if user manually classified
  autoConfidence: number;          // Confidence of auto-detection (0-1)
  dataTypes: string[];             // Allowed data types (date, number, etc.)
}

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Component (shape within a template)
// ═══════════════════════════════════════════════════════════════════════════════

export type ComponentRole = 'stage_shape' | 'stage_label' | 'title' | 'subtitle' | 'connector' | 'icon' | 'background';

export interface LearnedComponent {
  id: string;
  role: ComponentRole;
  stageIndex: number;              // Which stage this belongs to (-1 for global)

  // Position (normalized 0-1 relative to slide dimensions)
  relativeX: number;
  relativeY: number;
  relativeW: number;
  relativeH: number;

  // Absolute position (inches, from original)
  absoluteX: number;
  absoluteY: number;
  absoluteW: number;
  absoluteH: number;

  // Shape rendering
  shapeType: 'auto_shape' | 'freeform' | 'text_box' | 'picture';
  autoShapeType?: string;          // SHAPE_MAP key (TRAPEZOID, CHEVRON, etc.)
  svgPath?: string;                // SVG path for freeform shapes
  points?: number[][];             // Polygon points [[x,y], ...]

  // Styling
  fillColor?: string;              // Hex color without #
  gradientStops?: Array<{ position: number; color: string }>;
  strokeColor?: string;
  strokeWidth?: number;
  opacity?: number;

  // Text properties (for labels)
  text?: string;
  fontSize?: number;
  fontFamily?: string;
  fontColor?: string;
  textAlign?: 'left' | 'center' | 'right';
  textValign?: 'top' | 'middle' | 'bottom';
  bold?: boolean;
  italic?: boolean;
}

// ═══════════════════════════════════════════════════════════════════════════════
// Layout Rules (how shapes are positioned and scaled)
// ═══════════════════════════════════════════════════════════════════════════════

export interface LayoutRules {
  stageCount: number;              // Number of stages in source template
  orientation: 'vertical' | 'horizontal';

  // Spacing
  stageSpacingX: number;           // Horizontal gap between stages (inches)
  stageSpacingY: number;           // Vertical gap between stages (inches)

  // Scaling progression
  widthProgression: number;        // Width multiplier per stage (0.8 = narrowing)
  heightProgression: number;       // Height multiplier per stage

  // Starting position
  startX: number;                  // First stage X position (inches)
  startY: number;                  // First stage Y position (inches)

  // Alignment
  alignment: 'left' | 'center' | 'right';
  verticalAlignment: 'top' | 'middle' | 'bottom';

  // Color handling
  colorPalette: string[];          // Extracted colors from source
  colorProgression: 'fixed' | 'gradient' | 'alternating';

  // Label positioning
  labelPosition: 'inside' | 'below' | 'above' | 'left' | 'right';
  labelOffsetX: number;
  labelOffsetY: number;

  // Text constraints
  textConstraints: {
    maxCharsPerLine: number;
    maxLines: number;
    minFontSize: number;
    maxFontSize: number;
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Style (complete template definition)
// ═══════════════════════════════════════════════════════════════════════════════

export interface LearnedStyle {
  id: string;                      // Unique identifier
  name: string;                    // Human-readable name
  templateType: string;            // 'funnel', 'pyramid', 'process_horizontal', etc.
  description: string;

  // Selection hints
  keywords: string[];              // Keywords for semantic matching
  idealStages: {
    min: number;
    max: number;
  };
  prefersPercentages: boolean;

  // Layout configuration
  layout: LayoutRules;

  // Shape components
  components: LearnedComponent[];

  // Source information
  sourceInfo: {
    pptx: string;                  // Original file path
    slide: number;                 // Slide index
    learnedAt: string;             // ISO timestamp
    confidence: number;            // Detection confidence
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// Funnel-Specific Types
// ═══════════════════════════════════════════════════════════════════════════════

export interface LearnedFunnelStyle extends LearnedStyle {
  templateType: 'funnel';

  // Funnel-specific layout
  funnelLayout: {
    direction: 'top_to_bottom' | 'left_to_right';
    narrowingFactor: number;       // How much each stage narrows (0-1)
    gapBetweenStages: number;      // Gap in inches
    showPercentages: boolean;
    showLabels: boolean;
    labelInside: boolean;
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// Shape Selection Result
// ═══════════════════════════════════════════════════════════════════════════════

export type ShapeRenderMethod = 'builtin' | 'composite' | 'svg';

export interface ShapeSelectionResult {
  method: ShapeRenderMethod;
  builtinShape?: string;           // SHAPE_MAP key if method === 'builtin'
  svgPath?: string;                // SVG path if method === 'svg'
  compositeShapes?: string[];      // Multiple shapes if method === 'composite'
  confidence: number;              // How confident we are in this selection
  source: 'tier3' | 'tier2' | 'tier1' | 'fallback';
}

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Shape Props (for pptx-renderer)
// ═══════════════════════════════════════════════════════════════════════════════

export interface LearnedShapeProps {
  component: LearnedComponent;
  style: LearnedStyle;
  stageIndex: number;
  totalStages: number;
  fillColor: string;               // Computed fill color (from palette)
  scale: {
    x: number;
    y: number;
  };
}
