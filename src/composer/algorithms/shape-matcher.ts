/**
 * Shape Matcher - Identify and match shapes against the registry
 *
 * Provides:
 * - Shape identification from extracted data
 * - Confidence scoring for matches
 * - Config suggestions for composite shape building
 */

import {
  ShapeRegistry,
  getShapeRegistry,
  ShapeFingerprint,
  RegisteredShape,
  ShapeMatchResult,
  ShapeCategory,
  createFingerprint,
  detectCategory,
} from './shape-registry.js';

import type {
  SmartShapeConfig,
  PolygonConfig,
  CompositeResult,
  ShapeTier,
} from './composite-shapes.js';

// ═══════════════════════════════════════════════════════════════════════════════
// Types
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Extracted shape data from PPTX (matches Python ExtractedShapeExtended)
 */
export interface ExtractedShapeData {
  shape_type: string;
  x: number;
  y: number;
  w: number;
  h: number;
  text?: string;
  font_size?: number;
  font_bold?: boolean;
  font_color?: string;
  fill_color?: string;
  fill_gradient?: string[];
  line_color?: string;
  line_width?: number;
  rotation?: number;
  auto_shape_type?: string;
  opacity?: number;
  children?: ExtractedShapeData[];

  // Extended properties from enhanced extraction
  svg_path?: string;
  path_points?: Array<[number, number]>;
  is_custom?: boolean;
  geometry_hash?: string;
  pptx_shape_name?: string;
  has_adjustments?: boolean;
}

/**
 * Result of shape identification
 */
export interface ShapeIdentification {
  /** Original extracted data */
  extracted: ExtractedShapeData;

  /** Whether a match was found */
  identified: boolean;

  /** Confidence level of identification (0-1) */
  confidence: number;

  /** Detected tier (builtin, composite, custom) */
  tier: ShapeTier;

  /** Matched registered shape (if any) */
  registeredShape?: RegisteredShape;

  /** Suggested configuration for building */
  suggestedConfig: SmartShapeConfig | PolygonConfig;

  /** Match details for debugging */
  matchDetails: Record<string, number>;

  /** Whether this shape should be learned */
  shouldLearn: boolean;
}

/**
 * Batch identification result
 */
