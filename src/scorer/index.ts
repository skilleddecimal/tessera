/**
 * Quality Scoring Engine
 *
 * Evaluates slide definitions for visual defects and quality issues.
 * Score starts at 100, deducted per defect.
 */

import type { SlideElement, SlideDefinition, PresentationMetadata, ColorPalette } from '../types/index.js';
import { getBackgroundColor } from '../types/slide.js';
import { detectOverlaps, OverlapDefect } from './overlap-detector.js';
import { detectOverflow, OverflowDefect } from './overflow-detector.js';
import { scoreBalance, BalanceDefect } from './balance-scorer.js';
import { autoFix, AutoFixResult } from './auto-fix.js';
import { contrastRatio } from '../beautifier/contrast.js';
import { SLIDE } from '../design-system/spacing.js';

// Re-export components
export * from './overlap-detector.js';
export * from './overflow-detector.js';
export * from './balance-scorer.js';
export * from './auto-fix.js';

/**
 * Defect severity weights
 */
const SEVERITY_WEIGHTS = {
  critical: 20,
  high: 10,
  medium: 5,
  low: 2,
};

/**
 * All possible defect types
 */
export type Defect = OverlapDefect | OverflowDefect | BalanceDefect | ContrastDefect | MarginDefect | SpacingDefect | ElementCountDefect | AlignmentDefect;

export interface ContrastDefect {
  type: 'low_contrast';
  severity: 'high';
  elementId: string;
  ratio: number;
  message: string;
}

export interface MarginDefect {
  type: 'margin_violation';
  severity: 'medium';
  elementId: string;
  edge: 'left' | 'right' | 'top' | 'bottom';
  distance: number;
  message: string;
}

export interface SpacingDefect {
  type: 'uneven_spacing';
  severity: 'medium';
  groupId: string;
  variance: number;
  message: string;
}

export interface ElementCountDefect {
  type: 'too_many_elements';
  severity: 'medium';
  count: number;
  message: string;
}

export interface AlignmentDefect {
  type: 'misalignment';
  severity: 'low';
  groupId: string;
  axis: 'x' | 'y';
  variance: number;
  message: string;
}

/**
 * Quality score result
 */
export interface QualityScore {
  /** Final score (0-100) */
  score: number;
  /** List of detected defects */
  defects: Defect[];
  /** Whether the slide passes minimum quality threshold */
  pass: boolean;
  /** Breakdown by defect type */
  breakdown: {
    critical: number;
    high: number;
    medium: number;
    low: number;
  };
}

/**
 * Score a single slide
 */
export function scoreSlide(
  elements: SlideElement[],
  palette: ColorPalette,
  slideBackground: string
): QualityScore {
  const defects: Defect[] = [];

  // Detect overlaps (critical)
  const overlaps = detectOverlaps(elements);
  defects.push(...overlaps);

  // Detect overflow (critical)
  const overflows = detectOverflow(elements);
  defects.push(...overflows);

  // Detect contrast issues (high)
  const contrastDefects = detectContrastIssues(elements, slideBackground);
  defects.push(...contrastDefects);

  // Detect margin violations (medium)
  const marginDefects = detectMarginViolations(elements);
  defects.push(...marginDefects);

  // Detect uneven spacing (medium)
  const spacingDefects = detectUnevenSpacing(elements);
  defects.push(...spacingDefects);

  // Detect too many elements (medium)
  if (elements.length > 15) {
    defects.push({
      type: 'too_many_elements',
      severity: 'medium',
      count: elements.length,
      message: `Slide has ${elements.length} elements (recommended max: 15)`,
    });
  }

  // Score balance (low)
  const balanceDefects = scoreBalance(elements);
  defects.push(...balanceDefects);

  // Detect alignment issues (low)
  const alignmentDefects = detectAlignmentIssues(elements);
  defects.push(...alignmentDefects);

  // Calculate final score
  let score = 100;
  const breakdown = { critical: 0, high: 0, medium: 0, low: 0 };

  for (const defect of defects) {
    const weight = SEVERITY_WEIGHTS[defect.severity];
    score -= weight;
    breakdown[defect.severity]++;
  }

  score = Math.max(0, score);

  return {
    score,
    defects,
    pass: score >= 70,
    breakdown,
  };
}

