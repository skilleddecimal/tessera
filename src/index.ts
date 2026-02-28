/**
 * InfographAI - Main Pipeline Orchestrator
 *
 * Generates structurally intelligent, editable corporate infographics
 * and presentations from natural language prompts.
 */

import { analyzeNarrative, type AnalyzeOptions } from './narrator/index.js';
import { selectLayout } from './layout-selector/index.js';
import { composeSlide } from './composer/index.js';
import { renderPptx, clearIconCache } from './renderer/index.js';
import { beautify } from './beautifier/index.js';
import { scorePresentation, scoreAndFix, type Defect } from './scorer/index.js';
import type {
  NarrativePlan,
  PresentationDefinition,
  SlideDefinition,
} from './types/index.js';
import { getBackgroundColor } from './types/slide.js';
import { getBrandService } from './api/services/brand.js';
import type { BrandCustomization } from './api/types.js';
import {
  getSubtheme,
  subthemeToPalette,
  subthemeToBrandTokens,
  subthemeToFonts,
} from './design-system/subthemes/index.js';

/**
 * Options for generating a presentation.
 */
export interface GenerateOptions extends AnalyzeOptions {
  /** Output file path (default: 'output.pptx') */
  outputPath?: string;
  /** Skip Claude API call if plan is provided */
  plan?: NarrativePlan;
  /** Return the plan without rendering */
  planOnly?: boolean;
  /** Brand customization to apply */
  brandCustomization?: BrandCustomization;
}

/**
 * Result of generation.
 */
export interface GenerateResult {
  /** Path to generated file */
  outputPath: string;
  /** The narrative plan used */
  plan: NarrativePlan;
  /** The full presentation definition */
  definition: PresentationDefinition;
  /** Number of slides generated */
  slideCount: number;
  /** Quality score (0-100) */
  qualityScore: number;
  /** Whether quality threshold (70) was met */
  qualityPass: boolean;
  /** Number of auto-fix iterations performed */
  fixIterations: number;
  /** Defects that could not be auto-fixed */
  unfixedDefects: Defect[];
}

/**
 * Generate a presentation from a text prompt.
 *
 * Pipeline stages:
 * 1. Narrative Analysis (Claude API) → NarrativePlan
 * 2. Layout Selection (rule-based) → archetype per slide
 * 3. Element Composition → SlideElement[]
 * 4. Rendering → .pptx file
 *
 * @param prompt - User's description of the presentation
 * @param options - Generation options
 * @returns Generation result with path and metadata
 */
