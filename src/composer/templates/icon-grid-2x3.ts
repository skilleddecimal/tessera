import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  IconCircleProps,
} from '../../types/index.js';
import { SLIDE, GAP, ELEMENT_SIZES } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { gridLayout } from '../algorithms/grid-layout.js';

/**
 * Compose an icon grid 2x3 layout.
 *
 * Structure:
 * - Title at top
 * - 2 rows × 3 columns of feature blocks
 * - Each block: icon circle on left, title + description on right
 */
export function composeIconGrid2x3(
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
  let contentStartY: number = SLIDE.BODY_START_Y;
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
    contentStartY = SLIDE.BODY_START_Y + 0.2; // Extra space after subtitle
  }

  // Grid layout: 2 rows × 3 columns
  const features = slide.features || [];
  const featureCount = Math.min(features.length, 6);

  if (featureCount > 0) {
    const gridH = SLIDE.H - contentStartY - SLIDE.MARGIN;
    const cells = gridLayout(
      2, 3,
      SLIDE.MARGIN, contentStartY,
      SLIDE.CONTENT_W, gridH,
      GAP.MD, GAP.SM
    );

    // Default icons if not provided
    const defaultIcons = [
      'FaShieldAlt', 'FaChartLine', 'FaCogs',
      'FaLock', 'FaRocket', 'FaCheck'
    ];

    // Accent colors for variety
    const accentColors = [P.accent, P.success, P.warning, P.accent, P.success, P.warning];

    for (let i = 0; i < featureCount; i++) {
      const feature = features[i];
      const cell = cells[i];
      if (!cell) continue;

      const iconSize = ELEMENT_SIZES.ICON_CIRCLE_MD;
      const iconX = cell.x;
      const iconY = cell.y + (cell.h - iconSize) / 2 - 0.1;

      const textX = cell.x + iconSize + GAP.SM;
      const textW = cell.w - iconSize - GAP.SM;

      // Icon circle
      elements.push({
        id: id(),
        type: 'icon_circle',
        x: iconX,
        y: iconY,
        w: iconSize,
        h: iconSize,
        props: {
          icon: feature.icon || defaultIcons[i] || 'FaCircle',
          bgColor: accentColors[i % accentColors.length],
          iconColor: 'FFFFFF',
        } as IconCircleProps,
        semantic: {
          role: 'feature',
          weight: 'secondary',
          group_id: 'features',
          group_position: i + 1,
          group_total: featureCount,
        },
        spatial: {
          zone: cell.col < 1.5 ? 'left' : cell.col < 2.5 ? 'center' : 'right',
          row: cell.row,
          column: cell.col,
        },
      });

      // Feature title
      elements.push({
        id: id(),
        type: 'text',
        x: textX,
        y: cell.y + 0.15,
        w: textW,
        h: 0.4,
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
          visual_priority: 0.7,
          reading_order: i * 2 + 2,
        },
      });

      // Feature description
      const descH = Math.max(0.3, cell.h - 0.65);
      elements.push({
        id: id(),
        type: 'text',
        x: textX,
        y: cell.y + 0.55,
        w: Math.max(0.5, textW),
        h: descH,
        props: {
          content: feature.body,
          fontSize: TYPE_SCALE.body_small,
          fontFace: F.body,
          color: P.textMuted,
          align: 'left',
          valign: 'top',
          lineSpacingMultiple: 1.2,
        } as TextProps,
        semantic: {
          role: 'body_text',
          weight: 'tertiary',
          group_id: 'features',
        },
        hierarchy: {
          depth: 3,
          visual_priority: 0.5,
          reading_order: i * 2 + 3,
        },
      });
    }
  }

  return elements;
}
