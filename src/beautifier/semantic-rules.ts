/**
 * Semantic Beautification Rules
 *
 * Apply visual transforms based on semantic role and emotional tone.
 * Maps role:emotion combinations to specific style adjustments.
 */

import type { SlideElement, ColorPalette, SemanticRole, Emotion } from '../types/index.js';
import { BORDER_RADIUS, SHADOW_PRESETS } from '../design-system/brand-tokens.js';
import { getOptimalTextColor, adjustSaturation } from './contrast.js';

interface MoodPreset {
  palette: ColorPalette;
  shadowStyle: 'none' | 'subtle' | 'medium' | 'heavy';
  borderRadius: 'sharp' | 'soft' | 'rounded';
  accentSaturation: number;
}

interface SemanticTransform {
  accentColor?: string;
  borderWidth?: number;
  shadow?: boolean;
  shadowIntensity?: 'subtle' | 'medium' | 'heavy';
  fontSizeMultiplier?: number;
  fontWeight?: 'normal' | 'bold';
  fill?: string;
  textColor?: string;
  rectRadius?: number;
  opacity?: number;
}

type SemanticKey = `${SemanticRole}:${Emotion | '*'}`;

/**
 * Get semantic transforms based on role and emotion
 */
function getSemanticTransforms(
  palette: ColorPalette
): Partial<Record<SemanticKey, SemanticTransform>> {
  return {
    // Pain points - negative styling
    'pain_point:negative': {
      accentColor: palette.danger || '#EF4444',
      borderWidth: 1.5,
      shadow: true,
      shadowIntensity: 'subtle',
    },
    'pain_point:urgent': {
      accentColor: palette.warning || '#F59E0B',
      borderWidth: 2,
      shadow: true,
      shadowIntensity: 'medium',
      fontWeight: 'bold',
    },
    'pain_point:*': {
      accentColor: palette.danger || '#EF4444',
      borderWidth: 1,
    },

    // Benefits - positive styling
    'benefit:positive': {
      accentColor: palette.success || '#10B981',
      borderWidth: 0.8,
      shadow: false,
    },
    'benefit:celebratory': {
      accentColor: palette.accent,
      borderWidth: 1,
      shadow: true,
      shadowIntensity: 'subtle',
    },
    'benefit:*': {
      accentColor: palette.success || '#10B981',
    },

    // Hero stats - prominent styling
    'hero_stat:*': {
      fontSizeMultiplier: 1.15,
      fontWeight: 'bold',
    },
    'hero_stat:positive': {
      fontSizeMultiplier: 1.2,
      fontWeight: 'bold',
      textColor: palette.success,
    },
    'hero_stat:celebratory': {
      fontSizeMultiplier: 1.25,
      fontWeight: 'bold',
      textColor: palette.accent,
    },

    // Supporting stats - subdued
    'supporting_stat:*': {
      fontSizeMultiplier: 0.9,
      opacity: 0.9,
    },

    // CTA buttons - high visibility
    'cta_button:*': {
      fill: palette.accent,
      textColor: getOptimalTextColor(palette.accent),
      rectRadius: BORDER_RADIUS.rounded,
      shadow: true,
      shadowIntensity: 'subtle',
    },
    'cta_button:urgent': {
      fill: palette.warning || '#F59E0B',
      textColor: getOptimalTextColor(palette.warning || '#F59E0B'),
      rectRadius: BORDER_RADIUS.rounded,
      shadow: true,
      shadowIntensity: 'medium',
      fontWeight: 'bold',
    },

    // Process steps - consistent styling
    'process_step:*': {
      borderWidth: 1,
      rectRadius: BORDER_RADIUS.soft,
    },
    'process_step:positive': {
      accentColor: palette.success,
    },

    // Quotes - elegant styling
    'quote:*': {
      fontWeight: 'normal',
      opacity: 0.95,
    },

    // Slide titles - prominent
    'slide_title:*': {
      fontWeight: 'bold',
    },

    // Subtitles - subdued
    'subtitle:*': {
      opacity: 0.8,
    },

    // Body text - neutral
    'body_text:*': {},
    'body_text:negative': {
      textColor: palette.danger,
    },
    'body_text:positive': {
      textColor: palette.success,
    },

    // Features - balanced
    'feature:*': {
      borderWidth: 0.5,
    },

    // Card titles - bold
    'card_title:*': {
      fontWeight: 'bold',
    },

    // Card body - normal
    'card_body:*': {
      opacity: 0.9,
    },

    // Icon labels - small but readable
    'icon_label:*': {
      fontSizeMultiplier: 0.85,
    },

    // Decorative - minimal processing
    'decorative:*': {},

    // Background shapes - subtle
    'background_shape:*': {
      opacity: 0.1,
    },

    // Graph nodes - based on emphasis
    'graph_node:*': {
      borderWidth: 1.5,
      rectRadius: BORDER_RADIUS.soft,
    },

    // Graph edges - subtle
    'graph_edge:*': {
      opacity: 0.8,
    },

    // Attribution - subtle
    'attribution:*': {
      opacity: 0.7,
      fontSizeMultiplier: 0.9,
    },

    // Section dividers
    'section_divider:*': {
      opacity: 0.3,
    },

    // Tag pills
    'tag_pill:*': {
      rectRadius: BORDER_RADIUS.rounded,
      borderWidth: 1,
    },

    // Graph groups
    'graph_group:*': {
      opacity: 0.15,
      borderWidth: 1,
    },
  };
}

