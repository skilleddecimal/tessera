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
 * Compose a PESTEL analysis diagram layout.
 *
 * Structure:
 * - Title at top
 * - 2x3 grid showing Political, Economic, Social, Technological, Environmental, Legal factors
 */
export function composePestel(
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

  // PESTEL factors
  const defaultFactors = [
    { title: 'Political', body: 'Government policies, regulations, political stability', icon: '🏛️' },
    { title: 'Economic', body: 'Economic growth, inflation, exchange rates', icon: '💰' },
    { title: 'Social', body: 'Demographics, cultural trends, lifestyle changes', icon: '👥' },
    { title: 'Technological', body: 'Innovation, R&D, automation, digital disruption', icon: '💻' },
    { title: 'Environmental', body: 'Climate change, sustainability, regulations', icon: '🌍' },
    { title: 'Legal', body: 'Employment law, consumer protection, compliance', icon: '⚖️' },
  ];

  const factors = slide.features?.slice(0, 6) || defaultFactors;

  const gridY = 1.3;
  const cols = 3;
  const rows = 2;
  const cellW = (SLIDE.CONTENT_W - GAP.MD * (cols - 1)) / cols;
  const cellH = 1.7;
  const colors = [P.primary, P.accent, P.secondary, P.success, P.warning, P.danger];

  factors.forEach((factor, i) => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    const cellX = SLIDE.MARGIN + col * (cellW + GAP.MD);
    const cellY = gridY + row * (cellH + GAP.MD);
    const color = colors[i % colors.length];

    // Card background
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX,
      y: cellY,
      w: cellW,
      h: cellH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.08,
        line: { color: color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'content_card', weight: 'secondary' },
    });

    // Color accent bar
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX,
      y: cellY,
      w: cellW,
      h: 0.08,
      props: {
        shape: 'RECTANGLE',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'accent_bar', weight: 'decorative' },
    });

    // Letter indicator
    const letter = factor.title.charAt(0);
    elements.push({
      id: id(),
      type: 'shape',
      x: cellX + 0.15,
      y: cellY + 0.2,
      w: 0.5,
      h: 0.5,
      props: {
        shape: 'OVAL',
        fill: color,
      } as ShapeProps,
      semantic: { role: 'badge', weight: 'decorative' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.15,
      y: cellY + 0.2,
      w: 0.5,
      h: 0.5,
      props: {
        content: letter,
        fontSize: TYPE_SCALE.h3,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'badge_text', weight: 'secondary' },
    });

    // Factor title
    elements.push({
      id: id(),
      type: 'text',
      x: cellX + 0.75,
      y: cellY + 0.2,
      w: cellW - 0.9,
      h: 0.5,
      props: {
        content: factor.title,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'left',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'card_title', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Factor description
    if (factor.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: cellX + 0.15,
        y: cellY + 0.8,
        w: cellW - 0.3,
        h: cellH - 1.0,
        props: {
          content: factor.body,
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
