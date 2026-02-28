/**
 * Visual Polish Module
 *
 * Applies visual polish effects based on subtheme settings:
 * - Gradient fills on shapes
 * - Multi-layer shadows
 * - Glassmorphism cards
 * - Background patterns
 * - Line styles and glows
 */

import type { SlideElement, SlideDefinition, PresentationMetadata } from '../types/index.js';
import { getBackgroundColor } from '../types/slide.js';
import type { Subtheme, CardStyle, ShadowConfig, LineConfig, BackgroundConfig, GradientConfig } from '../design-system/subthemes/types.js';
import { getSubtheme } from '../design-system/subthemes/index.js';

import {
  buildSimpleGradient,
  buildGradientCard,
  buildNativeGradientCard,
  buildNativeGradient,
  type GradientDirection,
} from '../composer/algorithms/gradient-fill.js';

import {
  buildGlow,
  type ShadowLayer,
} from '../composer/algorithms/shadow-layers.js';

import {
  buildGlassCard,
  type GlassConfig,
} from '../composer/algorithms/glassmorphism.js';

import {
  buildDotGrid,
  buildCornerDecorations,
  buildGradientMesh,
} from '../composer/algorithms/background-patterns.js';

import { SLIDE } from '../design-system/spacing.js';

/**
 * Visual polish options
 */
export interface VisualPolishOptions {
  /** Apply gradient fills to cards */
  applyGradients?: boolean;
  /** Apply multi-layer shadows */
  applyShadows?: boolean;
  /** Apply glassmorphism effects */
  applyGlass?: boolean;
  /** Apply background patterns */
  applyBackgrounds?: boolean;
  /** Apply line glows */
  applyLineEffects?: boolean;
  /** Subtheme ID to use */
  subthemeId?: string;
}

const DEFAULT_OPTIONS: VisualPolishOptions = {
  applyGradients: true,
  applyShadows: true,
  applyGlass: true,
  applyBackgrounds: true,
  applyLineEffects: true,
};

/**
 * Apply visual polish to slide elements based on subtheme
 */
export function applyVisualPolish(
  elements: SlideElement[],
  metadata: PresentationMetadata,
  slideBackground: string,
  slideIndex: number,
  options: VisualPolishOptions = {}
): SlideElement[] {
  const opts = { ...DEFAULT_OPTIONS, ...options };

  // Get subtheme if available
  const subthemeId = opts.subthemeId || metadata.brand_tokens?.subtheme;
  const subtheme = subthemeId ? getSubtheme(subthemeId) : undefined;

  if (!subtheme) {
    // No subtheme, return elements unchanged
    return elements;
  }

  let result: SlideElement[] = [];
  const shadowElements: SlideElement[] = [];
  const gradientElements: SlideElement[] = [];

  // Process each element
  for (const element of elements) {
    const polished = applyElementPolish(element, subtheme, slideBackground, opts);

    // Collect shadow elements (render first/behind)
    if (polished.shadowElements) {
      shadowElements.push(...polished.shadowElements);
    }

    // Collect gradient elements (render before main element)
    if (polished.gradientElements) {
      gradientElements.push(...polished.gradientElements);
    }

    result.push(polished.element);
  }

  // Build final order: shadows -> gradients -> main elements
  result = [...shadowElements, ...gradientElements, ...result];

  return result;
}

/**
 * Apply polish to a single element
 */
