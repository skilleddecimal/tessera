import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  IconCircleProps,
  ConnectorProps,
  ShapeProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';
import { verticalStackEqual } from '../algorithms/vertical-stack.js';

/**
 * Compose a vertical process flow layout.
 *
 * Structure:
 * - Title at top left
 * - Vertical steps with icons and connectors on left
 * - Descriptions on right
 */
export function composeProcessFlowVertical(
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

  // ELEMENTS 2+: Vertical process steps
  const steps = slide.steps || [];
  const stepCount = Math.min(steps.length, 5);

  if (stepCount > 0) {
    const flowX = SLIDE.MARGIN;
    const flowY = 1.3;
    const flowH = 3.8;
    const iconSize = 0.55;
    const iconX = flowX + 0.3;
    const textX = flowX + 1.2;
    const textW = SLIDE.CONTENT_W - 1.5;

    const positions = verticalStackEqual(stepCount, flowY, flowH, GAP.SM);

    for (let i = 0; i < stepCount; i++) {
      const step = steps[i];
      const pos = positions[i];
      const stepY = pos.y;

      // Connector line (except for last step)
      if (i < stepCount - 1) {
        elements.push({
          id: id(),
          type: 'connector',
          x: iconX + iconSize / 2 - 0.015,
          y: stepY + iconSize,
          w: 0.03,
          h: pos.h - iconSize + GAP.SM,
          props: {
            color: P.accent,
            weight: 2,
            style: 'solid',
            arrowEnd: false,
          } as ConnectorProps,
          semantic: {
            role: 'connector',
            weight: 'decorative',
          },
        });
      }

      // Step number circle
      elements.push({
        id: id(),
        type: 'icon_circle',
        x: iconX,
        y: stepY,
        w: iconSize,
        h: iconSize,
        props: {
          icon: step.icon || `Fa${i + 1}`,
          bgColor: P.accent,
          iconColor: 'FFFFFF',
        } as IconCircleProps,
        semantic: {
          role: 'step_indicator',
          weight: 'secondary',
          group_id: 'steps',
          group_position: i + 1,
          group_total: stepCount,
        },
      });

      // Step label
      elements.push({
        id: id(),
        type: 'text',
        x: textX,
        y: stepY,
        w: textW,
        h: 0.35,
        props: {
          content: step.title || step.label,
          fontSize: TYPE_SCALE.body,
          fontFace: F.header,
          color: P.text,
          bold: true,
          align: 'left',
          valign: 'middle',
        } as TextProps,
        semantic: {
          role: 'step_label',
          weight: 'secondary',
          group_id: 'steps',
          group_position: i + 1,
        },
        hierarchy: {
          depth: 1,
          visual_priority: 0.85,
          reading_order: (i * 2) + 2,
        },
      });

      // Step description (optional)
      const stepDesc = step.body || step.description;
      if (stepDesc) {
        const descH = Math.max(0.3, pos.h - 0.4);
        elements.push({
          id: id(),
          type: 'text',
          x: textX,
          y: stepY + 0.35,
          w: Math.max(0.5, textW),
          h: descH,
          props: {
            content: stepDesc,
            fontSize: TYPE_SCALE.body_small,
            fontFace: F.body,
            color: P.textMuted,
            align: 'left',
            valign: 'top',
          } as TextProps,
          semantic: {
            role: 'step_description',
            weight: 'tertiary',
            group_id: 'steps',
            group_position: i + 1,
          },
        });
      }
    }
  }

  return elements;
}
