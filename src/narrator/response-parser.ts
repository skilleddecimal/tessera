import type {
  NarrativePlan,
  SlideNarrative,
  LayoutArchetype,
  NarrativeRole,
  ColorPalette,
  FontPairing,
  BrandTokens,
  PresentationMetadata,
} from '../types/index.js';
import { PALETTES } from '../design-system/palettes.js';
import { FONT_PAIRINGS } from '../design-system/typography.js';
import { DEFAULT_BRAND_TOKENS } from '../design-system/brand-tokens.js';

/**
 * Error thrown when parsing fails.
 */
export class ParseError extends Error {
  constructor(message: string, public readonly raw?: string) {
    super(message);
    this.name = 'ParseError';
  }
}

/**
 * Valid layout archetypes for validation.
 */
const VALID_LAYOUTS: Set<LayoutArchetype> = new Set([
  'title_slide', 'closing_slide',
  'two_column', 'stat_callout_single',
  'stat_callout_triple', 'stat_callout_quad',
  'icon_grid_2x2', 'icon_grid_2x3',
  'card_stack', 'card_row',
  'process_flow_horizontal', 'process_flow_vertical',
  'comparison_split', 'quote_slide',
  'timeline', 'diagram_full',
  'diagram_with_context', 'hub_and_spoke',
  'pyramid', 'data_table',
]);

/**
 * Valid narrative roles for validation.
 */
const VALID_ROLES: Set<NarrativeRole> = new Set([
  'title', 'problem_statement', 'solution',
  'evidence', 'mechanism', 'comparison',
  'timeline', 'architecture', 'cta', 'closing',
  'features', 'team', 'pricing', 'roadmap',
]);

/**
 * Map common role variants/synonyms to valid roles.
 * Claude may use slightly different terminology.
 */
const ROLE_ALIASES: Record<string, NarrativeRole> = {
  // Title variants
  'opening': 'title',
  'intro': 'title',
  'introduction': 'title',
  'cover': 'title',
  'opener': 'title',
  // Closing variants
  'end': 'closing',
  'finale': 'closing',
  'conclusion': 'closing',
  'summary': 'closing',
  'wrap_up': 'closing',
  'wrapup': 'closing',
  // CTA variants
  'call_to_action': 'cta',
  'action': 'cta',
  'next_steps': 'cta',
  // Evidence variants
  'data': 'evidence',
  'stats': 'evidence',
  'statistics': 'evidence',
  'metrics': 'evidence',
  'proof': 'evidence',
  // Solution variants
  'benefits': 'solution',
  'value': 'solution',
  'value_proposition': 'solution',
  // Problem variants
  'problem': 'problem_statement',
  'challenge': 'problem_statement',
  'pain_point': 'problem_statement',
  // Features variants
  'capabilities': 'features',
  'feature': 'features',
  // Content (generic - map to solution)
  'content': 'solution',
  'body': 'solution',
  'main': 'solution',
  // Educational/awareness contexts
  'awareness': 'solution',
  'education': 'solution',
  'training': 'solution',
  'learning': 'solution',
  'information': 'solution',
  'overview': 'solution',
  'details': 'solution',
  'explanation': 'mechanism',
  'how_it_works': 'mechanism',
  // Threat/risk contexts (for cybersecurity)
  'threats': 'problem_statement',
  'risks': 'problem_statement',
  'vulnerabilities': 'problem_statement',
  // Best practices
  'best_practices': 'solution',
  'recommendations': 'solution',
  'tips': 'solution',
  'guidelines': 'solution',
  // Business/sales contexts
  'implementation': 'mechanism',
  'deployment': 'mechanism',
  'integration': 'mechanism',
  'process': 'mechanism',
  'workflow': 'mechanism',
  'use_case': 'evidence',
  'use_cases': 'evidence',
  'case_study': 'evidence',
  'testimonial': 'evidence',
  'testimonials': 'evidence',
  'social_proof': 'evidence',
  'results': 'evidence',
  'outcomes': 'evidence',
  'success': 'evidence',
  'success_stories': 'evidence',
  'roi': 'evidence',
  'demo': 'mechanism',
  'demonstration': 'mechanism',
  'product': 'features',
  'offering': 'features',
  'services': 'features',
  'differentiators': 'comparison',
  'competitive_advantage': 'comparison',
  'why_us': 'solution',
  'about': 'solution',
  'about_us': 'team',
  'contact': 'cta',
  'get_started': 'cta',
  // Marketing contexts
  'value_prop': 'solution',
  'pitch': 'solution',
  'hook': 'title',
  'headline': 'title',
  'tagline': 'title',
  'promise': 'solution',
  'offer': 'solution',
  'guarantee': 'evidence',
  'objections': 'comparison',
  'faq': 'solution',
  'q_and_a': 'solution',
  // Company/organizational contexts
  'mission_statement': 'title',
  'mission': 'title',
  'company_mission': 'title',
  'company_overview': 'title',
  'company_intro': 'title',
  'about_company': 'title',
  'vision': 'title',
  'vision_statement': 'title',
  'values': 'solution',
  'culture': 'solution',
  'history': 'timeline',
  'milestones': 'timeline',
  'achievements': 'evidence',
  'structure': 'architecture',
  'organization': 'architecture',
  'leadership': 'team',
  'team_intro': 'team',
  'partners': 'team',
  'clients': 'evidence',
  'customers': 'evidence',
  'portfolio': 'features',
  'products': 'features',
  'services_overview': 'features',
  'roadmap_future': 'roadmap',
  'future': 'roadmap',
  'next_steps_internal': 'roadmap',
};