/**
 * Detect contrast issues in text elements
 */
function detectContrastIssues(
  elements: SlideElement[],
  slideBackground: string
): ContrastDefect[] {
  const defects: ContrastDefect[] = [];

  for (const el of elements) {
    if (el.type !== 'text' || !el.color) continue;

    // Find background color
    const bgColor = findBackgroundColor(el, elements, slideBackground);
    const ratio = contrastRatio(el.color, bgColor);

    // Check if large text
    const isLargeText = (el.fontSize || 16) >= 18;
    const minRatio = isLargeText ? 3.0 : 4.5;

    if (ratio < minRatio) {
      defects.push({
        type: 'low_contrast',
        severity: 'high',
        elementId: el.id,
        ratio,
        message: `Text ${el.id} has low contrast: ${ratio.toFixed(2)} (min: ${minRatio})`,
      });
    }
  }

  return defects;
}

/**
 * Find the background color for an element
 */
function findBackgroundColor(
  element: SlideElement,
  allElements: SlideElement[],
  slideBackground: string
): string {
  for (const other of allElements) {
    if (other.id === element.id) continue;
    if (other.type !== 'shape' && other.type !== 'node') continue;

    const isInside =
      element.x >= other.x &&
      element.y >= other.y &&
      element.x + element.w <= other.x + other.w &&
      element.y + element.h <= other.y + other.h;

    if (isInside && other.fill) {
      return other.fill;
    }
  }

  return slideBackground;
}

/**
 * Detect margin violations
 */
function detectMarginViolations(elements: SlideElement[]): MarginDefect[] {
  const defects: MarginDefect[] = [];
  const minMargin = 0.4;

  for (const el of elements) {
    // Skip decorative elements
    if (el.semantic?.role === 'decorative' || el.semantic?.role === 'background_shape') {
      continue;
    }

    if (el.x < minMargin) {
      defects.push({
        type: 'margin_violation',
        severity: 'medium',
        elementId: el.id,
        edge: 'left',
        distance: el.x,
        message: `Element ${el.id} too close to left edge (${el.x.toFixed(2)}" < ${minMargin}")`,
      });
    }

    if (el.x + el.w > SLIDE.WIDTH - minMargin) {
      defects.push({
        type: 'margin_violation',
        severity: 'medium',
        elementId: el.id,
        edge: 'right',
        distance: SLIDE.WIDTH - (el.x + el.w),
        message: `Element ${el.id} too close to right edge`,
      });
    }

    if (el.y < minMargin) {
      defects.push({
        type: 'margin_violation',
        severity: 'medium',
        elementId: el.id,
        edge: 'top',
        distance: el.y,
        message: `Element ${el.id} too close to top edge (${el.y.toFixed(2)}" < ${minMargin}")`,
      });
    }

    if (el.y + el.h > SLIDE.HEIGHT - minMargin) {
      defects.push({
        type: 'margin_violation',
        severity: 'medium',
        elementId: el.id,
        edge: 'bottom',
        distance: SLIDE.HEIGHT - (el.y + el.h),
        message: `Element ${el.id} too close to bottom edge`,
      });
    }
  }

  return defects;
}

/**
 * Detect uneven spacing in element groups
 */
function detectUnevenSpacing(elements: SlideElement[]): SpacingDefect[] {
  const defects: SpacingDefect[] = [];

  // Group by alignment group
  const groups = new Map<string, SlideElement[]>();

  for (const el of elements) {
    const groupId = el.spatial?.alignment_group || el.semantic?.group_id;
    if (groupId) {
      if (!groups.has(groupId)) {
        groups.set(groupId, []);
      }
      groups.get(groupId)!.push(el);
    }
  }

  for (const [groupId, groupElements] of groups) {
    if (groupElements.length < 3) continue;

    // Check horizontal spacing
    const sortedByX = [...groupElements].sort((a, b) => a.x - b.x);
    const xGaps: number[] = [];

    for (let i = 1; i < sortedByX.length; i++) {
      const gap = sortedByX[i].x - (sortedByX[i - 1].x + sortedByX[i - 1].w);
      xGaps.push(gap);
    }

    if (xGaps.length > 0) {
      const avgXGap = xGaps.reduce((a, b) => a + b, 0) / xGaps.length;
      const xVariance = xGaps.reduce((sum, g) => sum + Math.pow(g - avgXGap, 2), 0) / xGaps.length;

      if (xVariance > 0.15) {
        defects.push({
          type: 'uneven_spacing',
          severity: 'medium',
          groupId,
          variance: xVariance,
          message: `Uneven horizontal spacing in group "${groupId}" (variance: ${xVariance.toFixed(3)})`,
        });
      }
    }
  }

  return defects;
}

