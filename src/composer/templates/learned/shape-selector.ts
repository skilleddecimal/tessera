/**
 * Shape Selector - Tier-based shape selection for learned templates.
 *
 * Selection priority:
 * 1. Tier 3 (Unique) - Exact match from source template
 * 2. Tier 2 (Template-Specific) - Compatible shapes for this template type
 * 3. Tier 1 (Universal) - Generic shapes that work anywhere
 * 4. Fallback - Built-in SHAPE_MAP default
 */

import type {
  ShapeApplicability,
  ShapeTier,
  ShapeSelectionResult,
  ShapeRenderMethod,
  LearnedComponent,
  ComponentRole,
} from './learned-style-types.js';

// ═══════════════════════════════════════════════════════════════════════════════
// Shape Map (mirrors pptx-renderer.ts SHAPE_MAP keys)
// ═══════════════════════════════════════════════════════════════════════════════

export const SHAPE_MAP_KEYS = new Set([
  'RECTANGLE', 'ROUNDED_RECTANGLE', 'OVAL', 'LINE', 'TRIANGLE', 'DIAMOND', 'ARC', 'CHEVRON',
  'FLOWCHART_PROCESS', 'FLOWCHART_DECISION', 'FLOWCHART_TERMINATOR', 'FLOWCHART_IO',
  'ARROW_RIGHT', 'ARROW_LEFT', 'ARROW_UP', 'ARROW_DOWN', 'BENT_ARROW', 'NOTCHED_RIGHT_ARROW',
  'STAR_4', 'STAR_5', 'STAR_6', 'STAR_8', 'STAR_12',
  'CLOUD', 'HEART', 'MOON', 'SUN', 'LIGHTNING', 'TEARDROP', 'FRAME', 'FUNNEL', 'PIE',
  'PENTAGON', 'HEXAGON', 'HEPTAGON', 'OCTAGON', 'TRAPEZOID', 'PARALLELOGRAM',
  'RIBBON', 'BRACE_PAIR', 'BRACKET_PAIR', 'CUBE', 'CAN', 'DONUT',
]);

// ═══════════════════════════════════════════════════════════════════════════════
// Template Default Shapes
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Default shapes for each template type when no learned shapes are available.
 */
