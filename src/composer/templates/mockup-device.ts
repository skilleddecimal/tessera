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
 * Compose a device mockup layout.
 *
 * Structure:
 * - Title at top
 * - Phone or laptop device frame with screen content
 * - Feature callouts on the side
 */
export function composeMockupDevice(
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
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'slide_title', weight: 'primary' },
      hierarchy: { depth: 0, visual_priority: 1.0, reading_order: 1 },
    });
  }

  // Phone mockup dimensions
  const phoneW = 2.0;
  const phoneH = 4.0;
  const phoneX = SLIDE.MARGIN + 1.0;
  const phoneY = 1.1;
  const screenPadding = 0.12;
  const cornerRadius = 0.25;

  // Phone outer frame
  elements.push({
    id: id(),
    type: 'shape',
    x: phoneX,
    y: phoneY,
    w: phoneW,
    h: phoneH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: '1A1A1A',
      rectRadius: cornerRadius,
    } as ShapeProps,
    semantic: { role: 'decorative_element', weight: 'secondary' },
  });

  // Phone screen
  elements.push({
    id: id(),
    type: 'shape',
    x: phoneX + screenPadding,
    y: phoneY + screenPadding + 0.25,
    w: phoneW - screenPadding * 2,
    h: phoneH - screenPadding * 2 - 0.5,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.15,
    } as ShapeProps,
    semantic: { role: 'image_placeholder', weight: 'secondary' },
  });

  // Notch
  elements.push({
    id: id(),
    type: 'shape',
    x: phoneX + phoneW / 2 - 0.35,
    y: phoneY + screenPadding + 0.05,
    w: 0.7,
    h: 0.15,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: '1A1A1A',
      rectRadius: 0.07,
    } as ShapeProps,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  // Home indicator
  elements.push({
    id: id(),
    type: 'shape',
    x: phoneX + phoneW / 2 - 0.4,
    y: phoneY + phoneH - 0.2,
    w: 0.8,
    h: 0.06,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.textMuted,
      rectRadius: 0.03,
    } as ShapeProps,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  // App screenshot placeholder content
  const screenX = phoneX + screenPadding + 0.1;
  const screenY = phoneY + screenPadding + 0.45;
  const screenW = phoneW - screenPadding * 2 - 0.2;

  // Status bar
  elements.push({
    id: id(),
    type: 'text',
    x: screenX,
    y: screenY,
    w: screenW,
    h: 0.2,
    props: {
      content: '9:41',
      fontSize: 10,
      fontFace: F.body,
      color: P.text,
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  // App header
  elements.push({
    id: id(),
    type: 'shape',
    x: screenX,
    y: screenY + 0.3,
    w: screenW,
    h: 0.35,
    props: {
      shape: 'RECTANGLE',
      fill: P.primary,
    } as ShapeProps,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: screenX,
    y: screenY + 0.3,
    w: screenW,
    h: 0.35,
    props: {
      content: 'App Name',
      fontSize: 11,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'placeholder_text', weight: 'decorative' },
  });

  // Content placeholder lines
  for (let i = 0; i < 5; i++) {
    const lineW = screenW * (0.6 + Math.random() * 0.35);
    elements.push({
      id: id(),
      type: 'shape',
      x: screenX,
      y: screenY + 0.85 + i * 0.35,
      w: lineW,
      h: 0.12,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.textMuted,
        opacity: 0.3,
        rectRadius: 0.06,
      } as ShapeProps,
      semantic: { role: 'decorative_element', weight: 'decorative' },
    });
  }

  // Button placeholder
  elements.push({
    id: id(),
    type: 'shape',
    x: screenX + screenW / 2 - 0.6,
    y: screenY + 2.8,
    w: 1.2,
    h: 0.35,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.accent,
      rectRadius: 0.17,
    } as ShapeProps,
    semantic: { role: 'decorative_element', weight: 'decorative' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: screenX + screenW / 2 - 0.6,
    y: screenY + 2.8,
    w: 1.2,
    h: 0.35,
    props: {
      content: 'Action',
      fontSize: 10,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'placeholder_text', weight: 'decorative' },
  });

  // Feature callouts on the right
  const calloutX = phoneX + phoneW + GAP.LG;
  const calloutW = SLIDE.CONTENT_W - (calloutX - SLIDE.MARGIN);
  const calloutStartY = phoneY + 0.5;

  const defaultFeatures = [
    { title: 'Intuitive Design', body: 'Clean interface with easy navigation', icon: '✨' },
    { title: 'Fast Performance', body: 'Optimized for speed and responsiveness', icon: '⚡' },
    { title: 'Secure', body: 'End-to-end encryption for your data', icon: '🔒' },
    { title: 'Cross-Platform', body: 'Works on iOS and Android', icon: '📱' },
  ];

  const features = slide.features || defaultFeatures;
  const featureH = 0.8;

  features.slice(0, 4).forEach((feature, i) => {
    const featureY = calloutStartY + i * (featureH + GAP.SM);
    const color = i % 2 === 0 ? P.primary : P.accent;

    // Feature card
    elements.push({
      id: id(),
      type: 'shape',
      x: calloutX,
      y: featureY,
      w: calloutW,
      h: featureH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.06,
      } as ShapeProps,
      semantic: { role: 'content_card', weight: 'secondary' },
    });

    // Left accent
    elements.push({
      id: id(),
      type: 'shape',
      x: calloutX,
      y: featureY,
      w: 0.06,
      h: featureH,
      props: {
        shape: 'RECTANGLE',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'accent_bar', weight: 'decorative' },
    });

    // Icon
    elements.push({
      id: id(),
      type: 'text',
      x: calloutX + 0.2,
      y: featureY + 0.15,
      w: 0.5,
      h: 0.5,
      props: {
        content: feature.icon || '•',
        fontSize: 22,
        fontFace: F.body,
        color: color,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'icon', weight: 'decorative' },
    });

    // Feature title
    elements.push({
      id: id(),
      type: 'text',
      x: calloutX + 0.75,
      y: featureY + 0.1,
      w: calloutW - 0.9,
      h: 0.35,
      props: {
        content: feature.title,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'feature', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Feature description
    if (feature.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: calloutX + 0.75,
        y: featureY + 0.45,
        w: calloutW - 0.9,
        h: 0.3,
        props: {
          content: feature.body,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: P.textMuted,
          align: 'left',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'supporting_text', weight: 'tertiary' },
      });
    }

    // Connector line from phone to feature
    elements.push({
      id: id(),
      type: 'shape',
      x: phoneX + phoneW,
      y: featureY + featureH / 2 - 0.01,
      w: calloutX - (phoneX + phoneW),
      h: 0.02,
      props: {
        shape: 'RECTANGLE',
        fill: color,
        opacity: 0.4,
      } as ShapeProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });
  });

  return elements;
}
