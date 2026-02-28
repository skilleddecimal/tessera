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
 * Compose a pyramid layout.
 *
 * Structure:
 * - Title at top
 * - Pyramid with 3-5 levels
 * - Labels for each level
 */
export function composePyramid(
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

  // Get pyramid levels from levels, steps, features, or cards
  const levels = slide.levels ||
                 slide.steps?.map(s => ({ title: s.title || s.label, body: s.body || s.description })) ||
                 (slide.features && slide.features.length > 0 ? slide.features.map(f => ({ title: f.title, body: f.body })) : null) ||
                 slide.cards?.map(c => ({ title: c.title, body: c.body })) ||
                 [];

  const levelCount = Math.min(levels.length, 5);
  if (levelCount === 0) {
    return elements;
  }

  // Pyramid dimensions
  const pyramidX = SLIDE.MARGIN + 0.5;
  const pyramidY = 1.3;
  const pyramidW = SLIDE.CONTENT_W - 1;
  const pyramidH = 3.8;
  const levelH = pyramidH / levelCount;

  // Color gradient from dark (top) to light (bottom)
  const levelColors = [
    P.accent,
    P.secondary,
    P.success,
    P.warning,
    P.textMuted,
  ];

  for (let i = 0; i < levelCount; i++) {
    const level = levels[i];
    const levelY = pyramidY + (i * levelH);

    // Calculate trapezoid width (narrower at top)
    const topRatio = (i / levelCount);
    const bottomRatio = ((i + 1) / levelCount);
    const topW = pyramidW * (1 - topRatio * 0.8);
    const bottomW = pyramidW * (1 - bottomRatio * 0.8);
    const topX = pyramidX + (pyramidW - topW) / 2;
    const bottomX = pyramidX + (pyramidW - bottomW) / 2;

    // We'll approximate the trapezoid with a rectangle (pptxgenjs limitation)
    // Use the average width
    const avgW = (topW + bottomW) / 2;
    const avgX = (topX + bottomX) / 2;

    const levelColor = levelColors[i % levelColors.length];

    // Level shape - use larger gap to prevent overlap
    const levelGap = 0.15;
    const levelShapeH = Math.max(0.3, levelH - levelGap);
    elements.push({
      id: id(),
      type: 'shape',
      x: avgX,
      y: levelY,
      w: Math.max(0.5, avgW),
      h: levelShapeH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: levelColor,
        rectRadius: 0.03,
      } as ShapeProps,
      semantic: {
        role: 'pyramid_level',
        weight: i === 0 ? 'primary' : 'secondary',
        group_id: 'levels',
        group_position: i + 1,
        group_total: levelCount,
      },
    });

    // Level title
    const titleW = Math.max(0.5, avgW - 0.3);
    elements.push({
      id: id(),
      type: 'text',
      x: avgX + 0.15,
      y: levelY + (levelShapeH) / 2 - 0.2,
      w: titleW,
      h: 0.4,
      props: {
        content: level.title,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: i < 2 ? 'FFFFFF' : P.text,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'level_title',
        weight: 'secondary',
        group_id: 'levels',
        group_position: i + 1,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 1 - (i * 0.15),
        reading_order: i + 2,
      },
    });

    // Level description (optional, if space permits)
    if (level.body && levelH > 0.8) {
      elements.push({
        id: id(),
        type: 'text',
        x: avgX + 0.15,
        y: levelY + (levelShapeH) / 2 + 0.15,
        w: titleW,
        h: 0.35,
        props: {
          content: level.body,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: i < 2 ? 'FFFFFF' : P.textMuted,
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: {
          role: 'level_description',
          weight: 'tertiary',
          group_id: 'levels',
          group_position: i + 1,
        },
      });
    }
  }

  return elements;
}
