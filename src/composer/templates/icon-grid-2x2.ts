import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  IconCircleProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { gridLayout } from '../algorithms/grid-layout.js';

/**
 * Compose a 2x2 icon grid layout.
 *
 * Structure:
 * - Title at top
 * - 2x2 grid of icon + title + description blocks
 */
export function composeIconGrid2x2(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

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

  // ELEMENT 2: Subtitle (optional)
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: SLIDE.SUBTITLE_Y,
      w: SLIDE.CONTENT_W,
      h: 0.4,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'subtitle',
        weight: 'secondary',
      },
    });
  }

  // ELEMENTS 3+: 2x2 feature grid
  const features = slide.features || [];
  const featureCount = Math.min(features.length, 4);

  if (featureCount > 0) {
    const gridY = 1.5;
    const gridH = 3.5;
    const positions = gridLayout(
      2, 2,
      SLIDE.MARGIN, gridY,
      SLIDE.CONTENT_W, gridH,
      GAP.LG, GAP.MD
    );

    for (let i = 0; i < featureCount; i++) {
      const feature = features[i];
      const pos = positions[i];
      const iconSize = 0.6;

      // Background card
      elements.push({
        id: id(),
        type: 'shape',
        x: pos.x,
        y: pos.y,
        w: pos.w,
        h: pos.h,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.cardBg,
          rectRadius: 0.08,
        } as ShapeProps,
        semantic: {
          role: 'container',
          weight: 'decorative',
          group_id: 'features',
          group_position: i + 1,
        },
      });

      // Icon circle
      elements.push({
        id: id(),
        type: 'icon_circle',
        x: pos.x + 0.2,
        y: pos.y + 0.2,
        w: iconSize,
        h: iconSize,
        props: {
          icon: feature.icon || 'FaStar',
          bgColor: P.accent,
          iconColor: 'FFFFFF',
        } as IconCircleProps,
        semantic: {
          role: 'icon',
          weight: 'secondary',
          group_id: 'features',
          group_position: i + 1,
        },
      });

      // Feature title - ensure it stays within card bounds
      const textW = Math.max(0.5, pos.w - 0.4);
      const titleY = pos.y + iconSize + 0.3;
      const maxTitleY = pos.y + pos.h - 0.8; // Leave room for description
      elements.push({
        id: id(),
        type: 'text',
        x: pos.x + 0.2,
        y: Math.min(titleY, maxTitleY),
        w: textW,
        h: 0.4,
        props: {
          content: feature.title,
          fontSize: TYPE_SCALE.body,
          fontFace: F.header,
          color: P.text,
          bold: true,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'item_title',
          weight: 'secondary',
          group_id: 'features',
          group_position: i + 1,
        },
        hierarchy: {
          depth: 1,
          visual_priority: 0.8,
          reading_order: (i * 2) + 2,
        },
      });

      // Feature description - ensure it stays within card bounds
      if (feature.body) {
        const descY = Math.min(titleY, maxTitleY) + 0.4;
        const descMaxH = pos.y + pos.h - descY - 0.1;
        const descH = Math.max(0.2, Math.min(descMaxH, pos.h - iconSize - 0.9));
        elements.push({
          id: id(),
          type: 'text',
          x: pos.x + 0.2,
          y: descY,
          w: textW,
          h: descH,
          props: {
            content: feature.body,
            fontSize: TYPE_SCALE.body_small,
            fontFace: F.body,
            color: P.textMuted,
            align: 'left',
            valign: 'top',
          } as TextProps,
          semantic: {
            role: 'item_description',
            weight: 'tertiary',
            group_id: 'features',
            group_position: i + 1,
          },
        });
      }
    }
  }

  return elements;
}
