import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { BORDER_RADIUS } from '../../design-system/brand-tokens.js';
import { equalDistribute } from '../algorithms/equal-distribute.js';

/**
 * Compose a card row layout.
 *
 * Structure:
 * - Title at top
 * - 3-4 horizontal cards equally distributed
 * - Each card: accent bar, title, body text
 */
export function composeCardRow(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F, brand_tokens: B } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

  const borderRadius = BORDER_RADIUS[B.border_radius];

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
  let contentStartY: number = SLIDE.BODY_START_Y;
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
    contentStartY = SLIDE.BODY_START_Y + 0.2; // Extra space after subtitle
  }

  // Cards
  const cards = slide.cards || [];
  // Can also use features as cards
  const items = cards.length > 0 ? cards : (slide.features || []).map(f => ({
    title: f.title,
    body: f.body,
    accent: undefined,
  }));

  const cardCount = Math.min(items.length, 4);

  if (cardCount === 0) return elements;

  const cardH = SLIDE.H - contentStartY - SLIDE.MARGIN;

  // Calculate card positions with proper minimum width
  const minCardWidth = 1.5; // Minimum card width in inches
  const maxGap = cardCount > 1 ? Math.min(GAP.SM, (SLIDE.CONTENT_W - minCardWidth * cardCount) / (cardCount - 1)) : 0;
  const actualGap = Math.max(0.1, maxGap);
  const positions = equalDistribute(cardCount, SLIDE.MARGIN, SLIDE.CONTENT_W, actualGap);

  // Accent colors for cards
  const accentColors = [P.accent, P.success, P.warning, P.danger];

  for (let i = 0; i < cardCount; i++) {
    const card = items[i];
    const pos = positions[i];
    const cardAccent = card.accent || accentColors[i % accentColors.length];

    // Card background
    elements.push({
      id: id(),
      type: 'shape',
      x: pos.x,
      y: contentStartY,
      w: pos.w,
      h: cardH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: borderRadius,
      } as ShapeProps,
      semantic: {
        role: 'background_shape',
        weight: 'decorative',
        group_id: 'cards',
        group_position: i + 1,
        group_total: cardCount,
      },
      spatial: {
        zone: 'center',
        column: i,
      },
    });

    // Top accent bar
    elements.push({
      id: id(),
      type: 'shape',
      x: pos.x,
      y: contentStartY,
      w: pos.w,
      h: 0.08,
      props: {
        shape: 'RECTANGLE',
        fill: cardAccent,
      } as ShapeProps,
      semantic: {
        role: 'decorative',
        weight: 'decorative',
      },
    });

    // Card number/icon area
    const numberSize = 0.5;
    elements.push({
      id: id(),
      type: 'shape',
      x: pos.x + (pos.w - numberSize) / 2,
      y: contentStartY + 0.3,
      w: numberSize,
      h: numberSize,
      props: {
        shape: 'OVAL',
        fill: cardAccent,
        opacity: 0.15,
      } as ShapeProps,
      semantic: {
        role: 'decorative',
        weight: 'decorative',
      },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: pos.x + (pos.w - numberSize) / 2,
      y: contentStartY + 0.3,
      w: numberSize,
      h: numberSize,
      props: {
        content: String(i + 1),
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: cardAccent,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: {
        role: 'decorative',
        weight: 'tertiary',
      },
    });

    // Card title
    elements.push({
      id: id(),
      type: 'text',
      x: pos.x + 0.2,
      y: contentStartY + 1.0,
      w: pos.w - 0.4,
      h: 0.6,
      props: {
        content: card.title,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        bold: true,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'card_title',
        weight: 'secondary',
        group_id: 'cards',
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.8,
        reading_order: i * 2 + 2,
      },
    });

    // Card body
    const bodyH = Math.max(0.3, cardH - 1.9);
    elements.push({
      id: id(),
      type: 'text',
      x: pos.x + 0.2,
      y: contentStartY + 1.6,
      w: Math.max(0.5, pos.w - 0.4),
      h: bodyH,
      props: {
        content: card.body,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
        lineSpacingMultiple: 1.3,
      } as TextProps,
      semantic: {
        role: 'card_body',
        weight: 'tertiary',
        group_id: 'cards',
      },
      hierarchy: {
        depth: 2,
        visual_priority: 0.6,
        reading_order: i * 2 + 3,
      },
    });
  }

  return elements;
}