function applyElementPolish(
  element: SlideElement,
  subtheme: Subtheme,
  slideBackground: string,
  options: VisualPolishOptions
): { element: SlideElement; shadowElements?: SlideElement[]; gradientElements?: SlideElement[] } {
  let polishedElement = { ...element };
  let shadowElements: SlideElement[] | undefined;
  let gradientElements: SlideElement[] | undefined;
  let glassApplied = false;

  // Determine if this is a card/container element
  const cardRoles = [
    'container', 'content_card', 'kpi_card', 'testimonial_card', 'pricing_card',
    'card_title', 'card_body', 'team_card', 'milestone_card', 'touchpoint_card',
    'detail_card', 'contact_card', 'table_background', 'chart_background',
  ];
  const isCard = element.type === 'card' ||
                 (element.semantic?.role && cardRoles.includes(element.semantic.role));

  // Also treat large shapes with fills as potential gradient candidates
  // Check both element.fill and element.props?.fill since templates use both patterns
  const hasFill = element.fill || (element.props as any)?.fill;
  const isLargeShape = element.type === 'shape' &&
                       hasFill &&
                       element.w >= 0.8 &&
                       element.h >= 0.5;

  const isShape = element.type === 'shape' && hasFill;

  // Apply shadows to cards and key shapes
  // Use native pptxgenjs shadow property instead of backing rectangles.
  // Backing rects are visible on gradient backgrounds and cause z-order issues.
  if (options.applyShadows && (isCard || isShape)) {
    const shadowConfig = getShadowLevelForElement(element, subtheme);
    if (shadowConfig && shadowConfig.length > 0) {
      // Apply the strongest shadow as native shadow on the element itself
      const primary = shadowConfig[0];
      polishedElement = {
        ...polishedElement,
        props: {
          ...(polishedElement.props || {}),
          shadow: {
            type: 'outer',
            blur: Math.max(3, Math.round(primary.blur * 72)),  // inches to points
            offset: Math.max(1, Math.round(primary.offsetY * 72)),
            angle: 270,
            opacity: primary.opacity,
            color: primary.color || '000000',
          },
        },
      };
      // No backing rectangles needed — native shadow handles it

      // For E3 glow effects, add a single soft glow oval (not a backing rect)
      if (subtheme.shadows.E3?.glow) {
        const glow = subtheme.shadows.E3.glow;
        shadowElements = [{
          id: `${element.id}_glow`,
          type: 'shape',
          x: element.x - 0.05,
          y: element.y - 0.05,
          w: element.w + 0.1,
          h: element.h + 0.1,
          props: {
            shape: 'OVAL',
            fill: glow.color,
            opacity: glow.opacity * 0.5,
          },
          fill: glow.color,
          opacity: glow.opacity * 0.5,
          shapeType: 'OVAL',
          semantic: { role: 'decorative', weight: 'decorative' },
        }];
      }
    }
  }

  // Apply glass effect if card style is glass
  if (options.applyGlass && isCard && subtheme.cards.style === 'glass') {
    const glassElements = buildGlassCard(
      element.x,
      element.y,
      element.w,
      element.h,
      {
        tint: subtheme.palette.card,
        tintOpacity: subtheme.cards.fillOpacity || 0.15,
        borderColor: subtheme.palette.accent,
        borderOpacity: 0.3,
        cornerRadius: element.cornerRadius || subtheme.cards.radius,
      },
      `${element.id}_glass`
    );
    gradientElements = [...(gradientElements || []), ...glassElements];
    glassApplied = true;
    // Make original element transparent since glass replaces it
    // Set opacity both at element level AND in props for renderer compatibility
    polishedElement = {
      ...polishedElement,
      opacity: 0,
      props: {
        ...(polishedElement.props || {}),
        opacity: 0,
      },
    };
  }

  // Apply gradient fill to cards and large shapes when hero gradient is defined
  // Skip if glass was already applied - glass and gradient are mutually exclusive
  if (options.applyGradients && !glassApplied && (isCard || isLargeShape) && subtheme.gradients.hero) {
    const bgLuminance = getLuminance(slideBackground);
    // Apply gradients when:
    // 1. Background is dark (luminance < 0.4)
    // 2. cardFill is explicitly enabled
    // 3. Mood is vibrant (always apply gradients for visual impact)
    const shouldApplyGradient = bgLuminance < 0.4 ||
                                 subtheme.gradients.cardFill ||
                                 subtheme.mood === 'vibrant';

    if (shouldApplyGradient) {
      const heroGrad = subtheme.gradients.hero;
      const direction: GradientDirection =
        heroGrad.type === 'horizontal' ? 'horizontal' :
        heroGrad.type === 'vertical' ? 'vertical' : 'diagonal-down';

      // Use native pptxgenjs gradient fill (single shape) instead of
      // stacked rectangles. This produces seamless gradients that clip
      // properly to rounded corners and don't create z-order issues.
      const cardGradient = buildNativeGradientCard(
        element.x,
        element.y,
        element.w,
        element.h,
        heroGrad.from,
        heroGrad.to,
        direction,
        element.cornerRadius || subtheme.cards.radius,
        `${element.id}_grad`
      );
      gradientElements = [...(gradientElements || []), ...cardGradient];
      // Make original element transparent since gradient replaces it
      // Set opacity both at element level AND in props for renderer compatibility
      polishedElement = {
        ...polishedElement,
        opacity: 0,
        props: {
          ...(polishedElement.props || {}),
          opacity: 0,
        },
      };
    }
  }

  // Apply glow to lines if configured
  if (options.applyLineEffects && element.type === 'connector' && subtheme.lines.glow) {
    const glow = subtheme.lines.glow;
    const glowElements = buildGlow(
      element.x,
      element.y,
      element.w,
      element.h,
      glow.color,
      glow.opacity,
      0,
      `${element.id}_glow`
    );
    shadowElements = [...(shadowElements || []), ...glowElements];
  }

  return { element: polishedElement, shadowElements, gradientElements };
}

