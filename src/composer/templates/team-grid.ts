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
 * Compose a team grid layout with profile cards.
 */
export function composeTeamGrid(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  const { palette: P, fonts: F } = meta;
  const elements: SlideElement[] = [];
  let nextId = 1;
  const id = () => `el_${String(nextId++).padStart(3, '0')}`;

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

  const members = slide.teamMembers || slide.features?.map(f => ({
    name: f.title,
    role: f.body,
  })) || [
    { name: 'Jane Smith', role: 'CEO' },
    { name: 'John Doe', role: 'CTO' },
    { name: 'Alice Johnson', role: 'CFO' },
    { name: 'Bob Wilson', role: 'COO' },
  ];

  const cols = members.length <= 4 ? members.length : Math.ceil(members.length / 2);
  const rows = Math.ceil(members.length / cols);
  const cardW = (SLIDE.CONTENT_W - (cols - 1) * GAP.MD) / cols;
  const cardH = rows === 1 ? 3.0 : 1.8;
  const gridY = 1.2;

  members.slice(0, 8).forEach((member, i) => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    const cardX = SLIDE.MARGIN + col * (cardW + GAP.MD);
    const cardY = gridY + row * (cardH + GAP.MD);

    // Card background
    elements.push({
      id: id(),
      type: 'shape',
      x: cardX,
      y: cardY,
      w: cardW,
      h: cardH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.cardBg,
        rectRadius: 0.1,
      } as ShapeProps,
      semantic: { role: 'team_card', weight: 'secondary' },
    });

    // Avatar
    const avatarSize = Math.min(0.8, cardH * 0.4);
    elements.push({
      id: id(),
      type: 'shape',
      x: cardX + (cardW - avatarSize) / 2,
      y: cardY + 0.2,
      w: avatarSize,
      h: avatarSize,
      props: { shape: 'OVAL', fill: P.accent } as ShapeProps,
      semantic: { role: 'avatar', weight: 'decorative' },
    });

    // Initials
    const initials = member.name.split(' ').map(n => n[0]).join('').slice(0, 2);
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + (cardW - avatarSize) / 2,
      y: cardY + 0.2,
      w: avatarSize,
      h: avatarSize,
      props: {
        content: initials.toUpperCase(),
        fontSize: avatarSize * 20,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'initials', weight: 'decorative' },
    });

    // Name
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.1,
      y: cardY + avatarSize + 0.3,
      w: cardW - 0.2,
      h: 0.35,
      props: {
        content: member.name,
        fontSize: TYPE_SCALE.body,
        fontFace: F.header,
        color: P.text,
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'member_name', weight: 'secondary' },
      hierarchy: { depth: 1, visual_priority: 0.9, reading_order: i + 2 },
    });

    // Role
    elements.push({
      id: id(),
      type: 'text',
      x: cardX + 0.1,
      y: cardY + avatarSize + 0.6,
      w: cardW - 0.2,
      h: 0.3,
      props: {
        content: member.role,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: P.textMuted,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'member_role', weight: 'tertiary' },
    });
  });

  return elements;
}
