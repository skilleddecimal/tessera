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

/**
 * Compose a stat callout single layout.
 *
 * Structure:
 * - Large hero stat centered
 * - Supporting text below
 * - Optional decorative elements
 */
export function composeStatCalloutSingle(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // ELEMENT 1: Decorative background shape
  elements.push({
    id: id(),
    type: 'shape',
    x: SLIDE.MARGIN + 2,
    y: 1.0,
    w: SLIDE.CONTENT_W - 4,
    h: 3.5,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      opacity: 0.5,
      rectRadius: 0.15,
    } as ShapeProps,
    semantic: {
      role: 'container',
      weight: 'decorative',
    },
  });

  // Get the primary stat
  const stats = slide.stats || [];
  const heroStat = stats[0];

  if (heroStat) {
    // ELEMENT 2: Hero stat value (very large)
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 1.4,
      w: SLIDE.CONTENT_W,
      h: 1.8,
      props: {
        content: heroStat.value,
        fontSize: TYPE_SCALE.stat_hero,
        fontFace: F.header,
        color: P.accent,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'hero_stat',
        weight: 'primary',
      },
      hierarchy: {
        depth: 0,
        visual_priority: 1.0,
        reading_order: 1,
      },
    });

    // ELEMENT 3: Hero stat label (body size, muted - NOT h2)
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 3.2,
      w: SLIDE.CONTENT_W,
      h: 0.5,
      props: {
        content: heroStat.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'stat_label',
        weight: 'secondary',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: 2,
      },
    });
  }

  // ELEMENT 4: Title (below the stat)
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 4.2,
      w: SLIDE.CONTENT_W,
      h: 0.5,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'slide_title',
        weight: 'secondary',
      },
    });
  }

  // ELEMENT 5: Supporting body text
  if (slide.body) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 1.5,
      y: 4.7,
      w: SLIDE.CONTENT_W - 3,
      h: 0.6,
      props: {
        content: slide.body,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'body_text',
        weight: 'tertiary',
      },
    });
  }

  return elements;
}