export interface BatchIdentificationResult {
  shapes: ShapeIdentification[];
  stats: {
    total: number;
    identified: number;
    unidentified: number;
    byTier: Record<ShapeTier, number>;
    avgConfidence: number;
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// Shape Matcher Class
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Shape matcher for identifying extracted shapes
 */
export class ShapeMatcher {
  private registry: ShapeRegistry;

  constructor(registry?: ShapeRegistry) {
    this.registry = registry || getShapeRegistry();
  }

  // ─── Single Shape Identification ─────────────────────────────────────────

  /**
   * Identify a single extracted shape
   */
  identify(extracted: ExtractedShapeData): ShapeIdentification {
    // Create fingerprint from extracted data
    const fingerprint = this.createFingerprintFromExtracted(extracted);

    // Try to match against registry
    const matchResult = this.registry.matchShape(fingerprint);

    // Determine tier based on match and shape properties
    const tier = this.determineTier(extracted, matchResult);

    // Generate suggested config
    const suggestedConfig = this.generateConfig(extracted, matchResult, tier);

    // Determine if we should learn this shape
    const shouldLearn = this.shouldLearnShape(extracted, matchResult);

    return {
      extracted,
      identified: matchResult.matched,
      confidence: matchResult.confidence,
      tier,
      registeredShape: matchResult.registeredShape,
      suggestedConfig,
      matchDetails: matchResult.matchDetails,
      shouldLearn,
    };
  }

  /**
   * Identify multiple shapes in batch
   */
  identifyBatch(shapes: ExtractedShapeData[]): BatchIdentificationResult {
    const identifications = shapes.map(s => this.identify(s));

    // Calculate stats
    const stats = {
      total: identifications.length,
      identified: identifications.filter(i => i.identified).length,
      unidentified: identifications.filter(i => !i.identified).length,
      byTier: {
        builtin: 0,
        composite: 0,
        custom: 0,
      } as Record<ShapeTier, number>,
      avgConfidence: 0,
    };

    let totalConfidence = 0;
    for (const id of identifications) {
      stats.byTier[id.tier] = (stats.byTier[id.tier] || 0) + 1;
      totalConfidence += id.confidence;
    }

    stats.avgConfidence = stats.total > 0 ? totalConfidence / stats.total : 0;

    return { shapes: identifications, stats };
  }

  // ─── Fingerprint Creation ────────────────────────────────────────────────

  /**
   * Create fingerprint from extracted shape data
   */
  private createFingerprintFromExtracted(
    extracted: ExtractedShapeData
  ): ShapeFingerprint {
    const category = detectCategory(
      extracted.shape_type,
      extracted.auto_shape_type
    );

    return createFingerprint(extracted.w, extracted.h, {
      pointCount: extracted.path_points?.length,
      hasGradient: (extracted.fill_gradient?.length ?? 0) > 0,
      hasText: (extracted.text?.trim().length ?? 0) > 0,
      childCount: extracted.children?.length ?? 0,
      category,
    });
  }

  // ─── Tier Determination ──────────────────────────────────────────────────

  /**
   * Determine the appropriate tier for a shape
   */
  private determineTier(
    extracted: ExtractedShapeData,
    matchResult: ShapeMatchResult
  ): ShapeTier {
    // High confidence match to builtin → use builtin
    if (
      matchResult.matched &&
      matchResult.confidence >= 0.85 &&
      matchResult.registeredShape?.type === 'builtin'
    ) {
      return 'builtin';
    }

    // Freeform or has custom path → custom geometry
    if (
      extracted.shape_type === 'freeform' ||
      extracted.svg_path ||
      (extracted.path_points && extracted.path_points.length > 6)
    ) {
      return 'custom';
    }

    // Has children or complex structure → composite
    if (extracted.children && extracted.children.length > 0) {
      return 'composite';
    }

    // Moderate match → try composite first
    if (matchResult.matched && matchResult.confidence >= 0.6) {
      return matchResult.registeredShape?.type === 'composite'
        ? 'composite'
        : 'builtin';
    }

    // Low or no match → custom
    return 'custom';
  }

  // ─── Config Generation ───────────────────────────────────────────────────

  /**
   * Generate configuration for building the shape
   */
  private generateConfig(
    extracted: ExtractedShapeData,
    matchResult: ShapeMatchResult,
    tier: ShapeTier
  ): SmartShapeConfig | PolygonConfig {
    // If we have a matched shape with config, use it as base
    if (matchResult.registeredShape?.builderConfig) {
      return {
        ...matchResult.registeredShape.builderConfig,
        x: extracted.x,
        y: extracted.y,
        w: extracted.w,
        h: extracted.h,
        fill: extracted.fill_color || matchResult.registeredShape.builderConfig.fill || 'CCCCCC',
      };
    }

    // For custom shapes with path points, create polygon config
    if (tier === 'custom' && extracted.path_points?.length) {
      const polygonConfig: PolygonConfig = {
        points: extracted.path_points.map(p => ({ x: p[0], y: p[1] })),
        fill: extracted.fill_color || 'CCCCCC',
        stroke: extracted.line_color,
        strokeWidth: extracted.line_width,
      };
      return polygonConfig;
    }

    // Map to ShapeType (must be valid)
    const mappedShape = this.mapToBuiltinShape(extracted);

    // Generate SmartShapeConfig based on extracted data
    const config: SmartShapeConfig = {
      shape: mappedShape as import('../../types/index.js').ShapeType,
      x: extracted.x,
      y: extracted.y,
      w: extracted.w,
      h: extracted.h,
      fill: extracted.fill_color || 'CCCCCC',
    };

    // Add optional properties that SmartShapeConfig supports
    if (extracted.text) {
      config.label = extracted.text;
      config.labelPosition = 'inside';
    }
    if (extracted.line_color) {
      config.stroke = extracted.line_color;
      config.strokeWidth = extracted.line_width || 1;
    }
    // Note: SmartShapeConfig doesn't support gradient or rotation directly
    // These would need to be handled at the element level

    return config;
  }

  /**
   * Map extracted shape type to builtin shape name
   */
  private mapToBuiltinShape(extracted: ExtractedShapeData): string {
    const autoShape = (extracted.auto_shape_type || '').toUpperCase();

    // Direct mapping for common shapes
    const mapping: Record<string, string> = {
      RECTANGLE: 'RECTANGLE',
      ROUNDED_RECTANGLE: 'ROUNDED_RECTANGLE',
      OVAL: 'OVAL',
      ELLIPSE: 'OVAL',
      TRIANGLE: 'TRIANGLE',
      RIGHT_TRIANGLE: 'RIGHT_TRIANGLE',
      DIAMOND: 'DIAMOND',
      PENTAGON: 'PENTAGON',
      HEXAGON: 'HEXAGON',
      OCTAGON: 'OCTAGON',
      TRAPEZOID: 'TRAPEZOID',
      PARALLELOGRAM: 'PARALLELOGRAM',
      STAR_5_POINTS: 'STAR_5',
      '5_POINT_STAR': 'STAR_5',
      STAR_6_POINTS: 'STAR_6',
      RIGHT_ARROW: 'ARROW_RIGHT',
      LEFT_ARROW: 'ARROW_LEFT',
      UP_ARROW: 'ARROW_UP',
      DOWN_ARROW: 'ARROW_DOWN',
      CHEVRON: 'CHEVRON',
      NOTCHED_RIGHT_ARROW: 'NOTCHED_ARROW',
      FLOWCHART_PROCESS: 'PROCESS',
      FLOWCHART_DECISION: 'DECISION',
      FLOWCHART_TERMINATOR: 'TERMINATOR',
    };

    // Try direct mapping
    for (const [key, value] of Object.entries(mapping)) {
      if (autoShape.includes(key)) {
        return value;
      }
    }

    // Default based on shape type
    if (extracted.shape_type === 'text_box') {
      return 'RECTANGLE';
    }

    // Fallback to rectangle
    return 'RECTANGLE';
  }

  // ─── Learning Decision ───────────────────────────────────────────────────

  /**
   * Determine if a shape should be learned (added to registry)
   */
  private shouldLearnShape(
    extracted: ExtractedShapeData,
    matchResult: ShapeMatchResult
  ): boolean {
    // Already marked as custom
    if (extracted.is_custom) {
      return true;
    }

    // No match or low confidence
    if (!matchResult.matched || matchResult.confidence < 0.6) {
      // Only learn if it has interesting properties
      return (
        extracted.shape_type === 'freeform' ||
        (extracted.path_points?.length ?? 0) > 4 ||
        extracted.svg_path !== undefined
      );
    }

    return false;
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Convenience Functions
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Default matcher instance
 */
let defaultMatcher: ShapeMatcher | null = null;

/**
 * Get the default shape matcher
 */
export function getShapeMatcher(): ShapeMatcher {
  if (!defaultMatcher) {
    defaultMatcher = new ShapeMatcher();
  }
  return defaultMatcher;
}

/**
 * Identify a single shape using the default matcher
 */
export function identifyShape(
  extracted: ExtractedShapeData
): ShapeIdentification {
  return getShapeMatcher().identify(extracted);
}

/**
 * Identify multiple shapes using the default matcher
 */
export function identifyShapes(
  shapes: ExtractedShapeData[]
): BatchIdentificationResult {
  return getShapeMatcher().identifyBatch(shapes);
}

/**
 * Quick check if a shape matches a known pattern
 */
export function quickMatchShape(
  extracted: ExtractedShapeData,
  threshold: number = 0.6
): {
  matched: boolean;
  shapeName?: string;
  confidence: number;
} {
  const identification = identifyShape(extracted);

  return {
    matched: identification.confidence >= threshold,
    shapeName: identification.registeredShape?.name,
    confidence: identification.confidence,
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// Integration with composite-shapes.ts
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Build a shape from extracted data, using the appropriate tier
 */
export async function buildFromExtracted(
  extracted: ExtractedShapeData,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  buildShape: (config: SmartShapeConfig) => CompositeResult
): Promise<{
  result: CompositeResult;
  identification: ShapeIdentification;
}> {
  const identification = identifyShape(extracted);

  // Build using suggested config
  const config = identification.suggestedConfig as SmartShapeConfig;
  const result = buildShape(config);

  return { result, identification };
}

/**
 * Analyze an array of extracted shapes and return build suggestions
 */
export function analyzeForBuilding(
  shapes: ExtractedShapeData[]
): {
  canBuild: ExtractedShapeData[];
  needsLearning: ExtractedShapeData[];
  suggestions: Map<ExtractedShapeData, SmartShapeConfig>;
} {
  const canBuild: ExtractedShapeData[] = [];
  const needsLearning: ExtractedShapeData[] = [];
  const suggestions = new Map<ExtractedShapeData, SmartShapeConfig>();

  for (const shape of shapes) {
    const identification = identifyShape(shape);

    if (identification.shouldLearn) {
      needsLearning.push(shape);
    } else {
      canBuild.push(shape);
      suggestions.set(shape, identification.suggestedConfig as SmartShapeConfig);
    }
  }

  return { canBuild, needsLearning, suggestions };
}
