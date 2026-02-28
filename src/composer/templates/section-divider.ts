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
 * Compose a section divider slide.
 */
export function composeSectionDivider(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Full background accent
  elements.push({
    id: id(),
    type: 'shape',
    x: 0,
    y: 0,
    w: SLIDE.WIDTH,
    h: SLIDE.HEIGHT,
    props: { shape: 'RECTANGLE', fill: P.primary } as ShapeProps,
    semantic: { role: 'background', weight: 'decorative' },
  });

  // Section number (optional)
  if (slide.sectionNumber) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN,
      y: 1.5,
      w: SLIDE.CONTENT_W,
      h: 0.8,
      props: {
        content: `0${slide.sectionNumber}`,
        fontSize: 72,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'bottom',
        opacity: 0.3,
      } as TextProps,
      semantic: { role: 'section_number', weight: 'decorative' },
    });
  }

  // Section title
  elements.push({
    id: id(),
    type: 'text',
    x: SLIDE.MARGIN,
    y: 2.3,
    w: SLIDE.CONTENT_W,
    h: 1.0,
    props: {
      content: slide.title || 'Section Title',
      fontSize: TYPE_SCALE.display,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'section_title', weight: 'primary' },
    hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
  });

  // Subtitle/description
  if (slide.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: SLIDE.MARGIN + 1,
      y: 3.4,
      w: SLIDE.CONTENT_W - 2,
      h: 0.6,
      props: {
        content: slide.subtitle,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: 'FFFFFF',
        align: 'center',
        valign: 'top',
        opacity: 0.8,
      } as TextProps,
      semantic: { role: 'section_description', weight: 'secondary' },
    });
  }

  // Decorative line
  elements.push({
    id: id(),
    type: 'shape',
    x: SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 1,
    y: 4.2,
    w: 2,
    h: 0.05,
    props: { shape: 'RECTANGLE', fill: P.accent } as ShapeProps,
    semantic: { role: 'decorative_line', weight: 'decorative' },
  });

  return elements;
}