/**
 * Apply semantic transforms to an element
 */
function applyTransform(
  element: SlideElement,
  transform: SemanticTransform
): SlideElement {
  const result = { ...element };

  if (transform.accentColor !== undefined) {
    if (result.type === 'shape' || result.type === 'node') {
      result.stroke = transform.accentColor;
    }
  }

  if (transform.borderWidth !== undefined) {
    result.strokeWidth = transform.borderWidth;
  }

  if (transform.fill !== undefined) {
    result.fill = transform.fill;
  }

  if (transform.textColor !== undefined && result.type === 'text') {
    result.color = transform.textColor;
  }

  if (transform.rectRadius !== undefined) {
    result.cornerRadius = transform.rectRadius;
  }

  if (transform.opacity !== undefined) {
    result.opacity = transform.opacity;
  }

  if (transform.fontSizeMultiplier !== undefined && result.type === 'text') {
    result.fontSize = Math.round((result.fontSize || 16) * transform.fontSizeMultiplier);
  }

  if (transform.fontWeight !== undefined && result.type === 'text') {
    result.fontWeight = transform.fontWeight;
  }

  return result;
}

/**
 * Apply semantic beautification rules to elements
 */
export function applySemanticRules(
  elements: SlideElement[],
  palette: ColorPalette,
  mood: string = 'professional_dark'
): SlideElement[] {
  const transforms = getSemanticTransforms(palette);

  return elements.map(el => {
    if (!el.semantic?.role) {
      return el;
    }

    const role = el.semantic.role as SemanticRole;
    const emotion = el.semantic.emotion || '*';

    // Try specific role:emotion first, then role:*
    const specificKey = `${role}:${emotion}` as SemanticKey;
    const genericKey = `${role}:*` as SemanticKey;

    let transform: SemanticTransform = {};

    if (transforms[specificKey]) {
      transform = { ...transforms[genericKey], ...transforms[specificKey] };
    } else if (transforms[genericKey]) {
      transform = transforms[genericKey];
    }

    // Apply mood-specific adjustments
    if (mood === 'professional_dark') {
      // Reduce accent saturation slightly
      if (transform.accentColor) {
        transform.accentColor = adjustSaturation(transform.accentColor, 0.85);
      }
    } else if (mood === 'vibrant') {
      // Full saturation
      if (transform.accentColor) {
        transform.accentColor = adjustSaturation(transform.accentColor, 1.1);
      }
    } else if (mood === 'minimal') {
      // No shadows in minimal mode
      transform.shadow = false;
    }

    return applyTransform(el, transform);
  });
}

/**
 * Get shadow parameters based on style
 */
export function getShadowParams(style: 'none' | 'subtle' | 'medium' | 'heavy'): {
  blur: number;
  offset: number;
  opacity: number;
} | null {
  return SHADOW_PRESETS[style];
}

/**
 * Apply emphasis to specific elements
 */
export function applyEmphasis(
  elements: SlideElement[],
  palette: ColorPalette
): SlideElement[] {
  return elements.map(el => {
    // Check for emphasis flag on nodes (via semantic tag)
    if (el.type === 'node' && el.semantic?.weight === 'primary') {
      return {
        ...el,
        w: el.w * 1.2,
        h: el.h * 1.2,
        strokeWidth: (el.strokeWidth || 1) * 1.5,
        nodeStyle: {
          ...el.nodeStyle,
          stroke: palette.accent,
        },
      };
    }

    // Check for critical path on edges
    if (el.type === 'edge' && el.edgeStyle?.critical) {
      return {
        ...el,
        edgeStyle: {
          ...el.edgeStyle,
          strokeWidth: (el.edgeStyle?.strokeWidth || 2) * 2,
          stroke: palette.accent,
        },
      };
    }

    return el;
  });
}
