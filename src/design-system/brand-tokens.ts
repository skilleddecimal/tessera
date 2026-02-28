import type { BrandTokens, ColorPalette } from '../types/index.js';

/**
 * Border radius values in inches.
 */
export const BORDER_RADIUS = {
  sharp: 0,
  soft: 0.08,
  rounded: 0.15,
} as const;

/**
 * Shadow preset definitions.
 * blur and offset in points, opacity 0-1.
 */
export interface ShadowPreset {
  blur: number;
  offset: number;
  opacity: number;
}

export const SHADOW_PRESETS: Record<string, ShadowPreset | null> = {
  none: null,
  subtle: { blur: 5, offset: 2, opacity: 0.08 },
  medium: { blur: 8, offset: 3, opacity: 0.12 },
  heavy: { blur: 12, offset: 4, opacity: 0.18 },
} as const;

/**
 * Mood preset configuration.
 */
export interface MoodPreset {
  /** Default palette name for this mood */
  defaultPalette: string;
  /** Shadow style to use */
  shadowStyle: keyof typeof SHADOW_PRESETS;
  /** Border radius style */
  borderRadius: keyof typeof BORDER_RADIUS;
  /** Accent color saturation multiplier (0-1) */
  accentSaturation: number;
  /** Whether transparency effects are allowed */
  allowTransparency: boolean;
  /** Whether gradient fills are allowed */
  allowGradients: boolean;
}

/**
 * Complete mood preset definitions.
 */
export const MOOD_PRESETS: Record<string, MoodPreset> = {
  professional_dark: {
    defaultPalette: 'midnight_executive',
    shadowStyle: 'subtle',
    borderRadius: 'soft',
    accentSaturation: 0.85,
    allowTransparency: false,
    allowGradients: false,
  },
  corporate_light: {
    defaultPalette: 'slate_professional',
    shadowStyle: 'medium',
    borderRadius: 'soft',
    accentSaturation: 0.90,
    allowTransparency: false,
    allowGradients: false,
  },
  vibrant: {
    defaultPalette: 'coral_energy',
    shadowStyle: 'subtle',
    borderRadius: 'rounded',
    accentSaturation: 1.0,
    allowTransparency: true,
    allowGradients: true,
  },
  minimal: {
    defaultPalette: 'arctic_clean',
    shadowStyle: 'none',
    borderRadius: 'sharp',
    accentSaturation: 0.70,
    allowTransparency: false,
    allowGradients: false,
  },
} as const;

/**
 * Get mood preset by name with fallback.
 */
export function getMoodPreset(mood: string): MoodPreset {
  return MOOD_PRESETS[mood] || MOOD_PRESETS.professional_dark;
}

/**
 * Get border radius value from brand token.
 */
export function getBorderRadius(token: BrandTokens['border_radius']): number {
  return BORDER_RADIUS[token];
}

/**
 * Get shadow preset from brand token.
 */
export function getShadowPreset(
  token: BrandTokens['shadow_style']
): ShadowPreset | null {
  return SHADOW_PRESETS[token];
}

/**
 * Default brand tokens for initial generation.
 */
export const DEFAULT_BRAND_TOKENS: BrandTokens = {
  border_radius: 'soft',
  shadow_style: 'subtle',
  density: 'comfortable',
  mood: 'professional_dark',
};

/**
 * Resolve complete brand configuration from tokens and palette.
 */
export interface ResolvedBrandConfig {
  palette: ColorPalette;
  borderRadius: number;
  shadow: ShadowPreset | null;
  densityMultiplier: number;
  moodPreset: MoodPreset;
}

/**
 * Resolve brand tokens into concrete rendering values.
 */
export function resolveBrandConfig(
  tokens: BrandTokens,
  palette: ColorPalette
): ResolvedBrandConfig {
  const moodPreset = getMoodPreset(tokens.mood);
  const densityMultipliers = {
    compact: 0.8,
    comfortable: 1.0,
    spacious: 1.25,
  };

  return {
    palette,
    borderRadius: getBorderRadius(tokens.border_radius),
    shadow: getShadowPreset(tokens.shadow_style),
    densityMultiplier: densityMultipliers[tokens.density],
    moodPreset,
  };
}