/**
 * Detect alignment issues in element groups
 */
function detectAlignmentIssues(elements: SlideElement[]): AlignmentDefect[] {
  const defects: AlignmentDefect[] = [];
  const ALIGNMENT_TOLERANCE = 0.05;

  // Group by alignment group or semantic group
  const groups = new Map<string, SlideElement[]>();

  for (const el of elements) {
    const groupId = el.spatial?.alignment_group || el.semantic?.group_id;
    if (groupId) {
      if (!groups.has(groupId)) {
        groups.set(groupId, []);
      }
      groups.get(groupId)!.push(el);
    }
  }

  for (const [groupId, groupElements] of groups) {
    if (groupElements.length < 2) continue;

    // Check Y alignment for horizontal groups
    const yValues = groupElements.map(el => el.y);
    const xValues = groupElements.map(el => el.x);
    const yRange = Math.max(...yValues) - Math.min(...yValues);
    const xRange = Math.max(...xValues) - Math.min(...xValues);

    // Determine if this is a horizontal group (small Y range, large X range)
    const isHorizontalGroup = yRange < xRange;

    if (isHorizontalGroup && yRange > ALIGNMENT_TOLERANCE && yRange < 1.0) {
      // Elements are roughly aligned but not precisely
      defects.push({
        type: 'misalignment',
        severity: 'low',
        groupId,
        axis: 'y',
        variance: yRange,
        message: `Elements in group "${groupId}" have Y misalignment: ${yRange.toFixed(3)}" variance`,
      });
    }

    // Check X alignment for vertical groups
    if (!isHorizontalGroup && xRange > ALIGNMENT_TOLERANCE && xRange < 0.5) {
      defects.push({
        type: 'misalignment',
        severity: 'low',
        groupId,
        axis: 'x',
        variance: xRange,
        message: `Elements in group "${groupId}" have X misalignment: ${xRange.toFixed(3)}" variance`,
      });
    }
  }

  return defects;
}

/**
 * Score an entire presentation
 */
export function scorePresentation(
  slides: SlideDefinition[],
  metadata: PresentationMetadata
): {
  overallScore: number;
  slideScores: QualityScore[];
  pass: boolean;
} {
  const slideScores: QualityScore[] = [];

  for (const slide of slides) {
    const score = scoreSlide(slide.elements, metadata.palette, getBackgroundColor(slide.background));
    slideScores.push(score);
  }

  // Overall score is average of slide scores
  const overallScore = slideScores.reduce((sum, s) => sum + s.score, 0) / slideScores.length;

  return {
    overallScore,
    slideScores,
    pass: overallScore >= 70,
  };
}

/**
 * Score and auto-fix a slide
 */
export function scoreAndFix(
  elements: SlideElement[],
  palette: ColorPalette,
  slideBackground: string
): {
  originalScore: QualityScore;
  fixedElements: SlideElement[];
  fixedScore: QualityScore;
  fixesApplied: string[];
} {
  // Score original
  const originalScore = scoreSlide(elements, palette, slideBackground);

  // If passing, no fix needed
  if (originalScore.pass) {
    return {
      originalScore,
      fixedElements: elements,
      fixedScore: originalScore,
      fixesApplied: [],
    };
  }

  // Apply auto-fix
  const fixResult = autoFix(elements, palette, slideBackground);

  // Re-score
  const fixedScore = scoreSlide(fixResult.elements, palette, slideBackground);

  return {
    originalScore,
    fixedElements: fixResult.elements,
    fixedScore,
    fixesApplied: fixResult.fixesApplied,
  };
}