/**
 * Get shadow level for an element based on its role
 */
function getShadowLevelForElement(
  element: SlideElement,
  subtheme: Subtheme
): ShadowLayer[] | undefined {
  const role = element.semantic?.role;
  const weight = element.semantic?.weight;

  // Floating elements get E3 (highest shadow)
  if (role === 'kpi_card' || role === 'badge' || role === 'cta_button' ||
      weight === 'primary') {
    if (subtheme.shadows.E3) {
      return convertShadowLevel(subtheme.shadows.E3);
    }
  }

  // Cards and containers get E2
  if (role === 'container' || role === 'content_card' ||
      role === 'testimonial_card' || role === 'pricing_card') {
    if (subtheme.shadows.E2) {
      return convertShadowLevel(subtheme.shadows.E2);
    }
  }

  // Default shapes get E1
  if (subtheme.shadows.E1) {
    return convertShadowLevel(subtheme.shadows.E1);
  }

  return undefined;
}

/**
 * Convert subtheme shadow level to ShadowLayer format
 */
function convertShadowLevel(shadowLevel: { blur: number; offset: number; opacity: number; color?: string }): ShadowLayer[] {
  return [{
    blur: shadowLevel.blur / 72, // Convert points to inches
    offsetX: 0,
    offsetY: shadowLevel.offset / 72,
    opacity: shadowLevel.opacity,
    spread: 0,
    color: shadowLevel.color,
  }];
}

/**
 * Generate background pattern elements for a slide
 */
