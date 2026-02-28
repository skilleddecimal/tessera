import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  StatNumberProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { gridLayout } from '../algorithms/grid-layout.js';

/**
 * Compose a stat callout quad layout.
 *
 * Structure:
 * - Title at top
 * - 2x2 grid of stat blocks
 */
export function composeStatCalloutQuad(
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

  // ELEMENTS 3-6: 2x2 stat grid
  const stats = slide.stats || [];
  const statCount = Math.min(stats.length, 4);

  if (statCount > 0) {
    const gridY = 1.5;
    const gridH = 3.2;
    const positions = gridLayout(
      2, 2,
      SLIDE.MARGIN, gridY,
      SLIDE.CONTENT_W, gridH,
      GAP.MD, GAP.SM
    );

    for (let i = 0; i < Math.min(4, stats.length); i++) {
      const stat = stats[i];
      const pos = positions[i];

      elements.push({
        id: id(),
        type: 'stat_number',
        x: pos.x,
        y: pos.y,
        w: pos.w,
        h: pos.h,
        props: {
          value: stat.value,
          label: stat.label,
          valueColor: i === 0 ? P.accent : P.text,
          labelColor: P.textMuted,
          valueSize: TYPE_SCALE.stat_medium,
          labelSize: TYPE_SCALE.label,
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
          visual_priority: i === 0 ? 1.0 : 0.75,
          reading_order: i + 2,
        },
      });
    }
  }

  return elements;
}
