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
import { radialDistribute } from '../algorithms/radial-distribute.js';

/**
 * Compose a hub and spoke layout.
 *
 * Structure:
 * - Central hub with main concept
 * - Surrounding spoke nodes connected to hub
 * - Connector lines from hub to spokes
 */
export function composeHubAndSpoke(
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

  // Hub center position
  const hubCenterX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  const hubCenterY = 2.9;
  const hubSize = 1.4;
  const spokeDistance = 1.8;
  const spokeSize = 0.9;

  // Get spoke items from spokes, features, or cards
  const spokes = slide.spokes ||
                 (slide.features && slide.features.length > 0 ? slide.features : null) ||
                 slide.cards?.map(c => ({ title: c.title, body: c.body, icon: undefined })) ||
                 [];
  const spokeCount = Math.min(spokes.length, 6);

  if (spokeCount > 0) {
    // Calculate spoke positions
    const spokePositions = radialDistribute(spokeCount, hubCenterX, hubCenterY, spokeDistance);

    // Draw connector lines first (behind nodes)
    for (let i = 0; i < spokeCount; i++) {
      const spoke = spokePositions[i];

      // Calculate line from hub edge to spoke edge
      const angle = Math.atan2(spoke.y - hubCenterY, spoke.x - hubCenterX);
      const hubEdgeX = hubCenterX + Math.cos(angle) * (hubSize / 2);
      const hubEdgeY = hubCenterY + Math.sin(angle) * (hubSize / 2);
      const spokeEdgeX = spoke.x - Math.cos(angle) * (spokeSize / 2);
      const spokeEdgeY = spoke.y - Math.sin(angle) * (spokeSize / 2);

      // Connector position - use min coordinates as origin, absolute dimensions
      const connX = Math.min(hubEdgeX, spokeEdgeX);
      const connY = Math.min(hubEdgeY, spokeEdgeY);
      const connW = Math.max(0.05, Math.abs(spokeEdgeX - hubEdgeX));
      const connH = Math.max(0.05, Math.abs(spokeEdgeY - hubEdgeY));

      // Determine connector direction based on relative positions
      const flipH = spokeEdgeX < hubEdgeX;
      const flipV = spokeEdgeY < hubEdgeY;

      elements.push({
        id: id(),
        type: 'connector',
        x: connX,
        y: connY,
        w: connW,
        h: connH,
        props: {
          color: P.accent,
          weight: 2,
          style: 'solid',
          arrowEnd: false,
          flipH,
          flipV,
        } as ConnectorProps,
        semantic: {
          role: 'connector',
          weight: 'decorative',
        },
      });
    }

    // Draw spoke nodes
    for (let i = 0; i < spokeCount; i++) {
      const spokeData = spokes[i];
      const pos = spokePositions[i];

      // Spoke background circle
      elements.push({
        id: id(),
        type: 'shape',
        x: pos.x - spokeSize / 2,
        y: pos.y - spokeSize / 2,
        w: spokeSize,
        h: spokeSize,
        props: {
          shape: 'OVAL',
          fill: P.cardBg,
          line: {
            color: P.accent,
            width: 2,
          },
        } as ShapeProps,
        semantic: {
          role: 'spoke_node',
          weight: 'secondary',
          group_id: 'spokes',
          group_position: i + 1,
        },
      });

      // Content positioning - center icon+text combo OR just text in circle
      if (spokeData.icon) {
        // Icon above text, both centered in circle
        const iconSize = 0.35;
        const textH = 0.3;
        const gap = 0.05;
        const totalH = iconSize + gap + textH;
        const startY = pos.y - totalH / 2;

        elements.push({
          id: id(),
          type: 'icon_circle',
          x: pos.x - iconSize / 2,
          y: startY,
          w: iconSize,
          h: iconSize,
          props: {
            icon: spokeData.icon,
            bgColor: P.accent,
            iconColor: 'FFFFFF',
          } as IconCircleProps,
          semantic: {
            role: 'icon',
            weight: 'secondary',
          },
        });

        // Text below icon
        elements.push({
          id: id(),
          type: 'text',
          x: pos.x - spokeSize / 2 + 0.05,
          y: startY + iconSize + gap,
          w: spokeSize - 0.1,
          h: textH,
          props: {
            content: spokeData.title,
            fontSize: TYPE_SCALE.caption,
            fontFace: F.body,
            color: P.text,
            bold: true,
            align: 'center',
            valign: 'middle',
          } as TextProps,
          semantic: {
            role: 'spoke_label',
            weight: 'secondary',
            group_id: 'spokes',
            group_position: i + 1,
          },
          hierarchy: {
            depth: 1,
            visual_priority: 0.7,
            reading_order: i + 3,
          },
        });
      } else {
        // Just text, vertically centered in circle
        const textH = 0.4;
        elements.push({
          id: id(),
          type: 'text',
          x: pos.x - spokeSize / 2 + 0.05,
          y: pos.y - textH / 2,
          w: spokeSize - 0.1,
          h: textH,
          props: {
            content: spokeData.title,
            fontSize: TYPE_SCALE.caption,
            fontFace: F.body,
            color: P.text,
            bold: true,
            align: 'center',
            valign: 'middle',
          } as TextProps,
          semantic: {
            role: 'spoke_label',
            weight: 'secondary',
            group_id: 'spokes',
            group_position: i + 1,
          },
          hierarchy: {
            depth: 1,
            visual_priority: 0.7,
            reading_order: i + 3,
          },
        });
      }
    }
  }

  // ELEMENT 2: Central hub circle (drawn last to be on top)
  elements.push({
    id: id(),
    type: 'shape',
    x: hubCenterX - hubSize / 2,
    y: hubCenterY - hubSize / 2,
    w: hubSize,
    h: hubSize,
    props: {
      shape: 'OVAL',
      fill: P.accent,
    } as ShapeProps,
    semantic: {
      role: 'hub_node',
      weight: 'primary',
    },
  });

  // ELEMENT 3: Hub text (main concept) - centered in hub circle
  const hubText = slide.subtitle || 'Core';
  const hubTextH = 0.5;
  elements.push({
    id: id(),
    type: 'text',
    x: hubCenterX - hubSize / 2 + 0.1,
    y: hubCenterY - hubTextH / 2,
    w: hubSize - 0.2,
    h: hubTextH,
    props: {
      content: hubText,
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: {
      role: 'hub_label',
      weight: 'primary',
    },
    hierarchy: {
      depth: 0,
      visual_priority: 1.0,
      reading_order: 2,
    },
  });

  return elements;
}