/**
 * Normalize a role string to a valid NarrativeRole.
 */
function normalizeRole(role: string): NarrativeRole | null {
  const normalized = role.toLowerCase().trim();

  // Check if it's already a valid role
  if (VALID_ROLES.has(normalized as NarrativeRole)) {
    return normalized as NarrativeRole;
  }

  // Check exact aliases
  if (normalized in ROLE_ALIASES) {
    return ROLE_ALIASES[normalized];
  }

  // Fallback: check for keyword matches
  // These map partial keyword matches to roles
  const keywordMappings: Array<{ keywords: string[]; role: NarrativeRole }> = [
    { keywords: ['title', 'intro', 'opening', 'cover', 'mission', 'vision'], role: 'title' },
    { keywords: ['close', 'end', 'finale', 'conclusion', 'summary'], role: 'closing' },
    { keywords: ['cta', 'action', 'next_step', 'contact'], role: 'cta' },
    { keywords: ['stat', 'metric', 'number', 'data', 'evidence', 'proof'], role: 'evidence' },
    { keywords: ['feature', 'benefit', 'capability', 'product', 'service'], role: 'features' },
    { keywords: ['team', 'people', 'leadership', 'staff', 'about_us'], role: 'team' },
    { keywords: ['timeline', 'history', 'milestone', 'roadmap'], role: 'timeline' },
    { keywords: ['compare', 'vs', 'versus', 'difference'], role: 'comparison' },
    { keywords: ['how', 'process', 'step', 'mechanism', 'workflow'], role: 'mechanism' },
    { keywords: ['architect', 'structure', 'system', 'diagram'], role: 'architecture' },
    { keywords: ['problem', 'challenge', 'pain', 'issue'], role: 'problem_statement' },
    { keywords: ['solution', 'answer', 'resolve', 'benefit', 'value'], role: 'solution' },
    { keywords: ['price', 'cost', 'plan', 'tier'], role: 'pricing' },
  ];

  for (const mapping of keywordMappings) {
    for (const keyword of mapping.keywords) {
      if (normalized.includes(keyword)) {
        return mapping.role;
      }
    }
  }

  // Ultimate fallback: map to 'solution' as a generic content slide
  return 'solution';
}

