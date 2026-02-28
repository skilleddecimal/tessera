import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  TextProps,
  ShapeProps,
  ConnectorProps,
} from '../../types/index.js';
import { SLIDE, GAP } from '../../design-system/spacing.js';
import { TYPE_SCALE } from '../../design-system/typography.js';

/**
 * Compose an organizational chart layout.
 *
 * Structure:
 * - Title at top
 * - Hierarchical tree of positions
 * - Connecting lines between levels
 */
export function composeOrgChart(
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

  // Get org data from hierarchy or features
  const orgData = slide.orgChart || {
    root: {
      title: slide.features?.[0]?.title || 'CEO',
      subtitle: slide.features?.[0]?.body || 'Jane Smith',
    },
    level1: slide.features?.slice(1, 4).map(f => ({
      title: f.title,
      subtitle: f.body,
    })) || [
      { title: 'CTO', subtitle: 'John Doe' },
      { title: 'CFO', subtitle: 'Mary Johnson' },
      { title: 'COO', subtitle: 'Bob Wilson' },
    ],
    level2: slide.features?.slice(4, 10).map(f => ({
      title: f.title,
      subtitle: f.body,
    })) || [],
  };

  const centerX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2;
  const nodeW = 1.8;
  const nodeH = 0.8;

  // ROOT NODE (Level 0)
  const rootY = 1.2;
  const rootX = centerX - nodeW / 2;

  // Root card
  elements.push({
    id: id(),
    type: 'shape',
    x: rootX,
    y: rootY,
    w: nodeW,
    h: nodeH,
    props: {
      shape: 'ROUNDED_RECTANGLE',
      fill: P.primary,
      rectRadius: 0.08,
    } as ShapeProps,
    semantic: { role: 'org_node', weight: 'primary' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: rootX + 0.1,
    y: rootY + 0.1,
    w: nodeW - 0.2,
    h: nodeH * 0.5,
    props: {
      content: orgData.root.title,
      fontSize: TYPE_SCALE.body,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'bottom',
    } as TextProps,
    semantic: { role: 'node_title', weight: 'secondary' },
    hierarchy: { depth: 1, visual_priority: 1.0, reading_order: 2 },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: rootX + 0.1,
    y: rootY + nodeH * 0.5,
    w: nodeW - 0.2,
    h: nodeH * 0.4,
    props: {
      content: orgData.root.subtitle || '',
      fontSize: TYPE_SCALE.caption,
      fontFace: F.body,
      color: 'FFFFFF',
      align: 'center',
      valign: 'top',
    } as TextProps,
    semantic: { role: 'node_subtitle', weight: 'tertiary' },
  });

  // LEVEL 1 NODES
  const level1 = orgData.level1 || [];
  const level1Y = 2.4;
  const level1Gap = GAP.MD;
  const level1TotalW = level1.length * nodeW + (level1.length - 1) * level1Gap;
  const level1StartX = centerX - level1TotalW / 2;

  // Connector from root to level 1
  if (level1.length > 0) {
    // Vertical line from root
    elements.push({
      id: id(),
      type: 'connector',
      x: centerX - 0.02,
      y: rootY + nodeH,
      w: 0.04,
      h: 0.3,
      props: {
        style: 'solid',
        color: P.textMuted,
        weight: 2,
      } as ConnectorProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });

    // Horizontal line across level 1
    const lineY = rootY + nodeH + 0.3;
    const firstNodeCenterX = level1StartX + nodeW / 2;
    const lastNodeCenterX = level1StartX + (level1.length - 1) * (nodeW + level1Gap) + nodeW / 2;

    if (level1.length > 1) {
      elements.push({
        id: id(),
        type: 'shape',
        x: firstNodeCenterX,
        y: lineY,
        w: lastNodeCenterX - firstNodeCenterX,
        h: 0.03,
        props: {
          shape: 'RECTANGLE',
          fill: P.textMuted,
        } as ShapeProps,
        semantic: { role: 'connector', weight: 'decorative' },
      });
    }
  }

  level1.forEach((node, i) => {
    const nodeX = level1StartX + i * (nodeW + level1Gap);
    const nodeCenterX = nodeX + nodeW / 2;

    // Vertical connector to this node
    elements.push({
      id: id(),
      type: 'connector',
      x: nodeCenterX - 0.02,
      y: rootY + nodeH + 0.3,
      w: 0.04,
      h: level1Y - (rootY + nodeH + 0.3),
      props: {
        style: 'solid',
        color: P.textMuted,
        weight: 2,
      } as ConnectorProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });

    // Node card
    elements.push({
      id: id(),
      type: 'shape',
      x: nodeX,
      y: level1Y,
      w: nodeW,
      h: nodeH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.accent,
        rectRadius: 0.08,
      } as ShapeProps,
      semantic: { role: 'org_node', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: nodeX + 0.1,
      y: level1Y + 0.1,
      w: nodeW - 0.2,
      h: nodeH * 0.5,
      props: {
        content: node.title,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'bottom',
      } as TextProps,
      semantic: { role: 'node_title', weight: 'secondary' },
      hierarchy: { depth: 2, visual_priority: 0.9, reading_order: i + 3 },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: nodeX + 0.1,
      y: level1Y + nodeH * 0.5,
      w: nodeW - 0.2,
      h: nodeH * 0.4,
      props: {
        content: node.subtitle || '',
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: 'FFFFFF',
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'node_subtitle', weight: 'tertiary' },
    });
  });

  // LEVEL 2 NODES (if any)
  const level2 = orgData.level2 || [];
  if (level2.length > 0) {
    const level2Y = 3.6;
    const level2NodeW = 1.5;
    const level2NodeH = 0.65;
    const level2Gap = GAP.SM;
    const level2TotalW = level2.length * level2NodeW + (level2.length - 1) * level2Gap;
    const level2StartX = centerX - level2TotalW / 2;

    level2.slice(0, 6).forEach((node, i) => {
      const nodeX = level2StartX + i * (level2NodeW + level2Gap);

      // Node card
      elements.push({
        id: id(),
        type: 'shape',
        x: nodeX,
        y: level2Y,
        w: level2NodeW,
        h: level2NodeH,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.secondary,
          rectRadius: 0.06,
        } as ShapeProps,
        semantic: { role: 'org_node', weight: 'tertiary' },
      });

      elements.push({
        id: id(),
        type: 'text',
        x: nodeX + 0.08,
        y: level2Y + 0.08,
        w: level2NodeW - 0.16,
        h: level2NodeH * 0.5,
        props: {
          content: node.title,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.header,
          color: 'FFFFFF',
          bold: true,
          align: 'center',
          valign: 'bottom',
        } as TextProps,
        semantic: { role: 'node_title', weight: 'tertiary' },
      });

      if (node.subtitle) {
        elements.push({
          id: id(),
          type: 'text',
          x: nodeX + 0.08,
          y: level2Y + level2NodeH * 0.5,
          w: level2NodeW - 0.16,
          h: level2NodeH * 0.4,
          props: {
            content: node.subtitle,
            fontSize: 9,
            fontFace: F.body,
            color: 'FFFFFF',
            align: 'center',
            valign: 'top',
          } as TextProps,
          semantic: { role: 'node_subtitle', weight: 'tertiary' },
        });
      }
    });
  }

  return elements;
}
