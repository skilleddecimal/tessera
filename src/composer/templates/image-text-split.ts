import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ImageProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { BORDER_RADIUS } from '../../design-system/brand-tokens.js';

/**
 * Compose an image + text split layout.
 *
 * Structure:
 * - Title at top
 * - Image zone (45%): Product image, screenshot, or hero visual
 * - Text zone (55%): Title, bullets, or features
 * - Configurable: image on left or right via slide.image_position
 */
export function composeImageTextSplit(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F, brand_tokens: B } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  const borderRadius = BORDER_RADIUS[B.border_radius];
  const imagePosition = slide.image_position || 'left';

  // ELEMENT 1: Title
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.TITLE_Y,
      w: SLIDE.CONTENT_W,
      h: SLIDE.TITLE_H,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.h1,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'slide_title',
        weight: 'primary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 1.0,
        reading_order: 1,
      },
    });
  }

  // Calculate zones
  const contentStartY = SLIDE.BODY_START_Y;
  const contentH = SLIDE.H - contentStartY - SLIDE.MARGIN;

  // Split: 45% image, 55% text
  const imageWidth = SLIDE.CONTENT_W * 0.45;
  const textWidth = SLIDE.CONTENT_W * 0.55 - GAP.LG;

  // Position zones based on image position
  let imageX: number;
  let textX: number;

  if (imagePosition === 'right') {
    textX = SLIDE.MARGIN;
    imageX = SLIDE.MARGIN + textWidth + GAP.LG;
  } else {
    // Default: left
    imageX = SLIDE.MARGIN;
    textX = SLIDE.MARGIN + imageWidth + GAP.LG;
  }

  let readingOrder = 2;

  // IMAGE ZONE
  if (slide.image_url) {
    // Actual image
    elements.push({
      id: id(),
      type: 'image',
      x: imageX,
      y: contentStartY,
      w: imageWidth,
      h: contentH,
      props: {
        src: slide.image_url,
        sizing: 'contain',
        rounding: borderRadius,
        altText: slide.title || 'Slide image',
      } as ImageProps,
      semantic: {
        role: 'image_placeholder',
        weight: 'secondary',
      },
      spatial: {
        zone: imagePosition === 'right' ? 'right' : 'left',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: imagePosition === 'right' ? readingOrder + 5 : readingOrder++,
      },
    });
  } else {
    // Placeholder background for when no image is provided
    elements.push({
      id: id(),
      type: 'shape',
      x: imageX,
      y: contentStartY,
      w: imageWidth,
      h: contentH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: borderRadius,
        line: {
          color: P.textMuted,
          width: 1,
          dashType: 'dashed',
        },
      } as ShapeProps,
      semantic: {
        role: 'image_placeholder',
        weight: 'decorative',
      },
    });

    // Placeholder icon
    elements.push({
      id: id(),
      type: 'text',
      x: imageX,
      y: contentStartY + contentH / 2 - 0.5,
      w: imageWidth,
      h: 1,
      props: {
        content: '🖼️\nImage',
        fontSize: TYPE_SCALE.h2,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'placeholder_text',
        weight: 'tertiary',
      },
    });
  }

  // TEXT ZONE
  const textZone = imagePosition === 'right' ? 'left' : 'right';

  // Subtitle (if provided)
  let textStartY = contentStartY;
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: textX,
      y: textStartY,
      w: textWidth,
      h: 0.5,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'subtitle',
        weight: 'secondary',
      },
      spatial: {
        zone: textZone,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.85,
        reading_order: readingOrder++,
      },
    });
    textStartY += 0.6;
  }

  // Body text
  if (slide.body) {
    elements.push({
      id: id(),
      type: 'text',
      x: textX,
      y: textStartY,
      w: textWidth,
      h: 1.2,
      props: {
        content: slide.body,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'top',
        lineSpacingMultiple: 1.4,
      } as TextProps,
      semantic: {
        role: 'body_text',
        weight: 'secondary',
      },
      spatial: {
        zone: textZone,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.7,
        reading_order: readingOrder++,
      },
    });
    textStartY += 1.4;
  }

  // Bullets (from left.bullets if using two-column data, or bulletItems)
  const bullets = slide.left?.bullets || slide.bulletItems || [];
  if (bullets.length > 0) {
    const bulletContent = bullets.map(b => `• ${b}`).join('\n');
    elements.push({
      id: id(),
      type: 'text',
      x: textX,
      y: textStartY,
      w: textWidth,
      h: Math.min(2.5, contentH - (textStartY - contentStartY)),
      props: {
        content: bulletContent,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'top',
        lineSpacingMultiple: 1.5,
      } as TextProps,
      semantic: {
        role: 'body_text',
        weight: 'secondary',
      },
      spatial: {
        zone: textZone,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.65,
        reading_order: readingOrder++,
      },
    });
    textStartY += 2.5;
  }

  // Features as cards (if provided)
  if (slide.features && slide.features.length > 0) {
    const featureCount = Math.min(slide.features.length, 3);
    const featureH = 0.8;
    const availableH = contentH - (textStartY - contentStartY);
    const featureGap = GAP.SM;

    for (let i = 0; i < featureCount; i++) {
      const feature = slide.features[i];
      const featureY = textStartY + i * (featureH + featureGap);

      if (featureY + featureH > contentStartY + contentH) break;

      // Feature card background
      elements.push({
        id: id(),
        type: 'shape',
        x: textX,
        y: featureY,
        w: textWidth,
        h: featureH,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.cardBg,
          rectRadius: borderRadius * 0.5,
        } as ShapeProps,
        semantic: {
          role: 'background_shape',
          weight: 'decorative',
          group_id: 'features',
          group_position: i + 1,
          group_total: featureCount,
        },
      });

      // Accent bar
      elements.push({
        id: id(),
        type: 'shape',
        x: textX,
        y: featureY,
        w: 0.04,
        h: featureH,
        props: {
          shape: 'RECTANGLE',
          fill: P.accent,
        } as ShapeProps,
        semantic: {
          role: 'decorative',
          weight: 'decorative',
        },
      });

      // Feature title
      elements.push({
        id: id(),
        type: 'text',
        x: textX + 0.15,
        y: featureY + 0.1,
        w: textWidth - 0.25,
        h: 0.3,
        props: {
          content: feature.title,
          fontSize: TYPE_SCALE.body,
          fontFace: F.body,
          color: P.text,
          bold: true,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'feature',
          weight: 'secondary',
          group_id: 'features',
        },
        hierarchy: {
          depth: 2,
          visual_priority: 0.6,
          reading_order: readingOrder++,
        },
      });

      // Feature body
      if (feature.body) {
        elements.push({
          id: id(),
          type: 'text',
          x: textX + 0.15,
          y: featureY + 0.4,
          w: textWidth - 0.25,
          h: 0.3,
          props: {
            content: feature.body,
            fontSize: TYPE_SCALE.body_small,
            fontFace: F.body,
            color: P.textMuted,
            align: 'left',
            valign: 'top',
          } as TextProps,
          semantic: {
            role: 'body_text',
            weight: 'tertiary',
            group_id: 'features',
          },
        });
      }
    }
  }

  return elements;
}
