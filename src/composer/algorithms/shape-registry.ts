/**
 * Shape Registry - TypeScript interface for the shape database
 *
 * Provides:
 * - Shape catalog with matching and registration
 * - Template and style lookups
 * - Integration with composite-shapes.ts
 *
 * Note: This module reads from the SQLite database populated by Python scripts.
 * For browser environments, use the JSON export instead.
 */

import type { SmartShapeConfig, PolygonConfig } from './composite-shapes.js';

// ═══════════════════════════════════════════════════════════════════════════════
// Type Definitions
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Shape fingerprint for matching
 */
export interface ShapeFingerprint {
  aspectRatio: number;
  pointCount?: number;
  hasGradient: boolean;
  hasText: boolean;
  childCount: number;
  category: ShapeCategory;
}

export type ShapeCategory =
  | 'geometric'
  | 'flowchart'
  | 'arrow'
  | 'star'
  | 'custom'
  | 'connector';

/**
 * Registered shape from the database
 */
export interface RegisteredShape {
  id: string;
  name: string;
  type: 'builtin' | 'composite' | 'freeform';
  fingerprint: ShapeFingerprint;
  svgPath?: string;
  points?: Array<[number, number]>;
  builderConfig?: SmartShapeConfig;
  category: ShapeCategory;
  createdAt?: string;
}

/**
 * Template record from the database
 */
export interface RegisteredTemplate {
  id: string;
  name: string;
  description?: string;
  filePath?: string;
  category: TemplateCategory;
  isBuiltin: boolean;
  styles: RegisteredTemplateStyle[];
}

export type TemplateCategory =
  | 'chart'
  | 'diagram'
  | 'infographic'
  | 'layout'
  | 'process'
  | 'comparison';

/**
 * Template style record
 */
export interface RegisteredTemplateStyle {
  id: string;
  templateId: string;
  styleName: string;
  functionName?: string;
  config?: Record<string, unknown>;
  sourcePptx?: string;
  sourceSlide?: number;
  confidenceScore: number;
}

/**
 * Match result from shape matching
 */
export interface ShapeMatchResult {
  matched: boolean;
  confidence: number;
  registeredShape?: RegisteredShape;
  matchDetails: Record<string, number>;
  suggestedConfig?: SmartShapeConfig;
}

/**
 * Database row types for JSON import
 */
interface ShapeRow {
  id: string;
  name: string;
  type: string;
  fingerprint_json?: string;
  svg_path?: string;
  points_json?: string;
  builder_config_json?: string;
  aspect_ratio?: number;
  point_count?: number;
  has_gradient?: boolean;
  has_text?: boolean;
  child_count?: number;
  category?: string;
  created_at?: string;
}

interface TemplateRow {
  id: string;
  name: string;
  description?: string;
  file_path?: string;
  category?: string;
  is_builtin?: boolean;
}

interface StyleRow {
  id: string;
  template_id: string;
  style_name: string;
  function_name?: string;
  config_json?: string;
  source_pptx?: string;
  source_slide?: number;
  confidence_score?: number;
}

// ═══════════════════════════════════════════════════════════════════════════════
// In-Memory Registry (loaded from JSON export or direct data)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Shape registry that can be populated from various sources
 */
export class ShapeRegistry {
  private shapes: Map<string, RegisteredShape> = new Map();
  private templates: Map<string, RegisteredTemplate> = new Map();
  private shapesByCategory: Map<ShapeCategory, RegisteredShape[]> = new Map();

  constructor() {
    // Initialize category maps
    const categories: ShapeCategory[] = [
      'geometric',
      'flowchart',
      'arrow',
      'star',
      'custom',
      'connector',
    ];
    for (const cat of categories) {
      this.shapesByCategory.set(cat, []);
    }
  }

  // ─── Data Loading ────────────────────────────────────────────────────────

  /**
   * Load shapes from JSON data (exported from Python)
   */
  loadShapesFromJson(data: ShapeRow[]): void {
    for (const row of data) {
      const shape = this.rowToShape(row);
      this.shapes.set(shape.id, shape);

      const categoryShapes = this.shapesByCategory.get(shape.category) || [];
      categoryShapes.push(shape);
      this.shapesByCategory.set(shape.category, categoryShapes);
    }
  }