/**
 * Parse Claude API response into a typed NarrativePlan.
 */
export function parseNarrativeResponse(raw: string): NarrativePlan {
  // Step 1: Strip markdown code fences if present
  let cleaned = raw.trim();

  // Remove ```json or ``` fences
  const fenceRegex = /^```(?:json)?\s*\n?([\s\S]*?)\n?```$/;
  const fenceMatch = cleaned.match(fenceRegex);
  if (fenceMatch) {
    cleaned = fenceMatch[1].trim();
  }

  // Also try to extract JSON if there's text before/after
  const jsonMatch = cleaned.match(/\{[\s\S]*\}/);
  if (jsonMatch) {
    cleaned = jsonMatch[0];
  }

  // Step 2: Parse JSON
  let parsed: unknown;
  try {
    parsed = JSON.parse(cleaned);
  } catch (e) {
    throw new ParseError(
      `Failed to parse JSON: ${e instanceof Error ? e.message : 'Unknown error'}`,
      raw
    );
  }

  if (!parsed || typeof parsed !== 'object') {
    throw new ParseError('Response is not a valid object', raw);
  }

  const obj = parsed as Record<string, unknown>;

  // Step 3: Validate and extract metadata
  const metadata = validateMetadata(obj.metadata, raw);

  // Step 4: Validate and extract slides
  const slides = validateSlides(obj.slides, raw);

  // Step 5: Return typed result
  return { metadata, slides };
}

/**
 * Validate and extract metadata with defaults.
 */
function validateMetadata(
  input: unknown,
  raw: string
): PresentationMetadata {
  if (!input || typeof input !== 'object') {
    throw new ParseError('Missing or invalid metadata object', raw);
  }

  const meta = input as Record<string, unknown>;

  // Title is required
  if (typeof meta.title !== 'string' || !meta.title.trim()) {
    throw new ParseError('metadata.title is required and must be a non-empty string', raw);
  }

  // Narrative arc with defaults
  let narrative_arc: NarrativeRole[] = ['title', 'solution', 'closing'];
  if (Array.isArray(meta.narrative_arc)) {
    narrative_arc = meta.narrative_arc.filter(
      (r): r is NarrativeRole => typeof r === 'string' && VALID_ROLES.has(r as NarrativeRole)
    );
  }

  // Palette validation and defaults
  const palette = validatePalette(meta.palette);

  // Fonts validation and defaults
  const fonts = validateFonts(meta.fonts);

  // Brand tokens validation and defaults
  const brand_tokens = validateBrandTokens(meta.brand_tokens);

  return {
    title: meta.title.trim(),
    narrative_arc,
    palette,
    fonts,
    brand_tokens,
  };
}

/**
 * Validate color palette with fallback to defaults.
 */
function validatePalette(input: unknown): ColorPalette {
  const defaultPalette = PALETTES.midnight_executive;

  if (!input || typeof input !== 'object') {
    return { ...defaultPalette };
  }

  const p = input as Record<string, unknown>;

  // Validate each color field
  const validateHex = (val: unknown, fallback: string): string => {
    if (typeof val === 'string' && /^[0-9A-Fa-f]{6}$/.test(val)) {
      return val.toUpperCase();
    }
    // Try stripping # if present
    if (typeof val === 'string' && /^#[0-9A-Fa-f]{6}$/.test(val)) {
      return val.slice(1).toUpperCase();
    }
    return fallback;
  };

  return {
    primary: validateHex(p.primary, defaultPalette.primary),
    secondary: validateHex(p.secondary, defaultPalette.secondary),
    accent: validateHex(p.accent, defaultPalette.accent),
    background: validateHex(p.background, defaultPalette.background),
    cardBg: validateHex(p.cardBg, defaultPalette.cardBg),
    text: validateHex(p.text, defaultPalette.text),
    textMuted: validateHex(p.textMuted, defaultPalette.textMuted),
    success: validateHex(p.success, defaultPalette.success),
    warning: validateHex(p.warning, defaultPalette.warning),
    danger: validateHex(p.danger, defaultPalette.danger),
  };
}

