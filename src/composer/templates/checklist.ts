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
 * Compose a checklist layout.
 *
 * Structure:
 * - Title at top
 * - List of items with checkboxes
 * - Optional completion status
 */
export function composeChecklist(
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

  // Subtitle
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
      semantic: { role: 'subtitle', weight: 'secondary' },
    });
  }

  // Get checklist items from steps, features, or cards
  const items = slide.checklist || slide.steps?.map(s => ({
    text: s.title || s.label || '',
    checked: false
  })) || slide.features?.map(f => ({
    text: f.title,
    checked: true
  })) || [
    { text: 'Task 1', checked: true },
    { text: 'Task 2', checked: true },
    { text: 'Task 3', checked: false },
    { text: 'Task 4', checked: false },
  ];

  const listY = 1.4;
  const itemH = 0.55;
  const checkboxSize = 0.28;
  const listW = SLIDE.CONTENT_W * 0.7;
  const listX = SLIDE.MARGIN + (SLIDE.CONTENT_W - listW) / 2;

  // Background card
  elements.push({
    id: id(),
    type: 'shape',
    x: listX - 0.2,
    y: listY - 0.15,
    w: listW + 0.4,
    h: items.length * itemH + 0.3,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.cardBg,
      rectRadius: 0.1,
    } as ShapeProps,
    semantic: { role: 'container', weight: 'decorative' },
  });

  items.forEach((item, i) => {
    const itemY = listY + i * itemH;
    const isChecked = item.checked !== false;

    // Checkbox background
    elements.push({
      id: id(),
      type: 'shape',
      x: listX,
      y: itemY + (itemH - checkboxSize) / 2,
      w: checkboxSize,
      h: checkboxSize,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: isChecked ? P.success : P.cardBg,
        rectRadius: 0.04,
        line: { color: isChecked ? P.success : P.textMuted, width: 2 },
      } as ShapeProps,
      semantic: { role: 'checkbox', weight: 'decorative' },
    });

    // Checkmark if checked
    if (isChecked) {
      elements.push({
        id: id(),
        type: 'text',
        x: listX,
        y: itemY + (itemH - checkboxSize) / 2,
        w: checkboxSize,
        h: checkboxSize,
        props: {
          content: '✓',
          fontSize: 14,
          fontFace: F.body,
          color: 'FFFFFF',
          bold: true,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'icon', weight: 'decorative' },
      });
    }

    // Item text
    elements.push({
      id: id(),
      type: 'text',
      x: listX + checkboxSize + GAP.MD,
      y: itemY,
      w: listW - checkboxSize - GAP.MD,
      h: itemH,
      props: {
        content: item.text,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: isChecked ? P.textMuted : P.text,
        align: 'left',
        valign: 'middle',
        strikethrough: isChecked,
      } as TextProps,
      semantic: {
        role: 'list_item',
        weight: 'tertiary',
        group_id: 'checklist',
        group_position: i + 1,
      },
      hierarchy: { depth: 1, visual_priority: 0.8, reading_order: i + 2 },
    });

    // Divider line (except after last item)
    if (i < items.length - 1) {
      elements.push({
        id: id(),
        type: 'shape',
        x: listX,
        y: itemY + itemH - 0.02,
        w: listW,
        h: 0.01,
        props: {
          shape: 'RECTANGLE',
          fill: P.textMuted,
          opacity: 0.2,
        } as ShapeProps,
        semantic: { role: 'divider', weight: 'decorative' },
      });
    }
  });

  // Progress indicator at bottom
  const checkedCount = items.filter(i => i.checked !== false).length;
  const progress = checkedCount / items.length;
  const progressY = listY + items.length * itemH + 0.3;
  const progressW = listW;

  // Progress bar background
  elements.push({
    id: id(),
    type: 'shape',
    x: listX,
    y: progressY,
    w: progressW,
    h: 0.15,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.textMuted,
      opacity: 0.2,
      rectRadius: 0.075,
    } as ShapeProps,
    semantic: { role: 'progress_background', weight: 'decorative' },
  });

  // Progress bar fill
  elements.push({
    id: id(),
    type: 'shape',
    x: listX,
    y: progressY,
    w: progressW * progress,
    h: 0.15,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.success,
      rectRadius: 0.075,
    } as ShapeProps,
    semantic: { role: 'progress_fill', weight: 'decorative' },
  });

  // Progress text
  elements.push({
    id: id(),
    type: 'text',
    x: listX,
    y: progressY + 0.2,
    w: progressW,
    h: 0.3,
    props: {
      content: `${checkedCount} of ${items.length} completed`,
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: P.textMuted,
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'status_text', weight: 'tertiary' },
  });

  return elements;
}
