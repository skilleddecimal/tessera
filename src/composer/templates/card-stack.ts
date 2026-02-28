import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  CardProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { verticalStackEqual } from '../algorithms/vertical-stack.js';

/**
 * Compose a card stack layout (vertical cards).
 *
 * Structure:
 * - Title at top
 * - Vertically stacked cards with accent bars
 */
export function composeCardStack(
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

  // ELEMENTS 3+: Vertically stacked cards
  const cards = slide.cards || [];
  const cardCount = Math.min(cards.length, 4);

  if (cardCount > 0) {
    const stackY = 1.5;
    const stackH = 3.5;
    const positions = verticalStackEqual(cardCount, stackY, stackH, GAP.SM);

    // Accent colors for cards
    const accents = [P.accent, P.success, P.warning, P.secondary];

    for (let i = 0; i < cardCount; i++) {
      const card = cards[i];
      const pos = positions[i];
      const accentColor = card.accent || accents[i % accents.length];

      elements.push({
        id: id(),
        type: 'card',
        x: SLIDE.MARGIN,
        y: pos.y,
        w: SLIDE.CONTENT_W,
        h: pos.h,
        props: {
          title: card.title,
          body: card.body,
          fill: P.cardBg,
          accentColor: accentColor,
          titleColor: P.text,
          bodyColor: P.textMuted,
        } as CardProps,
        semantic: {
          role: 'content_card',
          weight: i === 0 ? 'primary' : 'secondary',
          group_id: 'cards',
          group_position: i + 1,
          group_total: cardCount,
        },
        hierarchy: {
          depth: 1,
          visual_priority: 1 - (i * 0.1),
          reading_order: i + 2,
        },
      });
    }
  }

  return elements;
}
