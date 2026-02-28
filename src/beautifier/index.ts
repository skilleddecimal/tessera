/**
 * Beautification Engine
 *
 * Main pipeline that applies context-aware visual polish to slide elements.
 * Runs in three phases: base rules, semantic rules, group consistency.
 */

import type { SlideElement, PresentationMetadata, SlideDefinition } from '../types/index.js';
import { getBackgroundColor } from '../types/slide.js';
import {
  enforceMargins,
  enforceMinGaps,
  snapToGrid,
  checkTextContrast,
  checkIconContrast,
  detectOverflow,
  applyDensity,
  enforceTextAlignment,
  enforceGroupAlignment,
} from './base-rules.js';
import {
  applySemanticRules,
  applyEmphasis,
} from './semantic-rules.js';
import {
  enforceGroupConsistency,
  enforceRowConsistency,
  enforceColumnConsistency,
  enforceVisualBalance,
} from './group-consistency.js';
import {
  applyVisualPolish,
  generateBackgroundElements,
  polishPresentation,
  type VisualPolishOptions,
} from './visual-polish.js';

// Re-export utilities
export * from './contrast.js';
export * from './base-rules.js';
export * from './semantic-rules.js';
export * from './group-consistency.js';
export * from './visual-polish.js';

/**
 * Beautification options
 */
export interface BeautifyOptions {
  /** Minimum margin from slide edges */
  minMargin?: number;
  /** Content density */
  density?: 'compact' | 'comfortable' | 'spacious';
  /** Grid size for snapping */
  gridSize?: number;
  /** Whether to enforce group consistency */
  enforceGroups?: boolean;
  /** Whether to enforce row/column consistency */
  enforceAlignment?: boolean;
  /** Whether to check and fix contrast */
  fixContrast?: boolean;
  /** Whether to fix overflow */
  fixOverflow?: boolean;
  /** Visual polish options */
  visualPolish?: VisualPolishOptions;
  /** Whether to apply visual polish (default: true) */
  applyPolish?: boolean;
}

const DEFAULT_OPTIONS: BeautifyOptions = {
  minMargin: 0.4,
  density: 'comfortable',
  gridSize: 0.1,
  enforceGroups: true,
  enforceAlignment: true,
  fixContrast: true,
  fixOverflow: true,
  applyPolish: true,
};

/**
 * Beautify a single slide's elements
 */
export function beautifySlide(
  elements: SlideElement[],
  metadata: PresentationMetadata,
  slideBackground: string,
  options: BeautifyOptions = {}
): SlideElement[] {
  const opts = { ...DEFAULT_OPTIONS, ...options };

  let result = [...elements];

  // ============================================
  // Phase 1: Base Rules
  // ============================================

  // Enforce margins
  result = enforceMargins(result, opts.minMargin);

  // Enforce minimum gaps
  result = enforceMinGaps(result, opts.density || 'comfortable');

  // Snap to grid
  result = snapToGrid(result, opts.gridSize);

  // Enforce text alignment based on position and role
  result = enforceTextAlignment(result);

  // Enforce group axis alignment
  result = enforceGroupAlignment(result, 0.05);

  // Apply density adjustments
  if (opts.density && opts.density !== 'comfortable') {
    result = applyDensity(result, opts.density);
  }

  // Check and fix text contrast
  if (opts.fixContrast) {
    result = checkTextContrast(result, metadata.palette, slideBackground);
    result = checkIconContrast(result, slideBackground);
  }

  // Detect and fix overflow
  if (opts.fixOverflow) {
    result = detectOverflow(result);
  }

  // ============================================
  // Phase 2: Semantic Rules
  // ============================================

  // Apply role-based styling
  result = applySemanticRules(
    result,
    metadata.palette,
    metadata.brand_tokens?.mood || 'professional_dark'
  );

  // Apply emphasis to flagged elements
  result = applyEmphasis(result, metadata.palette);

  // ============================================
  // Phase 3: Group Consistency
  // ============================================

  if (opts.enforceGroups) {
    result = enforceGroupConsistency(result);
  }

  if (opts.enforceAlignment) {
    result = enforceRowConsistency(result);
    result = enforceColumnConsistency(result);
  }

  // Check visual balance (doesn't modify, just validates)
  result = enforceVisualBalance(result);

  return result;
}

