import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  ShapeProps,
  TextProps,
  TagPillProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { equalDistribute } from '../algorithms/equal-distribute.js';

/**
 * Compose a title slide layout.
 *
 * Structure:
 * - Top accent line (decorative)
 * - Decorative circle (top-right)
 * - Main title (large, bold)
 * - Subtitle (smaller, muted)
 * - Tag pills (optional, bottom area)
 * - Bottom accent line (decorative)
 */
export function composeTitleSlide(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Title/closing slides use dark backgrounds - always white text
  const titleColor = 'FFFFFF';
  const subtitleColor = 'E2E8F0';

  // ELEMENT 1: Top accent line
  elements.push({
    id: id(),
    type: 'shape',
    x: 0,
    y: 0,
    w: SLIDE.W,
    h: 0.06,
    props: {
      shape: 'RECTANGLE',
      fill: P.accent,
      opacity: 0.4,
    } as ShapeProps,
    semantic: {
      role: 'decorative',
      weight: 'decorative',
    },
  });

  // ELEMENT 2: Decorative circle (top-right)
  elements.push({
    id: id(),
    type: 'shape',
    x: 7.5,
    y: -0.8,
    w: 4,
    h: 4,
    props: {
      shape: 'OVAL',
      fill: P.accent,
      opacity: 0.08,
    } as ShapeProps,
    semantic: {
      role: 'decorative',
      weight: 'decorative',
    },
  });

  // ELEMENT 3: Main title
  const titleContent = slide.title || meta.title;
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: 0.8,
    w: 7.0,
    h: 2.2,
    props: {
      content: titleContent,
      fontSize: TYPE_SCALE.hero,
      fontFace: F.header,
      color: titleColor,
      bold: true,
      align: 'left',
      valign: 'top',
      lineSpacingMultiple: 0.9,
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

  // ELEMENT 4: Subtitle
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 3.0,
      w: 6.5,
      h: 0.6,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: subtitleColor,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'subtitle',
        weight: 'secondary',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.7,
        reading_order: 2,
      },
    });
  }

  // ELEMENT 5–N: Tag pills (if features exist, use as tags)
  if (slide.features && slide.features.length > 0) {
    const tagColors = [P.accent, P.success, P.warning, P.danger];
    const tagCount = Math.min(slide.features.length, 4);
    const tagWidth = 1.8;
    const tagY = 4.2;

    const positions = equalDistribute(tagCount, SLIDE.MARGIN, tagCount * tagWidth + (tagCount - 1) * GAP.SM, GAP.SM);

    for (let i = 0; i < tagCount; i++) {
      const feature = slide.features[i];
      elements.push({
        id: id(),
        type: 'tag_pill',
        x: positions[i].x,
        y: tagY,
        w: tagWidth,
        h: 0.35,
        props: {
          text: feature.title,
          borderColor: tagColors[i % tagColors.length],
          textColor: P.text,
          fill: 'transparent',
        } as TagPillProps,
        semantic: {
          role: 'feature',
          weight: 'tertiary',
          group_id: 'tags',
          group_position: i + 1,
          group_total: tagCount,
        },
      });
    }
  }

  // ELEMENT N+1: Bottom accent line
  elements.push({
    id: id(),
    type: 'shape',
    x: 0,
    y: SLIDE.H - 0.06,
    w: SLIDE.W,
    h: 0.06,
    props: {
      shape: 'RECTANGLE',
      fill: P.accent,
      opacity: 0.4,
    } as ShapeProps,
    semantic: {
      role: 'decorative',
      weight: 'decorative',
    },
  });

  return elements;
}