export async function generate(
  prompt: string,
  options?: GenerateOptions
): Promise<GenerateResult> {
  const outputPath = options?.outputPath || 'output.pptx';

  // Stage 1: Narrative Analysis
  let plan: NarrativePlan;

  if (options?.plan) {
    // Use provided plan
    plan = options.plan;
  } else {
    // Call Claude API
    plan = await analyzeNarrative(prompt, options);
  }

  // Stage 1.5: Apply Brand Customization (if provided)
  if (options?.brandCustomization) {
    const brandService = getBrandService();
    plan.metadata = brandService.applyToMetadata(plan.metadata, options.brandCustomization);
  }

  // Stage 1.6: Sync subtheme into metadata palette/fonts/tokens
  // This ensures templates and renderer use subtheme colors instead of legacy palette
  const subthemeId = plan.metadata.brand_tokens?.subtheme;
  if (subthemeId) {
    const subtheme = getSubtheme(subthemeId);
    if (subtheme) {
      // Sync palette (subtheme palette → legacy palette format)
      const synced = subthemeToPalette(subtheme);
      plan.metadata.palette = { ...plan.metadata.palette, ...synced };

      // Sync brand tokens so renderer/beautifier use subtheme values
      const syncedTokens = subthemeToBrandTokens(subtheme);
      plan.metadata.brand_tokens = {
        ...plan.metadata.brand_tokens,
        ...syncedTokens,
        subtheme: subthemeId, // preserve the subtheme ID
      };

      // Sync fonts
      const syncedFonts = subthemeToFonts(subtheme);
      plan.metadata.fonts = { ...plan.metadata.fonts, ...syncedFonts };

      // Sync hero gradient if subtheme defines one
      if (subtheme.gradients.hero) {
        plan.metadata.hero_gradient = {
          type: subtheme.gradients.hero.type === 'horizontal' ? 'horizontal' :
                subtheme.gradients.hero.type === 'vertical' ? 'vertical' : 'diagonal',
          from: subtheme.gradients.hero.from,
          to: subtheme.gradients.hero.to,
        };
      }
    }
  }

  // Stage 2: Layout Selection (fill in any missing layouts)
  for (const slide of plan.slides) {
    if (!slide.layout) {
      slide.layout = selectLayout(slide);
    }
  }

  // If planOnly, return early
  if (options?.planOnly) {
    return {
      outputPath,
      plan,
      definition: {
        metadata: plan.metadata,
        slides: [],
      },
      slideCount: plan.slides.length,
      qualityScore: 100,
      qualityPass: true,
      fixIterations: 0,
      unfixedDefects: [],
    };
  }

  // Stage 3: Element Composition
  const slides: SlideDefinition[] = plan.slides.map((slide, index) => {
    // Determine background color
    // Title and closing slides use primary (dark) or gradient if available
    // Content slides use background (can be light or dark)
    const isBookendSlide =
      index === 0 ||
      index === plan.slides.length - 1 ||
      slide.role === 'title' ||
      slide.role === 'closing' ||
      slide.role === 'cta';

    // Use gradient for bookend slides if available
    let background: string | import('./types/slide.js').GradientBackground;

    if (isBookendSlide && plan.metadata.hero_gradient) {
      const g = plan.metadata.hero_gradient;
      background = {
        type: 'gradient',
        gradient: {
          type: 'linear',
          direction: g.type === 'diagonal' ? 'diagonal' : (g.type === 'horizontal' ? 'right' : 'down'),
          stops: [
            { color: g.from, position: 0 },
            { color: g.to, position: 100 },
          ],
        },
      };
    } else {
      background = isBookendSlide
        ? plan.metadata.palette.primary
        : plan.metadata.palette.background;
    }

    // Compose elements
    const elements = composeSlide(slide, plan.metadata);

    return {
      index,
      background,
      elements,
    };
  });

  // Stage 3.5: Beautification
  const beautifiedSlides = beautify(slides, plan.metadata, {
    density: plan.metadata.brand_tokens?.density || 'comfortable',
    enforceGroups: true,
    enforceAlignment: true,
    fixContrast: true,
    fixOverflow: true,
  });

  // Stage 3.6: Quality Control Loop
  const MAX_FIX_ITERATIONS = 3;
  let currentSlides = beautifiedSlides;
  let qualityResult = scorePresentation(currentSlides, plan.metadata);
  let fixIterations = 0;

  while (!qualityResult.pass && fixIterations < MAX_FIX_ITERATIONS) {
    fixIterations++;

    // Apply auto-fix to each failing slide
    currentSlides = currentSlides.map((slide, index) => {
      const slideScore = qualityResult.slideScores[index];
      if (slideScore.pass) return slide;

      const fixResult = scoreAndFix(
        slide.elements,
        plan.metadata.palette,
        getBackgroundColor(slide.background)
      );

      return {
        ...slide,
        elements: fixResult.fixedElements,
      };
    });

    // Re-score after fixes
    qualityResult = scorePresentation(currentSlides, plan.metadata);
  }

  // Collect unfixed defects
  const unfixedDefects: Defect[] = qualityResult.slideScores
    .flatMap(s => s.defects);

  // Build presentation definition with quality-controlled slides
  const definition: PresentationDefinition = {
    metadata: plan.metadata,
    slides: currentSlides,
  };

  // Stage 4: Rendering
  await renderPptx(definition, outputPath);

  // Clean up icon cache
  clearIconCache();

  return {
    outputPath,
    plan,
    definition,
    slideCount: currentSlides.length,
    qualityScore: qualityResult.overallScore,
    qualityPass: qualityResult.pass,
    fixIterations,
    unfixedDefects,
  };
}

/**
 * Generate a presentation from an existing narrative plan.
 * Skips the Claude API call.
 *
 * @param plan - Pre-built narrative plan
 * @param outputPath - Output file path
 * @returns Generation result
 */
export async function generateFromPlan(
  plan: NarrativePlan,
  outputPath: string = 'output.pptx'
): Promise<GenerateResult> {
  return generate('', { plan, outputPath });
}

/**
 * Analyze a prompt without generating a presentation.
 * Useful for previewing the narrative plan.
 *
 * @param prompt - User's description
 * @param options - Analysis options
 * @returns The narrative plan
 */
export async function analyze(
  prompt: string,
  options?: AnalyzeOptions
): Promise<NarrativePlan> {
  return analyzeNarrative(prompt, options);
}

// Re-export types and utilities
export * from './types/index.js';
export { analyzeNarrative, NarratorError, ParseError } from './narrator/index.js';
export { selectLayout, extractFeatures } from './layout-selector/index.js';
export { composeSlide, ComposerError } from './composer/index.js';
export { renderPptx, renderPdf, renderSvg, RenderError } from './renderer/index.js';
export { PALETTES, getPalette } from './design-system/palettes.js';
export { TYPE_SCALE, FONT_PAIRINGS } from './design-system/typography.js';
export { SLIDE, GAP } from './design-system/spacing.js';
export { MOOD_PRESETS, DEFAULT_BRAND_TOKENS } from './design-system/brand-tokens.js';

// Beautification and quality scoring
export { beautify, beautifySlide } from './beautifier/index.js';
export { scoreSlide, scorePresentation, scoreAndFix } from './scorer/index.js';

// Graph engine extensions
export {
  routeEdges,
  needsDecomposition,
  decomposeGraph,
  estimateSlideCount,
} from './graph-engine/index.js';

// A/B Testing framework
export {
  createExperiment,
  assignVariant,
  createResult,
  ABTestingStore,
  getDefaultStore,
  createFromPreset,
  DEFAULT_PROMPTS,
} from './ab-testing/index.js';
