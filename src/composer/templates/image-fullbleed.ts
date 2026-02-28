import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Compose a full-bleed image slide with overlay text.
 */
export function composeImageFullbleed(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Image placeholder (full slide)
  elements.push({
    id: id(),
    type: 'shape',
    x: 0,
    y: 0,
    w: SLIDE.WIDTH,
    h: SLIDE.HEIGHT,
    props: {
      shape: 'RECTANGLE',
      fill: P.primary,
      opacity: 0.8,
    } as ShapeProps,
    semantic: { role: 'image_placeholder', weight: 'secondary' },
  });

  // Gradient overlay for text readability
  elements.push({
    id: id(),
    type: 'shape',
    x: 0,
    y: SLIDE.HEIGHT * 0.5,
    w: SLIDE.WIDTH,
    h: SLIDE.HEIGHT * 0.5,
    props: {
      shape: 'RECTANGLE',
      fill: '000000',
      opacity: 0.4,
    } as ShapeProps,
    semantic: { role: 'overlay', weight: 'decorative' },
  });

  // Title
  if (slide.title) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 3.0,
      w: SLIDE.CONTENT_W,
      h: 0.8,
      props: {
        content: slide.title,
        fontSize: TYPE_SCALE.display,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  // Subtitle
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 1,
      y: 3.9,
      w: SLIDE.CONTENT_W - 2,
      h: 0.5,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.body,
        color: 'FFFFFF',
        align: 'center',
        valign: 'top',
        opacity: 0.9,
      } as TextProps,
      semantic: { role: 'subtitle', weight: 'secondary' },
    });
  }

  // Image icon placeholder
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 0.5,
    y: 1.5,
    w: 1,
    h: 1,
    props: {
      content: '🖼️',
      fontSize: 48,
      fontFace: F.body,
      color: 'FFFFFF',
      align: 'center',
      valign: 'middle',
      opacity: 0.5,
    } as TextProps,
    semantic: { role: 'image_icon', weight: 'decorative' },
  });

  return elements;
}