/**
 * Validate font pairing with fallback to defaults.
 */
function validateFonts(input: unknown): FontPairing {
  const defaultFonts = FONT_PAIRINGS.modern;

  if (!input || typeof input !== 'object') {
    return { ...defaultFonts };
  }

  const f = input as Record<string, unknown>;

  return {
    header: typeof f.header === 'string' ? f.header : defaultFonts.header,
    body: typeof f.body === 'string' ? f.body : defaultFonts.body,
  };
}

/**
 * Validate brand tokens with fallback to defaults.
 */
function validateBrandTokens(input: unknown): BrandTokens {
  if (!input || typeof input !== 'object') {
    return { ...DEFAULT_BRAND_TOKENS };
  }

  const t = input as Record<string, unknown>;

  const validBorderRadius = ['sharp', 'soft', 'rounded'] as const;
  const validShadowStyle = ['none', 'subtle', 'medium', 'heavy'] as const;
  const validDensity = ['compact', 'comfortable', 'spacious'] as const;
  const validMood = ['professional_dark', 'corporate_light', 'vibrant', 'minimal'] as const;

  return {
    border_radius: validBorderRadius.includes(t.border_radius as typeof validBorderRadius[number])
      ? (t.border_radius as BrandTokens['border_radius'])
      : DEFAULT_BRAND_TOKENS.border_radius,
    shadow_style: validShadowStyle.includes(t.shadow_style as typeof validShadowStyle[number])
      ? (t.shadow_style as BrandTokens['shadow_style'])
      : DEFAULT_BRAND_TOKENS.shadow_style,
    density: validDensity.includes(t.density as typeof validDensity[number])
      ? (t.density as BrandTokens['density'])
      : DEFAULT_BRAND_TOKENS.density,
    mood: validMood.includes(t.mood as typeof validMood[number])
      ? (t.mood as BrandTokens['mood'])
      : DEFAULT_BRAND_TOKENS.mood,
  };
}

/**
 * Validate and extract slides array.
 */
function validateSlides(input: unknown, raw: string): SlideNarrative[] {
  if (!Array.isArray(input)) {
    throw new ParseError('slides must be an array', raw);
  }

  if (input.length === 0) {
    throw new ParseError('slides array must have at least one slide', raw);
  }

  return input.map((slide, index) => validateSlide(slide, index, raw));
}

/**
 * Validate a single slide.
 */
