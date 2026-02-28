/**
 * Subtheme System Index
 *
 * 5 Moods × 4 Themes × 3 Personas = 60 Unique Visual Identities
 */

export * from './types.js';
export * from './executive.js';
export * from './corporate.js';
export * from './vibrant.js';
export * from './technical.js';
export * from './minimal.js';

import type { Subtheme, SubthemeRegistry, Mood, Persona } from './types.js';
import { EXECUTIVE_SUBTHEMES } from './executive.js';
import { CORPORATE_SUBTHEMES } from './corporate.js';
import { VIBRANT_SUBTHEMES } from './vibrant.js';
import { TECHNICAL_SUBTHEMES } from './technical.js';
import { MINIMAL_SUBTHEMES } from './minimal.js';

/**
 * Complete registry of all 60 subthemes
 *
 * 5 Moods × 4 Themes × 3 Personas = 60 Unique Visual Identities
 *
 * Executive (12): midnight_command, obsidian_shield, carbon_slate, royal_ink
 * Corporate (12): arctic_steel, sage_trust, slate_authority, ivory_prestige
 * Vibrant (12): coral_pulse, neon_gradient, sunrise_bloom, electric_mint
 * Technical (12): cyber_dark, terminal_green, blueprint, data_forge
 * Minimal (12): paper_white, warm_ink, mist, charcoal_clean
 */
export const SUBTHEME_REGISTRY: SubthemeRegistry = {
  // Executive mood (12 subthemes) - Dark, sophisticated, boardroom-ready
  ...EXECUTIVE_SUBTHEMES,

  // Corporate mood (12 subthemes) - Light, professional, approachable
  ...CORPORATE_SUBTHEMES,

  // Vibrant mood (12 subthemes) - Bold, expressive, attention-commanding
  ...VIBRANT_SUBTHEMES,

  // Technical mood (12 subthemes) - Information-dense, functional, dark themes
  ...TECHNICAL_SUBTHEMES,

  // Minimal mood (12 subthemes) - Maximum whitespace, typography-driven
  ...MINIMAL_SUBTHEMES,
};

/**
 * Get a subtheme by ID
 */
export function getSubtheme(id: string): Subtheme | undefined {
  return SUBTHEME_REGISTRY[id];
}

/**
 * Get all subthemes for a mood
 */
export function getSubthemesByMood(mood: Mood): Subtheme[] {
  return Object.values(SUBTHEME_REGISTRY).filter(s => s.mood === mood);
}

/**
 * Get all subthemes for a persona
 */
export function getSubthemesByPersona(persona: Persona): Subtheme[] {
  return Object.values(SUBTHEME_REGISTRY).filter(s => s.persona === persona);
}

/**
 * Get subtheme by mood, theme name, and persona
 */
export function getSubthemeByComponents(
  mood: Mood,
  theme: string,
  persona: Persona
): Subtheme | undefined {
  const id = `${theme}_${persona.toLowerCase()}`;
  return SUBTHEME_REGISTRY[id];
}

/**
 * List all available subtheme IDs
 */
export function listSubthemeIds(): string[] {
  return Object.keys(SUBTHEME_REGISTRY);
}

/**
 * Convert subtheme to legacy palette format for backwards compatibility
 */
export function subthemeToPalette(subtheme: Subtheme) {
  return {
    primary: subtheme.palette.primary,
    secondary: subtheme.palette.secondary,
    accent: subtheme.palette.accent,
    background: subtheme.palette.background,
    cardBg: subtheme.palette.card,
    text: subtheme.palette.textDark,
    textMuted: subtheme.palette.textMuted,
    success: subtheme.palette.success,
    warning: subtheme.palette.warning || 'F59E0B',
    danger: subtheme.palette.danger,
  };
}

/**
 * Convert subtheme to legacy brand tokens for backwards compatibility
 */