export const TEMPLATE_DEFAULT_SHAPES: Record<string, Record<ComponentRole, string>> = {
  funnel: {
    stage_shape: 'TRAPEZOID',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'ARROW_DOWN',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  pyramid: {
    stage_shape: 'TRAPEZOID',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'ARROW_UP',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  process_horizontal: {
    stage_shape: 'CHEVRON',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'ARROW_RIGHT',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  process_vertical: {
    stage_shape: 'ROUNDED_RECTANGLE',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'ARROW_DOWN',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  timeline: {
    stage_shape: 'OVAL',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'LINE',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  cycle_diagram: {
    stage_shape: 'HEXAGON',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'CURVED_RIGHT_ARROW',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  hub_and_spoke: {
    stage_shape: 'OVAL',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'LINE',
    icon: 'OVAL',
    background: 'RECTANGLE',
  },
  flowchart: {
    stage_shape: 'FLOWCHART_PROCESS',
    stage_label: 'TEXT_BOX',
    title: 'TEXT_BOX',
    subtitle: 'TEXT_BOX',
    connector: 'ARROW_DOWN',
    icon: 'FLOWCHART_DECISION',
    background: 'RECTANGLE',
  },
};

// ═══════════════════════════════════════════════════════════════════════════════
// Learned Shapes Cache
// ═══════════════════════════════════════════════════════════════════════════════

interface CachedShape {
  id: string;
  name: string;
  type: string;
  autoShapeType?: string;
  svgPath?: string;
  points?: number[][];
  applicability: ShapeApplicability;
  compatibilityScore: number;
}

// Cache of learned shapes, loaded from API
let learnedShapesCache: Map<string, CachedShape[]> = new Map();
let cacheLoaded = false;

/**
 * Load learned shapes from the API for a specific template type.
 */
export async function loadLearnedShapes(templateType: string): Promise<CachedShape[]> {
  const cacheKey = templateType;

  if (learnedShapesCache.has(cacheKey)) {
    return learnedShapesCache.get(cacheKey)!;
  }

  try {
    // In Node.js/build environment, we might not have fetch
    // This will be called from the API when generating slides
    const apiUrl = process.env.API_URL || 'http://localhost:8000';
    const response = await fetch(`${apiUrl}/api/shapes/compatible/${templateType}?min_compatibility=0.3`);

    if (!response.ok) {
      console.warn(`[ShapeSelector] Failed to load shapes for ${templateType}: ${response.status}`);
      return [];
    }

    const shapes = await response.json() as CachedShape[];
    learnedShapesCache.set(cacheKey, shapes);
    return shapes;
  } catch (error) {
    console.warn(`[ShapeSelector] Error loading shapes for ${templateType}:`, error);
    return [];
  }
}

/**
 * Clear the learned shapes cache.
 */
export function clearShapeCache(): void {
  learnedShapesCache.clear();
  cacheLoaded = false;
}

// ═══════════════════════════════════════════════════════════════════════════════
// Shape Selection Logic
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Calculate compatibility score for a shape with a template type.
 * Mirrors Python's ShapeApplicability.get_compatibility_score()
 */
export function getCompatibilityScore(
  applicability: ShapeApplicability,
  templateType: string
): number {
  if (applicability.disallowedTemplates.includes(templateType)) {
    return 0.0;
  }
  if (applicability.preferredTemplates.includes(templateType)) {
    return 1.0;
  }
  if (applicability.allowedTemplates.length === 0 ||
      applicability.allowedTemplates.includes(templateType)) {
    return 0.8;
  }
  return 0.3; // Not explicitly allowed but not disallowed
}

/**
 * Select the best shape for a template and role using tier-based priority.
 *
 * @param templateType - The template type (funnel, pyramid, etc.)
 * @param role - The component role (stage_shape, connector, etc.)
 * @param shapes - Available shapes with applicability info
 * @returns Shape selection result with render method
 */
export function selectShapeForTemplate(
  templateType: string,
  role: ComponentRole,
  shapes: CachedShape[]
): ShapeSelectionResult {
  // Filter shapes by role (if we have role info) and template compatibility
  const compatibleShapes = shapes
    .filter(s => s.compatibilityScore > 0)
    .sort((a, b) => {
      // Sort by tier (lower is better: 3 > 2 > 1)
      const tierDiff = (b.applicability?.tier || 1) - (a.applicability?.tier || 1);
      if (tierDiff !== 0) return tierDiff;
      // Then by compatibility score
      return b.compatibilityScore - a.compatibilityScore;
    });

  // STEP 1: Check for Tier 3 (Unique) shapes
  const tier3Shapes = compatibleShapes.filter(s => s.applicability?.tier === 3);
  if (tier3Shapes.length > 0) {
    const best = tier3Shapes[0];
    return createSelectionResult(best, 'tier3');
  }

  // STEP 2: Check for Tier 2 (Template-Specific) shapes
  const tier2Shapes = compatibleShapes.filter(s => s.applicability?.tier === 2);
  if (tier2Shapes.length > 0) {
    const best = tier2Shapes[0];
    return createSelectionResult(best, 'tier2');
  }

  // STEP 3: Check for Tier 1 (Universal) shapes
  const tier1Shapes = compatibleShapes.filter(s => s.applicability?.tier === 1);
  if (tier1Shapes.length > 0) {
    const best = tier1Shapes[0];
    return createSelectionResult(best, 'tier1');
  }

  // STEP 4: Fallback to template defaults
  const defaultShapes = TEMPLATE_DEFAULT_SHAPES[templateType];
  const fallbackShape = defaultShapes?.[role] || 'RECTANGLE';

  return {
    method: 'builtin',
    builtinShape: fallbackShape,
    confidence: 0.5,
    source: 'fallback',
  };
}

/**
 * Create a selection result from a cached shape.
 */
function createSelectionResult(
  shape: CachedShape,
  source: 'tier3' | 'tier2' | 'tier1'
): ShapeSelectionResult {
  // Determine render method based on shape properties
  let method: ShapeRenderMethod = 'builtin';
  let builtinShape: string | undefined;
  let svgPath: string | undefined;

  // Check if it's a built-in shape type
  if (shape.autoShapeType && SHAPE_MAP_KEYS.has(shape.autoShapeType)) {
    method = 'builtin';
    builtinShape = shape.autoShapeType;
  }
  // Check if we have SVG path for freeform
  else if (shape.svgPath) {
    method = 'svg';
    svgPath = shape.svgPath;
  }
  // Check if we have polygon points (can convert to SVG)
  else if (shape.points && shape.points.length >= 3) {
    method = 'svg';
    svgPath = pointsToSvgPath(shape.points);
  }
  // Fall back to approximation
  else {
    method = 'builtin';
    builtinShape = approximateShape(shape);
  }

  return {
    method,
    builtinShape,
    svgPath,
    confidence: shape.compatibilityScore,
    source,
  };
}

/**
 * Convert polygon points to SVG path.
 */
export function pointsToSvgPath(points: number[][]): string {
  if (points.length < 3) return '';

  const commands: string[] = [];

  // Normalize points to 0-1 range
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const [x, y] of points) {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
  }

  const width = maxX - minX || 1;
  const height = maxY - minY || 1;

  // Build path
  for (let i = 0; i < points.length; i++) {
    const [x, y] = points[i];
    const nx = (x - minX) / width;
    const ny = (y - minY) / height;

    if (i === 0) {
      commands.push(`M ${nx.toFixed(4)} ${ny.toFixed(4)}`);
    } else {
      commands.push(`L ${nx.toFixed(4)} ${ny.toFixed(4)}`);
    }
  }
  commands.push('Z'); // Close path

  return commands.join(' ');
}

/**
 * Approximate a shape to the nearest SHAPE_MAP entry based on properties.
 */
function approximateShape(shape: CachedShape): string {
  const name = (shape.name || '').toLowerCase();
  const type = (shape.type || '').toLowerCase();

  // Check name for hints
  if (name.includes('chevron')) return 'CHEVRON';
  if (name.includes('arrow')) return 'ARROW_RIGHT';
  if (name.includes('trapezoid') || name.includes('funnel')) return 'TRAPEZOID';
  if (name.includes('diamond')) return 'DIAMOND';
  if (name.includes('hexagon')) return 'HEXAGON';
  if (name.includes('pentagon')) return 'PENTAGON';
  if (name.includes('oval') || name.includes('ellipse')) return 'OVAL';
  if (name.includes('circle')) return 'OVAL';
  if (name.includes('triangle')) return 'TRIANGLE';
  if (name.includes('star')) return 'STAR_5';

  // Check type
  if (type === 'freeform') {
    // Freeform shapes - try to approximate based on point count
    const pointCount = shape.points?.length || 0;
    if (pointCount === 3) return 'TRIANGLE';
    if (pointCount === 4) return 'RECTANGLE';
    if (pointCount === 5) return 'PENTAGON';
    if (pointCount === 6) return 'HEXAGON';
    return 'ROUNDED_RECTANGLE';
  }

  // Default
  return 'ROUNDED_RECTANGLE';
}

// ═══════════════════════════════════════════════════════════════════════════════
// Synchronous Selection (for when shapes are pre-loaded)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Select shape synchronously from pre-loaded shapes.
 * Use this after loadLearnedShapes() has been called.
 */
export function selectShapeSync(
  templateType: string,
  role: ComponentRole
): ShapeSelectionResult {
  const shapes = learnedShapesCache.get(templateType) || [];
  return selectShapeForTemplate(templateType, role, shapes);
}

/**
 * Select shape asynchronously, loading shapes if needed.
 */
export async function selectShape(
  templateType: string,
  role: ComponentRole
): Promise<ShapeSelectionResult> {
  const shapes = await loadLearnedShapes(templateType);
  return selectShapeForTemplate(templateType, role, shapes);
}

// ═══════════════════════════════════════════════════════════════════════════════
// SVG Scaling Utilities
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Scale an SVG path to target dimensions.
 *
 * @param path - Original SVG path (normalized 0-1)
 * @param targetW - Target width in inches
 * @param targetH - Target height in inches
 * @returns Scaled SVG path
 */
export function scaleSvgPath(
  path: string,
  targetW: number,
  targetH: number
): string {
  // Convert inches to points (96 DPI for SVG)
  const pxW = targetW * 96;
  const pxH = targetH * 96;

  // Parse and scale path commands
  return path.replace(
    /([ML])\s*([\d.]+)\s+([\d.]+)/g,
    (_match, cmd, x, y) => {
      const scaledX = parseFloat(x) * pxW;
      const scaledY = parseFloat(y) * pxH;
      return `${cmd} ${scaledX.toFixed(2)} ${scaledY.toFixed(2)}`;
    }
  );
}

/**
 * Generate complete SVG element for a freeform shape.
 */
export function generateShapeSvg(
  svgPath: string,
  width: number,
  height: number,
  fillColor: string,
  strokeColor?: string,
  strokeWidth?: number
): string {
  const pxW = width * 96;
  const pxH = height * 96;
  const scaledPath = scaleSvgPath(svgPath, width, height);

  const stroke = strokeColor
    ? `stroke="#${strokeColor}" stroke-width="${strokeWidth || 1}"`
    : 'stroke="none"';

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${pxW}" height="${pxH}" viewBox="0 0 ${pxW} ${pxH}">
  <path d="${scaledPath}" fill="#${fillColor}" ${stroke}/>
</svg>`;
}

/**
 * Convert SVG to base64 data URL for embedding in PPTX.
 */
export function svgToDataUrl(svg: string): string {
  const base64 = Buffer.from(svg).toString('base64');
  return `data:image/svg+xml;base64,${base64}`;
}