export function generateBackgroundElements(
  slideIndex: number,
  totalSlides: number,
  metadata: PresentationMetadata,
  slideBackground: string,
  options: VisualPolishOptions = {}
): SlideElement[] {
  const opts = { ...DEFAULT_OPTIONS, ...options };

  if (!opts.applyBackgrounds) {
    return [];
  }

  const subthemeId = opts.subthemeId || metadata.brand_tokens?.subtheme;
  const subtheme = subthemeId ? getSubtheme(subthemeId) : undefined;

  if (!subtheme) {
    return [];
  }

  const elements: SlideElement[] = [];
  const bgConfig = subtheme.backgrounds;

  // Apply pattern based on configuration
  switch (bgConfig.pattern) {
    case 'dot_grid':
      const dotGrid = buildDotGrid({
        spacing: 0.4,
        dotSize: 0.015,
        dotColor: subtheme.palette.textMuted,
        opacity: bgConfig.patternOpacity || 0.15,
      }, `slide${slideIndex}_dots`);
      // Limit dots for performance
      elements.push(...dotGrid.slice(0, 100));
      break;

    case 'radial_wash':
      if (bgConfig.title.mesh) {
        for (let i = 0; i < bgConfig.title.mesh.length; i++) {
          const mesh = bgConfig.title.mesh[i];
          let x = 0, y = 0;

          switch (mesh.position) {
            case 'top-right':
              x = SLIDE.WIDTH - 3;
              y = 0;
              break;
            case 'bottom-left':
              x = 0;
              y = SLIDE.HEIGHT - 3;
              break;
            default:
              x = SLIDE.WIDTH / 2 - 1.5;
              y = SLIDE.HEIGHT / 2 - 1.5;
          }

          elements.push({
            id: `slide${slideIndex}_mesh_${i}`,
            type: 'shape',
            x, y,
            w: 3,
            h: 3,
            props: {
              shape: 'OVAL',
              fill: mesh.color,
              opacity: mesh.opacity,
            },
            fill: mesh.color,
            opacity: mesh.opacity,
            shapeType: 'OVAL',
            semantic: { role: 'decorative', weight: 'decorative' },
          });
        }
      }
      break;

    case 'gradient_sweep':
      if (bgConfig.title.gradient) {
        const grad = bgConfig.title.gradient;
        const direction: GradientDirection =
          grad.type === 'horizontal' ? 'horizontal' :
          grad.type === 'vertical' ? 'vertical' : 'diagonal-down';

        // Use native gradient (single shape) instead of 10+ stacked rectangles
        const nativeGrad = buildNativeGradient(
          0, 0, SLIDE.WIDTH, SLIDE.HEIGHT,
          grad.from, grad.to,
          direction,
          'RECTANGLE',
          0,
          `slide${slideIndex}_grad`
        );
        elements.push(nativeGrad);
      }
      break;
  }

  // Add decorations if configured
  if (bgConfig.decorations) {
    for (let i = 0; i < bgConfig.decorations.length; i++) {
      const dec = bgConfig.decorations[i];
      elements.push({
        id: `slide${slideIndex}_dec_${i}`,
        type: 'shape',
        x: dec.x,
        y: dec.y,
        w: dec.w,
        h: dec.h,
        props: {
          shape: dec.type === 'circle' ? 'OVAL' :
                 dec.type === 'line' ? 'LINE' : 'RECTANGLE',
          fill: dec.color,
          opacity: dec.opacity,
        },
        fill: dec.color,
        opacity: dec.opacity,
        shapeType: dec.type === 'circle' ? 'OVAL' :
                   dec.type === 'line' ? 'LINE' : 'RECTANGLE',
        semantic: { role: 'decorative', weight: 'decorative' },
      });
    }
  }

  return elements;
}

/**
 * Apply visual polish to all slides
 */
export function polishPresentation(
  slides: SlideDefinition[],
  metadata: PresentationMetadata,
  options: VisualPolishOptions = {}
): SlideDefinition[] {
  return slides.map((slide, index) => {
    const slideBackground = getBackgroundColor(slide.background);

    // Generate background elements
    const bgElements = generateBackgroundElements(
      index,
      slides.length,
      metadata,
      slideBackground,
      options
    );

    // Apply polish to existing elements
    const polishedElements = applyVisualPolish(
      slide.elements,
      metadata,
      slideBackground,
      index,
      options
    );

    return {
      ...slide,
      elements: [...bgElements, ...polishedElements],
    };
  });
}

/**
 * Calculate luminance of a hex color
 */
function getLuminance(hex: string): number {
  const clean = hex.replace('#', '');
  const r = parseInt(clean.slice(0, 2), 16) / 255;
  const g = parseInt(clean.slice(2, 4), 16) / 255;
  const b = parseInt(clean.slice(4, 6), 16) / 255;

  const sRGB = [r, g, b].map(c =>
    c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)
  );

  return 0.2126 * sRGB[0] + 0.7152 * sRGB[1] + 0.0722 * sRGB[2];
}
