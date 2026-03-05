/**
 * Theme System Index
 *
 * Themes are extracted from PowerPoint templates and named descriptively
 * for AI narrator matching based on prompt context/semantics.
 */

export * from './types.js';
export * from './themes.js';

import type { Subtheme, SubthemeRegistry, Mood } from './types.js';
import { THEME_REGISTRY } from './themes.js';

/**
 * Theme registry - populated from extracted PowerPoint templates
 */
export const SUBTHEME_REGISTRY: SubthemeRegistry = THEME_REGISTRY;

/**
 * Get a theme by ID
 */
export function getSubtheme(id: string): Subtheme | undefined {
  return SUBTHEME_REGISTRY[id];
}

/**
 * List all available theme IDs
 */
export function listSubthemeIds(): string[] {
  return Object.keys(SUBTHEME_REGISTRY);
}

/**
 * List all themes with their keywords for selection
 */
export function listThemesWithKeywords(): Array<{ id: string; name: string; keywords: string[] }> {
  return Object.values(SUBTHEME_REGISTRY).map(theme => ({
    id: theme.id,
    name: theme.name,
    keywords: theme.keywords || [],
  }));
}

/**
 * Select best theme based on prompt content
 * Uses keyword matching and semantic analysis
 */
export function selectThemeFromPrompt(prompt: string): Subtheme | undefined {
  const themes = Object.values(SUBTHEME_REGISTRY);
  if (themes.length === 0) return undefined;

  const promptLower = prompt.toLowerCase();
  const words = promptLower.split(/\s+/);

  // Score each theme based on keyword matches
  const scored = themes.map(theme => {
    const keywords = theme.keywords || [];
    let score = 0;

    for (const keyword of keywords) {
      const keywordLower = keyword.toLowerCase();
      // Exact word match
      if (words.includes(keywordLower)) {
        score += 3;
      }
      // Partial match (keyword appears in prompt)
      else if (promptLower.includes(keywordLower)) {
        score += 1;
      }
    }

    return { theme, score };
  });

  // Sort by score descending
  scored.sort((a, b) => b.score - a.score);

  // Return best match, or first theme if no matches
  return scored[0]?.theme;
}

/**
 * Get default theme (first available or undefined)
 */
export function getDefaultTheme(): Subtheme | undefined {
  const ids = listSubthemeIds();
  return ids.length > 0 ? getSubtheme(ids[0]) : undefined;
}

/**
 * Convert theme to legacy palette format for backwards compatibility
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
 * Convert theme to legacy brand tokens for backwards compatibility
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
 * Convert theme to legacy font pairing for backwards compatibility
 */
export function subthemeToFonts(subtheme: Subtheme) {
  return {
    header: subtheme.typography.headerFont,
    body: subtheme.typography.bodyFont,
  };
}
