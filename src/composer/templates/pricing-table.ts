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
 * Compose a pricing table layout.
 *
 * Structure:
 * - Title at top
 * - 2-4 pricing cards side by side
 * - Each card has name, price, features, and CTA
 * - Middle/recommended plan is highlighted
 */
export function composePricingTable(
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

  // Get pricing data from cards or features
  const plans = slide.pricingPlans || slide.cards?.map((c, i) => ({
    name: c.title,
    price: c.accent || `$${(i + 1) * 29}`,
    period: '/month',
    features: c.body?.split('\n').filter(Boolean) || ['Feature 1', 'Feature 2'],
    recommended: i === 1,
    cta: 'Get Started',
  })) || [
    { name: 'Basic', price: '$9', period: '/month', features: ['1 User', '10GB Storage', 'Email Support'], recommended: false, cta: 'Start Free' },
    { name: 'Pro', price: '$29', period: '/month', features: ['5 Users', '50GB Storage', 'Priority Support', 'API Access'], recommended: true, cta: 'Start Trial' },
    { name: 'Enterprise', price: '$99', period: '/month', features: ['Unlimited Users', '500GB Storage', '24/7 Support', 'Custom Integration', 'SLA'], recommended: false, cta: 'Contact Sales' },
  ];

  const cardsY = 1.1;
  const cardsH = 4.0;
  const cardGap = GAP.MD;
  const totalGaps = (plans.length - 1) * cardGap;
  const cardW = (SLIDE.CONTENT_W - totalGaps) / plans.length;

  plans.slice(0, 4).forEach((plan, i) => {
    const cardX = SLIDE.MARGIN + i * (cardW + cardGap);
    const isRecommended = plan.recommended;
    const cardOffset = isRecommended ? -0.15 : 0;
    const cardHeightBonus = isRecommended ? 0.3 : 0;

    // Card background
    elements.push({
      id: id(),
      type: 'shape',
      x: cardX,
      y: cardsY + cardOffset,
      w: cardW,
      h: cardsH + cardHeightBonus,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: isRecommended ? P.primary : P.cardBg,
        rectRadius: 0.12,
        line: isRecommended ? undefined : { color: P.textMuted, width: 1 },
      } as ShapeProps,
      semantic: { role: 'pricing_card', weight: 'secondary' },
    });

    // Recommended badge
    if (isRecommended) {
      elements.push({
        id: id(),
        type: 'shape',
        x: cardX + cardW / 2 - 0.7,
        y: cardsY + cardOffset - 0.15,
        w: 1.4,
        h: 0.3,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.accent,
          rectRadius: 0.15,
        } as ShapeProps,
        semantic: { role: 'badge', weight: 'decorative' },
      });

      elements.push({
        id: id(),
        type: 'text',
        x: cardX + cardW / 2 - 0.7,
        y: cardsY + cardOffset - 0.15,
        w: 1.4,
        h: 0.3,
        props: {
          content: 'POPULAR',
          fontSize: 10,
          fontFace: F.header,
          color: 'FFFFFF',
          bold: true,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'badge_text', weight: 'decorative' },
      });
    }

    const textColor = isRecommended ? 'FFFFFF' : P.text;
    const mutedColor = isRecommended ? 'EEEEEE' : P.textMuted;

    // Plan name
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.15,
      y: cardsY + cardOffset + 0.25,
      w: cardW - 0.3,
      h: 0.4,
      props: {
        content: plan.name,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: textColor,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'plan_name', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i * 3 + 2 },
    });

    // Price
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.15,
      y: cardsY + cardOffset + 0.65,
      w: cardW - 0.3,
      h: 0.7,
      props: {
        content: plan.price,
        fontSize: TYPE_SCALE.stat,
        fontFace: F.header,
        color: isRecommended ? P.accent : P.primary,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'plan_price', weight: 'primary' },
      hierarchy: { depth: 1, visual_priority: 0.95, reading_order: i * 3 + 3 },
    });

    // Period
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.15,
      y: cardsY + cardOffset + 1.25,
      w: cardW - 0.3,
      h: 0.3,
      props: {
        content: plan.period || '/month',
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.body,
        color: mutedColor,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'plan_period', weight: 'tertiary' },
    });

    // Features list
    const features = plan.features || [];
    const featuresY = cardsY + cardOffset + 1.65;
    const featureH = 0.35;

    features.slice(0, 5).forEach((feature, fi) => {
      elements.push({
        id: id(),
        type: 'text',
        x: cardX + 0.2,
        y: featuresY + fi * featureH,
        w: cardW - 0.4,
        h: featureH,
        props: {
          content: `✓  ${feature}`,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: textColor,
          align: 'left',
          valign: 'middle',
        } as TextProps,
        semantic: {
          role: 'feature_item',
          weight: 'tertiary',
          group_id: `plan_${i}_features`,
          group_position: fi + 1,
        },
      });
    });

    // CTA button
    const ctaY = cardsY + cardsH + cardOffset - 0.6 + cardHeightBonus;

    elements.push({
      id: id(),
      type: 'shape',
      x: cardX + 0.2,
      y: ctaY,
      w: cardW - 0.4,
      h: 0.45,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: isRecommended ? P.accent : P.primary,
        rectRadius: 0.22,
      } as ShapeProps,
      semantic: { role: 'cta_button', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.2,
      y: ctaY,
      w: cardW - 0.4,
      h: 0.45,
      props: {
        content: plan.cta || 'Get Started',
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'cta_text', weight: 'secondary' },
    });
  });

  return elements;
}