/**
 * Beautify a single slide's elements with visual polish
 * (Used when slide index is available)
 */
export function beautifySlideWithPolish(
  elements: SlideElement[],
  metadata: PresentationMetadata,
  slideBackground: string,
  slideIndex: number,
  totalSlides: number,
  options: BeautifyOptions = {}
): SlideElement[] {
  const opts = { ...DEFAULT_OPTIONS, ...options };

  // First apply standard beautification
  let result = beautifySlide(elements, metadata, slideBackground, options);

  // ============================================
  // Phase 4: Visual Polish
  // ============================================

  if (opts.applyPolish !== false) {
    // Generate background polish elements
    const bgElements = generateBackgroundElements(
      slideIndex,
      totalSlides,
      metadata,
      slideBackground,
      opts.visualPolish
    );

    // Apply visual polish to elements (shadows, glass, etc.)
    result = applyVisualPolish(
      result,
      metadata,
      slideBackground,
      slideIndex,
      opts.visualPolish
    );

    // Insert background elements at the start (render behind)
    result = [...bgElements, ...result];
  }

  return result;
}

/**
 * Beautify all slides in a presentation
 */
export function beautify(
  slides: SlideDefinition[],
  metadata: PresentationMetadata,
  options: BeautifyOptions = {}
): SlideDefinition[] {
  const totalSlides = slides.length;

  return slides.map((slide, index) => ({
    ...slide,
    elements: beautifySlideWithPolish(
      slide.elements,
      metadata,
      getBackgroundColor(slide.background),
      index,
      totalSlides,
      options
    ),
  }));
}

/**
 * Quick beautify for a single element (useful for real-time editing)
 */
export function beautifyElement(
  element: SlideElement,
  metadata: PresentationMetadata,
  slideBackground: string
): SlideElement {
  const [result] = beautifySlide([element], metadata, slideBackground, {
    enforceGroups: false,
    enforceAlignment: false,
  });
  return result;
}

/**
 * Validate a slide without modifying it
 * Returns a list of issues found
 */
export interface BeautifyIssue {
  type: 'margin' | 'gap' | 'contrast' | 'overflow' | 'balance' | 'consistency';
  severity: 'warning' | 'error';
  elementId?: string;
  message: string;
}

export function validateSlide(
  elements: SlideElement[],
  metadata: PresentationMetadata,
  slideBackground: string
): BeautifyIssue[] {
  const issues: BeautifyIssue[] = [];

  // Check margins
  for (const el of elements) {
    if (el.semantic?.role === 'decorative') continue;

    if (el.x < 0.4) {
      issues.push({
        type: 'margin',
        severity: 'warning',
        elementId: el.id,
        message: `Element extends too close to left edge (x=${el.x.toFixed(2)})`,
      });
    }

    if (el.x + el.w > 9.6) {
      issues.push({
        type: 'margin',
        severity: 'warning',
        elementId: el.id,
        message: `Element extends too close to right edge`,
      });
    }
  }

  // Check contrast
  for (const el of elements) {
    if (el.type === 'text' && el.color) {
      const { contrastRatio: cr } = require('./contrast.js');
      const ratio = cr(el.color, slideBackground);
      if (ratio < 4.5) {
        issues.push({
          type: 'contrast',
          severity: 'error',
          elementId: el.id,
          message: `Low contrast ratio: ${ratio.toFixed(2)} (minimum 4.5)`,
        });
      }
    }
  }

  // Check for overlaps
  for (let i = 0; i < elements.length; i++) {
    for (let j = i + 1; j < elements.length; j++) {
      const a = elements[i];
      const b = elements[j];

      // Skip decorative elements
      if (a.semantic?.role === 'decorative' || b.semantic?.role === 'decorative') continue;

      // Check bounding box overlap
      const overlaps = !(
        a.x + a.w <= b.x ||
        b.x + b.w <= a.x ||
        a.y + a.h <= b.y ||
        b.y + b.h <= a.y
      );

      if (overlaps) {
        issues.push({
          type: 'consistency',
          severity: 'error',
          message: `Elements ${a.id} and ${b.id} overlap`,
        });
      }
    }
  }

  return issues;
}
