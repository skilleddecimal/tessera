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
 * Compose a Porter's Five Forces diagram layout.
 *
 * Structure:
 * - Title at top
 * - Central "Industry Rivalry" box
 * - Four surrounding forces: Suppliers, Buyers, New Entrants, Substitutes
 */
export function composePorterFiveForces(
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

  // Get forces data from features or use defaults
  const forces = slide.features || [
    { title: 'Threat of New Entrants', body: 'Barriers to entry, capital requirements' },
    { title: 'Bargaining Power of Suppliers', body: 'Supplier concentration, switching costs' },
    { title: 'Bargaining Power of Buyers', body: 'Buyer volume, price sensitivity' },
    { title: 'Threat of Substitutes', body: 'Substitute availability, switching costs' },
    { title: 'Industry Rivalry', body: 'Competitive intensity, market growth' },
  ];

  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  const centerY = 2.8;
  const boxW = 2.2;
  const boxH = 1.2;
  const outerRadius = 1.8;

  // Position mapping for the five forces
  const positions = [
    { x: centerX - boxW / 2, y: centerY - outerRadius - boxH / 2, label: 'top' },    // New Entrants (top)
    { x: centerX - outerRadius - boxW / 2, y: centerY - boxH / 2, label: 'left' },   // Suppliers (left)
    { x: centerX + outerRadius - boxW / 2, y: centerY - boxH / 2, label: 'right' },  // Buyers (right)
    { x: centerX - boxW / 2, y: centerY + outerRadius - boxH / 2, label: 'bottom' }, // Substitutes (bottom)
    { x: centerX - boxW / 2, y: centerY - boxH / 2, label: 'center' },               // Industry Rivalry (center)
  ];

  const colors = [P.warning, P.secondary, P.accent, P.danger, P.primary];

  forces.slice(0, 5).forEach((force, i) => {
    const pos = positions[i];
    const color = colors[i];
    const isCenter = i === 4;

    // Force box
    elements.push({
      id: id(),
      type: 'shape',
      x: pos.x,
      y: pos.y,
      w: boxW,
      h: boxH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: isCenter ? color : P.cardBg,
        rectRadius: 0.08,
        line: isCenter ? undefined : { color: color, width: 2 },
      } as ShapeProps,
      semantic: { role: 'diagram_node', weight: isCenter ? 'primary' : 'secondary' },
    });

    // Force title
    elements.push({
      id: id(),
      type: 'text',
      x: pos.x + 0.1,
      y: pos.y + 0.15,
      w: boxW - 0.2,
      h: 0.5,
      props: {
        content: force.title,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: isCenter ? 'FFFFFF' : P.text,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'node_title', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Force description
    if (force.body) {
      elements.push({
        id: id(),
        type: 'text',
        x: pos.x + 0.1,
        y: pos.y + 0.65,
        w: boxW - 0.2,
        h: 0.45,
        props: {
          content: force.body,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: isCenter ? 'FFFFFF' : P.textMuted,
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'node_subtitle', weight: 'tertiary' },
      });
    }

    // Arrows pointing to center (for outer forces)
    if (!isCenter) {
      const arrowProps = getArrowPosition(pos.label, centerX, centerY, boxW, boxH, outerRadius);
      elements.push({
        id: id(),
        type: 'text',
        x: arrowProps.x,
        y: arrowProps.y,
        w: 0.4,
        h: 0.4,
        props: {
          content: arrowProps.arrow,
          fontSize: 24,
          fontFace: F.body,
          color: color,
          bold: true,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'connector', weight: 'decorative' },
      });
    }
  });

  return elements;
}

function getArrowPosition(
  position: string,
  centerX: number,
  centerY: number,
  boxW: number,
  boxH: number,
  radius: number
): { x: number; y: number; arrow: string } {
  switch (position) {
    case 'top':
      return { x: centerX - 0.2, y: centerY - radius + boxH / 2 + 0.1, arrow: '↓' };
    case 'bottom':
      return { x: centerX - 0.2, y: centerY + radius - boxH / 2 - 0.5, arrow: '↑' };
    case 'left':
      return { x: centerX - radius + boxW / 2 + 0.1, y: centerY - 0.2, arrow: '→' };
    case 'right':
      return { x: centerX + radius - boxW / 2 - 0.5, y: centerY - 0.2, arrow: '←' };
    default:
      return { x: centerX, y: centerY, arrow: '' };
  }
}