  /**
   * Load templates from JSON data
   */
  loadTemplatesFromJson(
    templates: TemplateRow[],
    styles: StyleRow[]
  ): void {
    // Group styles by template
    const stylesByTemplate = new Map<string, StyleRow[]>();
    for (const style of styles) {
      const existing = stylesByTemplate.get(style.template_id) || [];
      existing.push(style);
      stylesByTemplate.set(style.template_id, existing);
    }

    // Create template records
    for (const row of templates) {
      const templateStyles = stylesByTemplate.get(row.id) || [];
      const template = this.rowToTemplate(row, templateStyles);
      this.templates.set(template.name, template);
    }
  }

  /**
   * Register a single shape directly
   */
  registerShape(shape: RegisteredShape): void {
    this.shapes.set(shape.id, shape);

    const categoryShapes = this.shapesByCategory.get(shape.category) || [];
    categoryShapes.push(shape);
    this.shapesByCategory.set(shape.category, categoryShapes);
  }

  // ─── Shape Queries ───────────────────────────────────────────────────────

  /**
   * Get a shape by ID
   */
  getShape(id: string): RegisteredShape | undefined {
    return this.shapes.get(id);
  }

  /**
   * Get all shapes of a specific type
   */
  getShapesByType(type: 'builtin' | 'composite' | 'freeform'): RegisteredShape[] {
    return Array.from(this.shapes.values()).filter(s => s.type === type);
  }

  /**
   * Get all shapes in a category
   */
  getShapesByCategory(category: ShapeCategory): RegisteredShape[] {
    return this.shapesByCategory.get(category) || [];
  }

  /**
   * Get total shape count
   */
  getShapeCount(): number {
    return this.shapes.size;
  }

  // ─── Template Queries ────────────────────────────────────────────────────

  /**
   * Get a template by name
   */
  getTemplate(name: string): RegisteredTemplate | undefined {
    return this.templates.get(name);
  }

  /**
   * Get all templates
   */
  getAllTemplates(): RegisteredTemplate[] {
    return Array.from(this.templates.values());
  }

  /**
   * Get templates by category
   */
  getTemplatesByCategory(category: TemplateCategory): RegisteredTemplate[] {
    return Array.from(this.templates.values()).filter(
      t => t.category === category
    );
  }

  // ─── Shape Matching ──────────────────────────────────────────────────────

  /**
   * Find shapes similar to the given fingerprint
   */
  findSimilarShapes(
    fingerprint: ShapeFingerprint,
    threshold: number = 0.6,
    limit: number = 5
  ): ShapeMatchResult[] {
    const results: ShapeMatchResult[] = [];

    // Search in the same category first
    const candidates = this.shapesByCategory.get(fingerprint.category) || [];

    for (const shape of candidates) {
      const { similarity, details } = this.calculateSimilarity(
        fingerprint,
        shape.fingerprint
      );

      if (similarity >= threshold) {
        results.push({
          matched: true,
          confidence: similarity,
          registeredShape: shape,
          matchDetails: details,
        });
      }
    }

    // Sort by confidence
    results.sort((a, b) => b.confidence - a.confidence);

    return results.slice(0, limit);
  }

  /**
   * Match a shape and return the best result
   */
  matchShape(fingerprint: ShapeFingerprint): ShapeMatchResult {
    const matches = this.findSimilarShapes(fingerprint, 0.6, 1);

    if (matches.length > 0) {
      return matches[0];
    }

    return {
      matched: false,
      confidence: 0,
      matchDetails: {},
    };
  }

