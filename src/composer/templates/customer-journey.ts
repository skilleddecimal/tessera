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
 * Compose a customer journey map layout.
 *
 * Structure:
 * - Title at top
 * - Horizontal stages with icons
 * - Touchpoints and emotions per stage
 */
export function composeCustomerJourney(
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

  // Get journey stages
  const stages = slide.journeyStages || slide.steps?.map((s, i) => ({
    stage: s.title || s.label,
    touchpoint: s.description || s.body,
    emotion: i < 2 ? 'happy' : i < 4 ? 'neutral' : 'frustrated',
  })) || [
    { stage: 'Awareness', touchpoint: 'Social media, Ads', emotion: 'neutral' },
    { stage: 'Consideration', touchpoint: 'Website, Reviews', emotion: 'happy' },
    { stage: 'Purchase', touchpoint: 'Checkout, Payment', emotion: 'happy' },
    { stage: 'Delivery', touchpoint: 'Shipping, Tracking', emotion: 'neutral' },
    { stage: 'Support', touchpoint: 'Help desk, FAQ', emotion: 'frustrated' },
  ];

  const journeyY = 1.5;
  const stageW = (SLIDE.CONTENT_W - (stages.length - 1) * GAP.SM) / stages.length;
  const colors = [P.primary, P.accent, P.secondary, P.success, P.warning];
  const emotionIcons: Record<string, string> = {
    happy: '😊',
    neutral: '😐',
    frustrated: '😤',
    sad: '😢',
    excited: '🤩',
  };

  // Journey path line
  elements.push({
    id: id(),
    type: 'shape',
    x: SLIDE.MARGIN,
    y: journeyY + 0.8,
    w: SLIDE.CONTENT_W,
    h: 0.06,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.03,
    } as ShapeProps,
    semantic: { role: 'journey_path', weight: 'decorative' },
  });

  // Progress fill
  elements.push({
    id: id(),
    type: 'shape',
    x: SLIDE.MARGIN,
    y: journeyY + 0.8,
    w: SLIDE.CONTENT_W * 0.6,
    h: 0.06,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.accent,
      rectRadius: 0.03,
    } as ShapeProps,
    semantic: { role: 'journey_progress', weight: 'decorative' },
  });

  stages.forEach((stage, i) => {
    const stageX = SLIDE.MARGIN + i * (stageW + GAP.SM);
    const stageCenterX = stageX + stageW / 2;
    const color = colors[i % colors.length];

    // Stage circle on path
    elements.push({
      id: id(),
      type: 'shape',
      x: stageCenterX - 0.25,
      y: journeyY + 0.55,
      w: 0.5,
      h: 0.5,
      props: {
        shape: 'OVAL',
        fill: color,
        line: { color: 'FFFFFF', width: 3 },
      } as ShapeProps,
      semantic: { role: 'stage_marker', weight: 'secondary' },
    });

    // Stage number
    elements.push({
      id: id(),
      type: 'text',
      x: stageCenterX - 0.25,
      y: journeyY + 0.55,
      w: 0.5,
      h: 0.5,
      props: {
        content: String(i + 1),
        fontSize: 16,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'stage_number', weight: 'decorative' },
    });

    // Stage label above
    elements.push({
      id: id(),
      type: 'text',
      x: stageX,
      y: journeyY,
      w: stageW,
      h: 0.4,
      props: {
        content: stage.stage,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: color,
        bold: true,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'stage_label', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Touchpoint card below
    const cardY = journeyY + 1.3;
    const cardH = 1.6;

    elements.push({
      id: id(),
      type: 'shape',
      x: stageX,
      y: cardY,
      w: stageW,
      h: cardH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.08,
        line: { color: color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'touchpoint_card', weight: 'secondary' },
    });

    // Touchpoint label
    elements.push({
      id: id(),
      type: 'text',
      x: stageX + 0.1,
      y: cardY + 0.1,
      w: stageW - 0.2,
      h: 0.25,
      props: {
        content: 'Touchpoints',
        fontSize: 9,
        fontFace: F.header,
        color: P.textMuted,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'section_label', weight: 'tertiary' },
    });

    // Touchpoint content
    elements.push({
      id: id(),
      type: 'text',
      x: stageX + 0.1,
      y: cardY + 0.35,
      w: stageW - 0.2,
      h: 0.6,
      props: {
        content: stage.touchpoint,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.text,
        align: 'left',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'touchpoint_text', weight: 'tertiary' },
    });

    // Emotion indicator
    const emotion = stage.emotion || 'neutral';
    const emotionIcon = emotionIcons[emotion] || '😐';

    elements.push({
      id: id(),
      type: 'text',
      x: stageX + 0.1,
      y: cardY + cardH - 0.5,
      w: stageW - 0.2,
      h: 0.4,
      props: {
        content: emotionIcon,
        fontSize: 24,
        fontFace: F.body,
        color: P.text,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'emotion_indicator', weight: 'tertiary' },
    });
  });

  // Legend at bottom
  const legendY = journeyY + 3.2;
  const emotions = ['happy', 'neutral', 'frustrated'];
  const emotionLabels = ['Positive', 'Neutral', 'Negative'];

  emotions.forEach((emotion, i) => {
    const legendX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - 1.5 + i * 1.2;

    elements.push({
      id: id(),
      type: 'text',
      x: legendX,
      y: legendY,
      w: 1.2,
      h: 0.35,
      props: {
        content: `${emotionIcons[emotion]} ${emotionLabels[i]}`,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'legend_item', weight: 'tertiary' },
    });
  });

  return elements;
}
