import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  StatNumberProps,
  CardProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { BORDER_RADIUS } from '../../design-system/brand-tokens.js';
import { weightedSplit, SPLIT_RATIOS } from '../algorithms/weighted-split.js';
import { verticalStack } from '../algorithms/vertical-stack.js';

/**
 * Compose a two-column layout.
 *
 * Structure:
 * - Title at top
 * - Left zone (55-60%): Text content, body, cards
 * - Right zone (40-45%): Visual - stat, image, icon cluster
 */
export function composeTwoColumn(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F, brand_tokens: B } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  const borderRadius = BORDER_RADIUS[B.border_radius];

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

  // Calculate column zones
  const contentStartY = SLIDE.BODY_START_Y;
  const contentH = SLIDE.H - contentStartY - SLIDE.MARGIN;
  const split = weightedSplit(SPLIT_RATIOS.CONTENT_HEAVY, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.LG);

  // LEFT COLUMN: Text content
  let leftReadingOrder = 2;

  // Left column bullets (if provided via left.bullets)
  const leftBullets = slide.left?.bullets;
  if (leftBullets && leftBullets.length > 0) {
    const bulletContent = leftBullets.map(b => `• ${b}`).join('\n');
    elements.push({
      id: id(),
      type: 'text',
      x: split.left.x,
      y: contentStartY,
      w: split.left.w,
      h: 2.5,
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
        zone: 'left',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: leftReadingOrder++,
      },
    });
  }

  // Body text
  if (slide.body && !leftBullets) {
    elements.push({
      id: id(),
      type: 'text',
      x: split.left.x,
      y: contentStartY,
      w: split.left.w,
      h: 1.5,
      props: {
        content: slide.body,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'top',
        lineSpacingMultiple: 1.3,
      } as TextProps,
      semantic: {
        role: 'body_text',
        weight: 'secondary',
      },
      spatial: {
        zone: 'left',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: leftReadingOrder++,
      },
    });
  }

  // Cards (if present)
  if (slide.cards && slide.cards.length > 0) {
    const cardCount = Math.min(slide.cards.length, 3);
    const cardH = 0.9;
    const cardStartY = slide.body ? contentStartY + 1.7 : contentStartY;
    const cardPositions = verticalStack(
      Array(cardCount).fill(cardH),
      cardStartY,
      GAP.SM
    );

    for (let i = 0; i < cardCount; i++) {
      const card = slide.cards[i];
      const pos = cardPositions[i];

      // Card background
      elements.push({
        id: id(),
        type: 'shape',
        x: split.left.x,
        y: pos.y,
        w: split.left.w,
        h: pos.h,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.cardBg,
          rectRadius: borderRadius,
        } as ShapeProps,
        semantic: {
          role: 'background_shape',
          weight: 'decorative',
          group_id: 'left_cards',
          group_position: i + 1,
          group_total: cardCount,
        },
      });

      // Card accent bar
      elements.push({
        id: id(),
        type: 'shape',
        x: split.left.x,
        y: pos.y,
        w: 0.05,
        h: pos.h,
        props: {
          shape: 'RECTANGLE',
          fill: card.accent || P.accent,
        } as ShapeProps,
        semantic: {
          role: 'decorative',
          weight: 'decorative',
        },
      });

      // Card title
      elements.push({
        id: id(),
        type: 'text',
        x: split.left.x + 0.15,
        y: pos.y + 0.1,
        w: split.left.w - 0.25,
        h: 0.35,
        props: {
          content: card.title,
          fontSize: TYPE_SCALE.body,
          fontFace: F.body,
          color: P.text,
          bold: true,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'card_title',
          weight: 'secondary',
          group_id: 'left_cards',
        },
        hierarchy: {
          depth: 2,
          visual_priority: 0.7,
          reading_order: leftReadingOrder++,
        },
      });

      // Card body
      if (card.body) {
        elements.push({
          id: id(),
          type: 'text',
          x: split.left.x + 0.15,
          y: pos.y + 0.45,
          w: split.left.w - 0.25,
          h: 0.35,
          props: {
            content: card.body,
            fontSize: TYPE_SCALE.body_small,
            fontFace: F.body,
            color: P.textMuted,
            align: 'left',
            valign: 'top',
          } as TextProps,
          semantic: {
            role: 'card_body',
            weight: 'tertiary',
            group_id: 'left_cards',
          },
        });
      }
    }
  }

  // RIGHT COLUMN: Visual content
  const rightCenterY = contentStartY + contentH / 2;

  // Right column bullets (if provided via right.bullets)
  const rightBullets = slide.right?.bullets;
  if (rightBullets && rightBullets.length > 0) {
    const bulletContent = rightBullets.map(b => `• ${b}`).join('\n');
    elements.push({
      id: id(),
      type: 'text',
      x: split.right.x,
      y: contentStartY,
      w: split.right.w,
      h: 2.5,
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
        zone: 'right',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: leftReadingOrder++,
      },
    });
  }

  // Stats (primary right-side content)
  if (slide.stats && slide.stats.length > 0 && !rightBullets) {
    const stat = slide.stats[0];
    const statH = 2.0;

    elements.push({
      id: id(),
      type: 'stat_number',
      x: split.right.x,
      y: rightCenterY - statH / 2,
      w: split.right.w,
      h: statH,
      props: {
        value: stat.value,
        label: stat.label,
        valueColor: P.accent,
        labelColor: P.textMuted,
        valueSize: TYPE_SCALE.hero,
        labelSize: TYPE_SCALE.body,
      } as StatNumberProps,
      semantic: {
        role: 'hero_stat',
        weight: 'primary',
      },
      spatial: {
        zone: 'right',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.9,
        reading_order: leftReadingOrder++,
      },
    });

    // Additional stats below (if more than 1)
    if (slide.stats.length > 1) {
      const additionalStats = slide.stats.slice(1, 3);
      const smallStatH = 0.8;
      const smallStatY = rightCenterY + statH / 2 + GAP.MD;

      for (let i = 0; i < additionalStats.length; i++) {
        const s = additionalStats[i];
        elements.push({
          id: id(),
          type: 'stat_number',
          x: split.right.x + (i * (split.right.w / 2 + GAP.XS)),
          y: smallStatY,
          w: split.right.w / 2 - GAP.XS,
          h: smallStatH,
          props: {
            value: s.value,
            label: s.label,
            valueColor: P.text,
            labelColor: P.textMuted,
            valueSize: TYPE_SCALE.h3,
            labelSize: TYPE_SCALE.label,
          } as StatNumberProps,
          semantic: {
            role: 'supporting_stat',
            weight: 'tertiary',
            group_id: 'right_stats',
            group_position: i + 1,
            group_total: additionalStats.length,
          },
        });
      }
    }
  } else if (slide.features && slide.features.length > 0 && !rightBullets) {
    // Features as visual cards on the right
    // If only 1 feature, expand it to fill the zone
    // If 2-3 features, stack them vertically
    const featureCount = Math.min(slide.features.length, 3);

    if (featureCount === 1) {
      // Single feature - make it large and prominent
      const feature = slide.features[0];
      const featureH = 2.5;  // Larger card for single feature

      elements.push({
        id: id(),
        type: 'shape',
        x: split.right.x,
        y: rightCenterY - featureH / 2,
        w: split.right.w,
        h: featureH,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.cardBg,
          rectRadius: borderRadius,
        } as ShapeProps,
        semantic: {
          role: 'background_shape',
          weight: 'decorative',
        },
      });

      // Feature title
      elements.push({
        id: id(),
        type: 'text',
        x: split.right.x + 0.25,
        y: rightCenterY - featureH / 2 + 0.3,
        w: split.right.w - 0.5,
        h: 0.5,
        props: {
          content: feature.title,
          fontSize: TYPE_SCALE.h3,
          fontFace: F.header,
          color: P.text,
          bold: true,
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'card_title',
          weight: 'secondary',
        },
      });

      // Feature body
      elements.push({
        id: id(),
        type: 'text',
        x: split.right.x + 0.25,
        y: rightCenterY - featureH / 2 + 0.9,
        w: split.right.w - 0.5,
        h: featureH - 1.2,
        props: {
          content: feature.body,
          fontSize: TYPE_SCALE.body,
          fontFace: F.body,
          color: P.textMuted,
          align: 'center',
          valign: 'top',
          lineSpacingMultiple: 1.4,
        } as TextProps,
        semantic: {
          role: 'card_body',
          weight: 'tertiary',
        },
      });
    } else {
      // Multiple features - stack vertically
      const featureH = 0.9;
      const featurePositions = verticalStack(
        Array(featureCount).fill(featureH),
        contentStartY,
        GAP.SM
      );

      for (let i = 0; i < featureCount; i++) {
        const feature = slide.features[i];
        const pos = featurePositions[i];

        // Card background
        elements.push({
          id: id(),
          type: 'shape',
          x: split.right.x,
          y: pos.y,
          w: split.right.w,
          h: pos.h,
          props: {
            shape: 'ROUNDED_RECTANGLE',
            fill: P.cardBg,
            rectRadius: borderRadius,
          } as ShapeProps,
          semantic: {
            role: 'background_shape',
            weight: 'decorative',
            group_id: 'right_features',
            group_position: i + 1,
            group_total: featureCount,
          },
        });

        // Card title
        elements.push({
          id: id(),
          type: 'text',
          x: split.right.x + 0.15,
          y: pos.y + 0.1,
          w: split.right.w - 0.3,
          h: 0.35,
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
            role: 'card_title',
            weight: 'secondary',
            group_id: 'right_features',
          },
        });

        // Card body
        if (feature.body) {
          elements.push({
            id: id(),
            type: 'text',
            x: split.right.x + 0.15,
            y: pos.y + 0.45,
            w: split.right.w - 0.3,
            h: 0.35,
            props: {
              content: feature.body,
              fontSize: TYPE_SCALE.body_small,
              fontFace: F.body,
              color: P.textMuted,
              align: 'left',
              valign: 'top',
            } as TextProps,
            semantic: {
              role: 'card_body',
              weight: 'tertiary',
              group_id: 'right_features',
            },
          });
        }
      }
    }
  }

  return elements;
}