function validateSlide(
  input: unknown,
  index: number,
  raw: string
): SlideNarrative {
  if (!input || typeof input !== 'object') {
    throw new ParseError(`Slide ${index} is not a valid object`, raw);
  }

  const s = input as Record<string, unknown>;

  // Role is required - normalize aliases
  if (typeof s.role !== 'string') {
    throw new ParseError(`Slide ${index} is missing role`, raw);
  }

  const normalizedRole = normalizeRole(s.role);
  if (!normalizedRole) {
    throw new ParseError(
      `Slide ${index} has invalid role: ${s.role}. Valid roles: ${[...VALID_ROLES].join(', ')}`,
      raw
    );
  }

  // Layout is required
  if (typeof s.layout !== 'string' || !VALID_LAYOUTS.has(s.layout as LayoutArchetype)) {
    throw new ParseError(
      `Slide ${index} has invalid layout: ${s.layout}. Valid layouts: ${[...VALID_LAYOUTS].join(', ')}`,
      raw
    );
  }

  const slide: SlideNarrative = {
    role: normalizedRole,
    layout: s.layout as LayoutArchetype,
  };

  // Optional fields
  if (typeof s.title === 'string') slide.title = s.title;
  if (typeof s.subtitle === 'string') slide.subtitle = s.subtitle;
  if (typeof s.body === 'string') slide.body = s.body;

  // Visual weight
  const validWeights = ['balanced', 'left_heavy', 'right_heavy'] as const;
  if (validWeights.includes(s.visual_weight as typeof validWeights[number])) {
    slide.visual_weight = s.visual_weight as SlideNarrative['visual_weight'];
  }

  // Stats array
  if (Array.isArray(s.stats)) {
    slide.stats = s.stats
      .filter((stat): stat is { value: string; label: string } =>
        typeof stat === 'object' &&
        stat !== null &&
        typeof (stat as Record<string, unknown>).value === 'string' &&
        typeof (stat as Record<string, unknown>).label === 'string'
      )
      .map(stat => ({ value: stat.value, label: stat.label }));
  }

  // Features array
  if (Array.isArray(s.features)) {
    slide.features = s.features
      .filter((f): f is { title: string; body: string; icon?: string } =>
        typeof f === 'object' &&
        f !== null &&
        typeof (f as Record<string, unknown>).title === 'string' &&
        typeof (f as Record<string, unknown>).body === 'string'
      )
      .map(f => ({
        title: f.title,
        body: f.body,
        icon: typeof f.icon === 'string' ? f.icon : undefined,
      }));
  }

  // Steps array
  if (Array.isArray(s.steps)) {
    slide.steps = s.steps
      .filter((step): step is { label: string; description?: string; icon?: string } =>
        typeof step === 'object' &&
        step !== null &&
        typeof (step as Record<string, unknown>).label === 'string'
      )
      .map(step => ({
        label: step.label,
        description: typeof step.description === 'string' ? step.description : undefined,
        icon: typeof step.icon === 'string' ? step.icon : undefined,
      }));
  }

  // Cards array
  if (Array.isArray(s.cards)) {
    slide.cards = s.cards
      .filter((card): card is { title: string; body: string; accent?: string } =>
        typeof card === 'object' &&
        card !== null &&
        typeof (card as Record<string, unknown>).title === 'string' &&
        typeof (card as Record<string, unknown>).body === 'string'
      )
      .map(card => ({
        title: card.title,
        body: card.body,
        accent: typeof card.accent === 'string' ? card.accent : undefined,
      }));
  }

  // Quote object
  if (s.quote && typeof s.quote === 'object') {
    const q = s.quote as Record<string, unknown>;
    if (typeof q.text === 'string' && typeof q.attribution === 'string') {
      slide.quote = { text: q.text, attribution: q.attribution };
    }
  }

  // Comparison object
  if (s.comparison && typeof s.comparison === 'object') {
    const c = s.comparison as Record<string, unknown>;
    if (c.left && c.right && typeof c.left === 'object' && typeof c.right === 'object') {
      const left = c.left as Record<string, unknown>;
      const right = c.right as Record<string, unknown>;
      if (
        typeof left.header === 'string' &&
        Array.isArray(left.items) &&
        typeof right.header === 'string' &&
        Array.isArray(right.items)
      ) {
        slide.comparison = {
          left: {
            header: left.header,
            items: left.items.filter((i): i is string => typeof i === 'string'),
          },
          right: {
            header: right.header,
            items: right.items.filter((i): i is string => typeof i === 'string'),
          },
        };
      }
    }
  }

  // Graph object (basic validation, full validation elsewhere)
  if (s.graph && typeof s.graph === 'object') {
    const g = s.graph as Record<string, unknown>;
    if (
      typeof g.graph_type === 'string' &&
      typeof g.direction === 'string' &&
      Array.isArray(g.nodes) &&
      Array.isArray(g.edges)
    ) {
      slide.graph = s.graph as SlideNarrative['graph'];
    }
  }

  return slide;
}

/**
 * Extract just the layout archetype from a Claude response.
 * Used for re-classification without full parsing.
 */
export function extractLayouts(raw: string): LayoutArchetype[] {
  const plan = parseNarrativeResponse(raw);
  return plan.slides.map(slide => slide.layout);
}