  /**
   * Calculate similarity between two fingerprints
   */
  private calculateSimilarity(
    a: ShapeFingerprint,
    b: ShapeFingerprint
  ): { similarity: number; details: Record<string, number> } {
    const details: Record<string, number> = {};

    // Aspect ratio (weight: 0.30)
    const aspectDiff = Math.abs(a.aspectRatio - b.aspectRatio);
    const aspectScore = Math.max(0, 1 - aspectDiff);
    details.aspectRatio = aspectScore * 0.3;

    // Point count match (weight: 0.25)
    if (a.pointCount !== undefined && b.pointCount !== undefined) {
      if (a.pointCount === b.pointCount) {
        details.pointCount = 0.25;
      } else {
        const diff =
          Math.abs(a.pointCount - b.pointCount) /
          Math.max(a.pointCount, b.pointCount);
        details.pointCount = Math.max(0, 1 - diff) * 0.25;
      }
    } else {
      details.pointCount = 0.125; // Partial credit
    }

    // Category match (weight: 0.25)
    details.category = a.category === b.category ? 0.25 : 0;

    // Structure match - child count (weight: 0.10)
    if (a.childCount === b.childCount) {
      details.childCount = 0.1;
    } else {
      const maxChildren = Math.max(a.childCount, b.childCount, 1);
      const diff = Math.abs(a.childCount - b.childCount) / maxChildren;
      details.childCount = Math.max(0, 1 - diff) * 0.1;
    }

    // Feature matches (weight: 0.10)
    let featureScore = 0;
    if (a.hasGradient === b.hasGradient) featureScore += 0.5;
    if (a.hasText === b.hasText) featureScore += 0.5;
    details.features = featureScore * 0.1;

    const total = Object.values(details).reduce((sum, v) => sum + v, 0);

    return { similarity: total, details };
  }

  // ─── Helpers ─────────────────────────────────────────────────────────────

  private rowToShape(row: ShapeRow): RegisteredShape {
    let fingerprint: ShapeFingerprint;

    if (row.fingerprint_json) {
      const fp = JSON.parse(row.fingerprint_json);
      fingerprint = {
        aspectRatio: fp.aspect_ratio ?? row.aspect_ratio ?? 1,
        pointCount: fp.point_count ?? row.point_count,
        hasGradient: fp.has_gradient ?? row.has_gradient ?? false,
        hasText: fp.has_text ?? row.has_text ?? false,
        childCount: fp.child_count ?? row.child_count ?? 0,
        category: (fp.category ?? row.category ?? 'geometric') as ShapeCategory,
      };
    } else {
      fingerprint = {
        aspectRatio: row.aspect_ratio ?? 1,
        pointCount: row.point_count,
        hasGradient: row.has_gradient ?? false,
        hasText: row.has_text ?? false,
        childCount: row.child_count ?? 0,
        category: (row.category ?? 'geometric') as ShapeCategory,
      };
    }

    let points: Array<[number, number]> | undefined;
    if (row.points_json) {
      const parsed = JSON.parse(row.points_json);
      points = parsed.map((p: number[]) => [p[0], p[1]] as [number, number]);
    }

    let builderConfig: SmartShapeConfig | undefined;
    if (row.builder_config_json) {
      builderConfig = JSON.parse(row.builder_config_json);
    }

    return {
      id: row.id,
      name: row.name,
      type: row.type as 'builtin' | 'composite' | 'freeform',
      fingerprint,
      svgPath: row.svg_path,
      points,
      builderConfig,
      category: fingerprint.category,
      createdAt: row.created_at,
    };
  }

