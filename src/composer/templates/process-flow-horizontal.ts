import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  IconCircleProps,
  ConnectorProps,
} from '../../types/index.js';
import { SLIDE, GAP, ELEMENT_SIZES } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { equalDistribute } from '../algorithms/equal-distribute.js';

/**
 * Compose a horizontal process flow layout.
 *
 * Structure:
 * - Title at top
 * - Subtitle (optional)
 * - 3-6 icon circles connected by lines/arrows
 * - Labels below each icon
 * - Optional descriptions below labels
 */
export function composeProcessFlowHorizontal(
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

  // Process steps
  const steps = slide.steps || [];
  const stepCount = Math.min(steps.length, 6);

  if (stepCount === 0) return elements;

  const iconSize = ELEMENT_SIZES.PROCESS_ICON;
  const iconY = 1.9;
  const labelY = iconY + iconSize + GAP.SM;
  const descY = labelY + 0.5;

  // Calculate positions for icons
  const positions = equalDistribute(stepCount, SLIDE.MARGIN, SLIDE.CONTENT_W, GAP.SM);

  // Default icons for process steps
  const defaultIcons = ['FaPlay', 'FaCog', 'FaDatabase', 'FaCloud', 'FaCheck', 'FaFlag'];

  // Render steps
  for (let i = 0; i < stepCount; i++) {
    const step = steps[i];
    const pos = positions[i];
    const iconX = pos.x + (pos.w - iconSize) / 2;

    // Step number badge or icon
    elements.push({
      id: id(),
      type: 'icon_circle',
      x: iconX,
      y: iconY,
      w: iconSize,
      h: iconSize,
      props: {
        icon: step.icon || defaultIcons[i] || 'FaCircle',
        bgColor: P.accent,
        iconColor: 'FFFFFF',
        label: String(i + 1),
      } as IconCircleProps,
      semantic: {
        role: 'process_step',
        weight: 'primary',
        group_id: 'process_steps',
        group_position: i + 1,
        group_total: stepCount,
      },
      spatial: {
        zone: 'center',
        column: i,
      },
      hierarchy: {
        depth: 1,
        visual_priority: 0.9,
        reading_order: i * 2 + 2,
      },
    });

    // Step label
    elements.push({
      id: id(),
      type: 'text',
      x: pos.x,
      y: labelY,
      w: pos.w,
      h: 0.5,
      props: {
        content: step.title || step.label,
        fontSize: TYPE_SCALE.body,
        fontFace: F.body,
        color: P.text,
        bold: true,
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: {
        role: 'process_step',
        weight: 'secondary',
        group_id: 'process_steps',
      },
      hierarchy: {
        depth: 2,
        visual_priority: 0.7,
        reading_order: i * 2 + 3,
      },
    });

    // Step description (if available)
    const stepDesc = step.body || step.description;
    if (stepDesc) {
      elements.push({
        id: id(),
        type: 'text',
        x: pos.x,
        y: descY,
        w: pos.w,
        h: 1.0,
        props: {
          content: stepDesc,
          fontSize: TYPE_SCALE.body_small,
          fontFace: F.body,
          color: P.textMuted,
          align: 'center',
          valign: 'top',
          lineSpacingMultiple: 1.2,
        } as TextProps,
        semantic: {
          role: 'body_text',
          weight: 'tertiary',
          group_id: 'process_steps',
        },
      });
    }

    // Connector to next step (if not last)
    if (i < stepCount - 1) {
      const connectorStartX = iconX + iconSize;
      const nextPos = positions[i + 1];
      const nextIconX = nextPos.x + (nextPos.w - iconSize) / 2;
      const connectorEndX = nextIconX;
      const connectorY = iconY + iconSize / 2;

      elements.push({
        id: id(),
        type: 'connector',
        x: connectorStartX + GAP.XS,
        y: connectorY,
        w: connectorEndX - connectorStartX - GAP.XS * 2,
        h: 0.02,
        props: {
          style: 'dashed',
          color: P.accent,
          weight: ELEMENT_SIZES.CONNECTOR_WEIGHT,
          arrowEnd: true,
        } as ConnectorProps,
        semantic: {
          role: 'decorative',
          weight: 'decorative',
        },
      });
    }
  }

  return elements;
}
