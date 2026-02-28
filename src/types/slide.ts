import type { SlideElement } from './elements.js';
import type { PresentationMetadata } from './narrative.js';

/**
 * Gradient background configuration
 */
export interface GradientBackground {
  type: 'solid' | 'gradient';
  color?: string;           // For solid backgrounds
  gradient?: {
    type: 'linear' | 'radial';
    direction?: 'up' | 'down' | 'left' | 'right' | 'diagonal';
    angle?: number;         // For custom angles (0-360)
    stops: Array<{
      color: string;        // hex color without #
      position: number;     // 0-100
    }>;
  };
}

export interface SlideDefinition {
  index: number;
  background: string | GradientBackground;  // hex color or gradient config
  elements: SlideElement[];
}

export interface PresentationDefinition {
  metadata: PresentationMetadata;
  slides: SlideDefinition[];
}

/**
 * Extract the primary background color from a background definition.
 * For gradients, returns the first stop color.
 */
export function getBackgroundColor(background: string | GradientBackground): string {
  if (typeof background === 'string') {
    return background;
  }
  if (background.type === 'gradient' && background.gradient?.stops?.length) {
    return background.gradient.stops[0].color;
  }
  return background.color || '000000';
}