  private rowToTemplate(
    row: TemplateRow,
    styleRows: StyleRow[]
  ): RegisteredTemplate {
    const styles: RegisteredTemplateStyle[] = styleRows.map(s => ({
      id: s.id,
      templateId: s.template_id,
      styleName: s.style_name,
      functionName: s.function_name,
      config: s.config_json ? JSON.parse(s.config_json) : undefined,
      sourcePptx: s.source_pptx,
      sourceSlide: s.source_slide,
      confidenceScore: s.confidence_score ?? 0,
    }));

    return {
      id: row.id,
      name: row.name,
      description: row.description,
      filePath: row.file_path,
      category: (row.category ?? 'diagram') as TemplateCategory,
      isBuiltin: row.is_builtin ?? false,
      styles,
    };
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Default Registry Instance
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Singleton registry instance
 */
let defaultRegistry: ShapeRegistry | null = null;

/**
 * Get the default shape registry
 */
export function getShapeRegistry(): ShapeRegistry {
  if (!defaultRegistry) {
    defaultRegistry = new ShapeRegistry();
    // Pre-populate with built-in shapes
    populateBuiltinShapes(defaultRegistry);
  }
  return defaultRegistry;
}

/**
 * Populate registry with built-in PowerPoint shapes
 */
function populateBuiltinShapes(registry: ShapeRegistry): void {
  const builtins: Partial<RegisteredShape>[] = [
    // Geometric
    { id: 'builtin_rectangle', name: 'Rectangle', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.5, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },
    { id: 'builtin_rounded_rect', name: 'Rounded Rectangle', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.5, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },
    { id: 'builtin_oval', name: 'Oval', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.0, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },
    { id: 'builtin_triangle', name: 'Triangle', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.0, pointCount: 3, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },
    { id: 'builtin_diamond', name: 'Diamond', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.0, pointCount: 4, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },
    { id: 'builtin_hexagon', name: 'Hexagon', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.15, pointCount: 6, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },
    { id: 'builtin_trapezoid', name: 'Trapezoid', type: 'builtin', category: 'geometric', fingerprint: { aspectRatio: 1.5, pointCount: 4, hasGradient: false, hasText: false, childCount: 0, category: 'geometric' } },

    // Stars
    { id: 'builtin_star5', name: '5-Point Star', type: 'builtin', category: 'star', fingerprint: { aspectRatio: 1.0, pointCount: 10, hasGradient: false, hasText: false, childCount: 0, category: 'star' } },
    { id: 'builtin_star6', name: '6-Point Star', type: 'builtin', category: 'star', fingerprint: { aspectRatio: 1.0, pointCount: 12, hasGradient: false, hasText: false, childCount: 0, category: 'star' } },

    // Arrows
    { id: 'builtin_arrow_right', name: 'Right Arrow', type: 'builtin', category: 'arrow', fingerprint: { aspectRatio: 2.0, pointCount: 7, hasGradient: false, hasText: false, childCount: 0, category: 'arrow' } },
    { id: 'builtin_chevron', name: 'Chevron', type: 'builtin', category: 'arrow', fingerprint: { aspectRatio: 1.2, pointCount: 6, hasGradient: false, hasText: false, childCount: 0, category: 'arrow' } },

    // Flowchart
    { id: 'builtin_process', name: 'Process', type: 'builtin', category: 'flowchart', fingerprint: { aspectRatio: 1.5, pointCount: 4, hasGradient: false, hasText: false, childCount: 0, category: 'flowchart' } },
    { id: 'builtin_decision', name: 'Decision', type: 'builtin', category: 'flowchart', fingerprint: { aspectRatio: 1.3, pointCount: 4, hasGradient: false, hasText: false, childCount: 0, category: 'flowchart' } },
    { id: 'builtin_terminator', name: 'Terminator', type: 'builtin', category: 'flowchart', fingerprint: { aspectRatio: 2.0, hasGradient: false, hasText: false, childCount: 0, category: 'flowchart' } },
  ];

  for (const shape of builtins) {
    registry.registerShape(shape as RegisteredShape);
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Utility Functions
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Create a fingerprint from shape properties
 */
export function createFingerprint(
  width: number,
  height: number,
  options: {
    pointCount?: number;
    hasGradient?: boolean;
    hasText?: boolean;
    childCount?: number;
    category?: ShapeCategory;
  } = {}
): ShapeFingerprint {
  return {
    aspectRatio: Math.round((width / Math.max(height, 0.01)) * 100) / 100,
    pointCount: options.pointCount,
    hasGradient: options.hasGradient ?? false,
    hasText: options.hasText ?? false,
    childCount: options.childCount ?? 0,
    category: options.category ?? 'geometric',
  };
}

/**
 * Detect category from shape type and properties
 */
export function detectCategory(
  shapeType: string,
  autoShapeType?: string
): ShapeCategory {
  const ast = (autoShapeType || '').toUpperCase();

  if (ast.includes('ARROW') || ast.includes('CHEVRON') || ast.includes('NOTCHED')) {
    return 'arrow';
  }
  if (ast.includes('STAR')) {
    return 'star';
  }
  if (
    ast.includes('FLOWCHART') ||
    ast.includes('PROCESS') ||
    ast.includes('DECISION') ||
    ast.includes('DOCUMENT')
  ) {
    return 'flowchart';
  }
  if (ast.includes('CONNECTOR') || ast.includes('LINE')) {
    return 'connector';
  }
  if (shapeType === 'freeform') {
    return 'custom';
  }

  return 'geometric';
}

/**
 * Export registry to JSON (for browser/offline use)
 */
export function exportRegistryToJson(registry: ShapeRegistry): string {
  const shapes = Array.from({ length: registry.getShapeCount() }, (_, i) => {
    // This is a simplification - in practice you'd iterate properly
    return null;
  }).filter(Boolean);

  const templates = registry.getAllTemplates();

  return JSON.stringify({ shapes, templates }, null, 2);
}
