import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  StatNumberProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { BORDER_RADIUS, SHADOW_PRESETS } from '../../design-system/brand-tokens.js';
import { equalDistribute } from '../algorithms/equal-distribute.js';

/**
 * Compose a stat callout triple layout.
 *
 * Structure:
 * - Title at top
 * - Three equal-width stat blocks (value + label)
 * - Optional bottom bar with supporting metrics
 */
export function composeStatCalloutTriple(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F, brand_tokens: B } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;
  const borderRadius = BORDER_RADIUS[B?.border_radius || 'soft'];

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

  // ELEMENTS 3-5: Three stat blocks with card backgrounds
  const stats = slide.stats || [];
  const statCount = Math.min(stats.length, 3);

  if (statCount > 0) {
    const statY = 1.8;
    const statH = 2.0;
    const cardPadding = 0.15;
    const positions = equalDistribute(3, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.MD);

    for (let i = 0; i < 3; i++) {
      const stat = stats[i];
      if (!stat) continue;

      const pos = positions[i];

      // Card background for each stat
      elements.push({
        id: id(),
        type: 'shape',
        x: pos.x,
        y: statY - cardPadding,
        w: pos.w,
        h: statH + cardPadding * 2,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.cardBg || '#F7FAFC',
          rectRadius: borderRadius,
        } as ShapeProps,
        semantic: {
          role: 'container',
          weight: 'decorative',
          group_id: 'stat_cards',
          group_position: i + 1,
          group_total: 3,
        },
      });

      // Stat value (large number)
      elements.push({
        id: id(),
        type: 'stat_number',
        x: pos.x,
        y: statY,
        w: pos.w,
        h: statH,
        props: {
          value: stat.value,
          label: stat.label,
          valueColor: P.accent,
          labelColor: P.textMuted,
          valueSize: TYPE_SCALE.stat_large,
          labelSize: TYPE_SCALE.body_small,
        } as StatNumberProps,
        semantic: {
          role: i === 0 ? 'hero_stat' : 'supporting_stat',
          weight: i === 0 ? 'primary' : 'secondary',
          group_id: 'stats',
          group_position: i + 1,
          group_total: statCount,
        },
        hierarchy: {
          depth: 1,
          visual_priority: i === 0 ? 1.0 : 0.8,
          reading_order: i + 2,
        },
      });
    }
  }

  // OPTIONAL: Bottom supporting metrics bar (if more than 3 stats)
  if (stats.length > 3) {
    const supportingStats = stats.slice(3, 7); // Max 4 additional
    const supportY = 4.2;
    const supportH = 0.8;
    const supportPositions = equalDistribute(
      supportingStats.length,
      SLIDE.MARGIN,
      SLIDE.CONTENT_W,
      GAP.SM
    );

    // Divider line
    elements.push({
      id: id(),
      type: 'shape',
      x: SLIDE.MARGIN,
      y: supportY - 0.15,
      w: SLIDE.CONTENT_W,
      h: 0.01,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
        opacity: 0.3,
      } as ShapeProps,
      semantic: {
        role: 'section_divider',
        weight: 'decorative',
      },
    });

    for (let i = 0; i < supportingStats.length; i++) {
      const stat = supportingStats[i];
      const pos = supportPositions[i];

      elements.push({
        id: id(),
        type: 'stat_number',
        x: pos.x,
        y: supportY,
        w: pos.w,
        h: supportH,
        props: {
          value: stat.value,
          label: stat.label,
          valueColor: P.text,
          labelColor: P.textMuted,
          valueSize: TYPE_SCALE.h3,
          labelSize: TYPE_SCALE.micro,
        } as StatNumberProps,
        semantic: {
          role: 'supporting_stat',
          weight: 'tertiary',
          group_id: 'supporting_stats',
          group_position: i + 1,
          group_total: supportingStats.length,
        },
      });
    }
  }

  return elements;
}
