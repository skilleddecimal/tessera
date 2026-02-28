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
 * Compose a screenshot with annotations layout.
 *
 * Structure:
 * - Title at top
 * - Large screenshot placeholder in center
 * - Numbered callouts pointing to features
 * - Annotation labels on the side
 */
export function composeScreenshotAnnotated(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  // Title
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
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  // Screenshot placeholder dimensions
  const screenshotX = SLIDE.MARGIN;
  const screenshotY = 1.3;
  const screenshotW = 5.5;
  const screenshotH = 3.5;

  // Screenshot frame
  elements.push({
    id: id(),
    type: 'shape',
    x: screenshotX,
    y: screenshotY,
    w: screenshotW,
    h: screenshotH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.08,
      line: { color: P.textMuted, width: 2 },
    } as ShapeProps,
    semantic: { role: 'image_placeholder', weight: 'secondary' },
  });

  // Browser/window chrome
  elements.push({
    id: id(),
    type: 'shape',
    x: screenshotX,
    y: screenshotY,
    w: screenshotW,
    h: 0.35,
    props: {
      shape: 'RECTANGLE',
      fill: P.primary,
      opacity: 0.1,
    } as ShapeProps,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  // Window dots
  const dotColors = [P.danger, P.warning, P.success];
  dotColors.forEach((color, i) => {
    elements.push({
      id: id(),
      type: 'shape',
      x: screenshotX + 0.2 + i * 0.25,
      y: screenshotY + 0.12,
      w: 0.12,
      h: 0.12,
      props: {
        shape: 'OVAL',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'decorative_element', weight: 'decorative' },
    });
  });

  // Screenshot placeholder text
  elements.push({
    id: id(),
    type: 'text',
    x: screenshotX + screenshotW / 2 - 1.0,
    y: screenshotY + screenshotH / 2 - 0.3,
    w: 2.0,
    h: 0.6,
    props: {
      content: '📷 Screenshot',
      fontSize: TYPE_SCALE.h3,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'placeholder_text', weight: 'decorative' },
  });

  // Get annotations from features or use defaults
  const defaultAnnotations = [
    { title: 'Navigation', body: 'Main menu with quick access' },
    { title: 'Dashboard', body: 'Real-time metrics overview' },
    { title: 'Actions', body: 'Primary call-to-action buttons' },
    { title: 'Settings', body: 'Configuration options' },
  ];

  const annotations = slide.features || defaultAnnotations;

  // Annotation positions on the screenshot
  const calloutPositions = [
    { x: screenshotX + 1.0, y: screenshotY + 0.6 },
    { x: screenshotX + screenshotW - 1.5, y: screenshotY + 1.2 },
    { x: screenshotX + 1.5, y: screenshotY + screenshotH - 1.0 },
    { x: screenshotX + screenshotW - 1.0, y: screenshotY + screenshotH - 0.8 },
  ];

  // Annotations panel on the right
  const annotationX = screenshotX + screenshotW + GAP.MD;
  const annotationW = SLIDE.CONTENT_W - screenshotW - GAP.MD;
  const annotationStartY = screenshotY;
  const annotationH = 0.75;

  annotations.slice(0, 4).forEach((annotation, i) => {
    const calloutPos = calloutPositions[i % calloutPositions.length];
    const annotY = annotationStartY + i * (annotationH + GAP.SM);
    const color = i % 2 === 0 ? P.accent : P.primary;

    // Callout circle on screenshot
    elements.push({
      id: id(),
      type: 'shape',
      x: calloutPos.x,
      y: calloutPos.y,
      w: 0.4,
      h: 0.4,
      props: {
        shape: 'OVAL',
        fill: color,
        line: { color: 'FFFFFF', width: 2 },
      } as ShapeProps,
      semantic: { role: 'badge', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: calloutPos.x,
      y: calloutPos.y,
      w: 0.4,
      h: 0.4,
      props: {
        content: String(i + 1),
        fontSize: 14,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'badge_text', weight: 'secondary' },
    });

    // Annotation card
    elements.push({
      id: id(),
      type: 'shape',
      x: annotationX,
      y: annotY,
      w: annotationW,
      h: annotationH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.06,
        line: { color: color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'content_card', weight: 'secondary' },
    });

    // Number badge
    elements.push({
      id: id(),
      type: 'shape',
      x: annotationX + 0.1,
      y: annotY + 0.15,
      w: 0.35,
      h: 0.35,
      props: {
        shape: 'OVAL',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'badge', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: annotationX + 0.1,
      y: annotY + 0.15,
      w: 0.35,
      h: 0.35,
      props: {
        content: String(i + 1),
        fontSize: 12,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'badge_text', weight: 'secondary' },
    });

    // Annotation title
    elements.push({
      id: id(),
      type: 'text',
      x: annotationX + 0.55,
      y: annotY + 0.1,
      w: annotationW - 0.7,
      h: 0.3,
      props: {
        content: annotation.title,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'card_title', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Annotation description
    if (annotation.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: annotationX + 0.55,
        y: annotY + 0.4,
        w: annotationW - 0.7,
        h: 0.3,
        props: {
          content: annotation.body,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'card_body', weight: 'tertiary' },
      });
    }
  });

  return elements;
}