export function subthemeToBrandTokens(subtheme: Subtheme): {
  border_radius: 'sharp' | 'soft' | 'rounded';
  shadow_style: 'none' | 'subtle' | 'medium' | 'heavy';
  density: 'compact' | 'comfortable' | 'spacious';
  mood: 'professional_dark' | 'corporate_light' | 'vibrant' | 'minimal';
} {
  const moodMap: Record<Mood, 'professional_dark' | 'corporate_light' | 'vibrant' | 'minimal'> = {
    executive: 'professional_dark',
    corporate: 'corporate_light',
    technical: 'professional_dark',
    vibrant: 'vibrant',
    minimal: 'minimal',
  };

  const radiusMap: Record<number, 'sharp' | 'soft' | 'rounded'> = {
    0: 'sharp',
    0.08: 'soft',
    0.12: 'rounded',
    0.14: 'rounded',
  };

  const shadowStyle: 'none' | 'subtle' | 'medium' | 'heavy' =
    subtheme.shadows.E3 ? 'medium' : (subtheme.shadows.E2 ? 'subtle' : 'none');

  return {
    border_radius: radiusMap[subtheme.cards.radius] || 'soft',
    shadow_style: shadowStyle,
    density: subtheme.density,
    mood: moodMap[subtheme.mood],
  };
}

/**
 * Convert subtheme to legacy font pairing for backwards compatibility
 */
export function subthemeToFonts(subtheme: Subtheme) {
  return {
    header: subtheme.typography.headerFont,
    body: subtheme.typography.bodyFont,
  };
}

/**
 * Default subtheme for new presentations
 */
export const DEFAULT_SUBTHEME = 'midnight_command_a';

/**
 * Infer persona from audience context
 */
export function inferPersona(audienceHints: string[]): Persona {
  const decisionMakerKeywords = [
    'board', 'director', 'ceo', 'cfo', 'coo', 'cto', 'executive', 'c-suite',
    'investor', 'vc', 'pe', 'fund', 'wealth', 'client', 'regulator', 'buyer',
  ];

  const collaboratorKeywords = [
    'team', 'internal', 'manager', 'project', 'sprint', 'roadmap', 'sync',
    'review', 'training', 'onboarding', 'partner', 'peer', 'colleague',
  ];

  const externalKeywords = [
    'conference', 'keynote', 'webinar', 'prospect', 'media', 'press',
    'public', 'social', 'launch', 'demo', 'pitch', 'marketing',
  ];

  const lower = audienceHints.map(h => h.toLowerCase());

  const aScore = lower.filter(h => decisionMakerKeywords.some(k => h.includes(k))).length;
  const bScore = lower.filter(h => collaboratorKeywords.some(k => h.includes(k))).length;
  const cScore = lower.filter(h => externalKeywords.some(k => h.includes(k))).length;

  if (aScore >= bScore && aScore >= cScore) return 'A';
  if (cScore >= bScore) return 'C';
  return 'B';
}

/**
 * Infer mood from narrative content
 */
export function inferMood(contentHints: string[]): Mood {
  const executiveKeywords = [
    'board', 'quarterly', 'earnings', 'strategy', 'governance', 'fiduciary',
    'acquisition', 'merger', 'ipo', 'valuation', 'capital',
  ];

  const technicalKeywords = [
    'architecture', 'system', 'infrastructure', 'security', 'api', 'database',
    'deployment', 'devops', 'cloud', 'network', 'protocol', 'encryption',
  ];

  const vibrantKeywords = [
    'launch', 'campaign', 'brand', 'creative', 'event', 'celebration',
    'social', 'viral', 'engagement', 'community',
  ];

  const minimalKeywords = [
    'research', 'academic', 'whitepaper', 'analysis', 'methodology',
    'findings', 'hypothesis', 'data', 'study',
  ];

  const lower = contentHints.map(h => h.toLowerCase());

  const execScore = lower.filter(h => executiveKeywords.some(k => h.includes(k))).length;
  const techScore = lower.filter(h => technicalKeywords.some(k => h.includes(k))).length;
  const vibrantScore = lower.filter(h => vibrantKeywords.some(k => h.includes(k))).length;
  const minimalScore = lower.filter(h => minimalKeywords.some(k => h.includes(k))).length;

  const scores = [
    { mood: 'executive' as Mood, score: execScore },
    { mood: 'technical' as Mood, score: techScore },
    { mood: 'vibrant' as Mood, score: vibrantScore },
    { mood: 'minimal' as Mood, score: minimalScore },
  ];

  const max = scores.reduce((a, b) => (b.score > a.score ? b : a));
  if (max.score > 0) return max.mood;
  return 'corporate'; // Default
}
