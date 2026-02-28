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
 * Compose a horizontal hierarchy/tree diagram layout.
 *
 * Structure:
 * - Title at top
 * - Left-to-right tree with parent-child relationships
 * - Connectors between levels
 */
export function composeHierarchyHorizontal(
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

  // Get hierarchy data from orgChart or features
  const defaultHierarchy = {
    root: { title: 'Organization', subtitle: 'Parent Company' },
    level1: [
      { title: 'Division A', subtitle: 'Products' },
      { title: 'Division B', subtitle: 'Services' },
      { title: 'Division C', subtitle: 'Support' },
    ],
    level2: [
      { title: 'Team 1', subtitle: 'Core' },
      { title: 'Team 2', subtitle: 'Extended' },
      { title: 'Team 3', subtitle: 'Consulting' },
      { title: 'Team 4', subtitle: 'Training' },
      { title: 'Team 5', subtitle: 'Helpdesk' },
      { title: 'Team 6', subtitle: 'Admin' },
    ],
  };

  const hierarchy = slide.orgChart || defaultHierarchy;
  const nodeW = 1.6;
  const nodeH = 0.7;
  const levelGapX = 0.8;
  const nodeGapY = 0.25;
  const startX = SLIDE.MARGIN;
  const startY = 1.4;

  // Calculate vertical positions for each level
  const level1Count = hierarchy.level1?.length || 0;
  const level2Count = hierarchy.level2?.length || 0;
  const maxChildren = Math.max(level1Count, Math.ceil(level2Count / Math.max(level1Count, 1)));
  const totalHeight = maxChildren * (nodeH + nodeGapY) - nodeGapY;
  const centerY = startY + totalHeight / 2;

  // Level 0: Root node
  const rootX = startX;
  const rootY = centerY - nodeH / 2;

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
      rectRadius: 0.06,
    } as ShapeProps,
    semantic: { role: 'org_node', weight: 'primary' },
  });

  elements.push({
    id: id(),
    type: 'text',
    x: rootX,
    y: rootY + 0.1,
    w: nodeW,
    h: 0.3,
    props: {
      content: hierarchy.root.title,
      fontSize: TYPE_SCALE.body_small,
      fontFace: F.header,
      color: 'FFFFFF',
      bold: true,
      align: 'center',
      valign: 'middle',
    } as TextProps,
    semantic: { role: 'node_title', weight: 'primary' },
    hierarchy: { depth: 1, visual_priority: 1.0, reading_order: 2 },
  });

  if (hierarchy.root.subtitle) {
    elements.push({
      id: id(),
      type: 'text',
      x: rootX,
      y: rootY + 0.38,
      w: nodeW,
      h: 0.25,
      props: {
        content: hierarchy.root.subtitle,
        fontSize: TYPE_SCALE.caption,
        fontFace: F.body,
        color: 'FFFFFF',
        align: 'center',
        valign: 'top',
      } as TextProps,
      semantic: { role: 'node_subtitle', weight: 'secondary' },
    });
  }

  // Level 1: Direct children
  const level1 = hierarchy.level1 || [];
  const level1X = rootX + nodeW + levelGapX;
  const level1TotalH = level1.length * (nodeH + nodeGapY) - nodeGapY;
  const level1StartY = centerY - level1TotalH / 2;

  level1.forEach((node, i) => {
    const nodeY = level1StartY + i * (nodeH + nodeGapY);

    // Horizontal connector from root
    elements.push({
      id: id(),
      type: 'shape',
      x: rootX + nodeW,
      y: rootY + nodeH / 2 - 0.02,
      w: levelGapX * 0.4,
      h: 0.04,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
      } as ShapeProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });

    // Vertical connector line
    if (i === 0 || i === level1.length - 1) {
      const connY = i === 0 ? nodeY + nodeH / 2 : level1StartY + nodeH / 2;
      const connH = i === 0 ? rootY + nodeH / 2 - (nodeY + nodeH / 2) : nodeY + nodeH / 2 - (level1StartY + nodeH / 2);
      elements.push({
        id: id(),
        type: 'shape',
        x: rootX + nodeW + levelGapX * 0.4 - 0.02,
        y: Math.min(connY, rootY + nodeH / 2),
        w: 0.04,
        h: Math.abs(connH) + 0.04,
        props: {
          shape: 'RECTANGLE',
          fill: P.textMuted,
        } as ShapeProps,
        semantic: { role: 'connector', weight: 'decorative' },
      });
    }

    // Horizontal connector to node
    elements.push({
      id: id(),
      type: 'shape',
      x: rootX + nodeW + levelGapX * 0.4,
      y: nodeY + nodeH / 2 - 0.02,
      w: levelGapX * 0.6,
      h: 0.04,
      props: {
        shape: 'RECTANGLE',
        fill: P.textMuted,
      } as ShapeProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });

    // Node box
    elements.push({
      id: id(),
      type: 'shape',
      x: level1X,
      y: nodeY,
      w: nodeW,
      h: nodeH,
      props: {
        shape: 'ROUNDED_RECTANGLE',
        fill: P.accent,
        rectRadius: 0.06,
      } as ShapeProps,
      semantic: { role: 'org_node', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: level1X,
      y: nodeY + 0.1,
      w: nodeW,
      h: 0.3,
      props: {
        content: node.title,
        fontSize: TYPE_SCALE.body_small,
        fontFace: F.header,
        color: 'FFFFFF',
        bold: true,
        align: 'center',
        valign: 'middle',
      } as TextProps,
      semantic: { role: 'node_title', weight: 'secondary' },
      hierarchy: { depth: 2, visual_priority: 0.8, reading_order: 3 + i },
    });

    if (node.subtitle) {
      elements.push({
        id: id(),
        type: 'text',
        x: level1X,
        y: nodeY + 0.38,
        w: nodeW,
        h: 0.25,
        props: {
          content: node.subtitle,
          fontSize: TYPE_SCALE.caption,
          fontFace: F.body,
          color: 'FFFFFF',
          align: 'center',
          valign: 'top',
        } as TextProps,
        semantic: { role: 'node_subtitle', weight: 'tertiary' },
      });
    }
  });

  // Level 2: Sub-children (distribute under level 1)
  const level2 = hierarchy.level2 || [];
  if (level2.length > 0 && level1.length > 0) {
    const level2X = level1X + nodeW + levelGapX;
    const nodesPerParent = Math.ceil(level2.length / level1.length);
    const level2NodeW = nodeW * 0.9;
    const level2NodeH = nodeH * 0.85;

    level2.forEach((node, i) => {
      const parentIdx = Math.floor(i / nodesPerParent);
      const siblingIdx = i % nodesPerParent;
      const parentY = level1StartY + parentIdx * (nodeH + nodeGapY);

      // Position next to parent
      const siblingOffset = (siblingIdx - (nodesPerParent - 1) / 2) * (level2NodeH + 0.1);
      const nodeY = parentY + nodeH / 2 - level2NodeH / 2 + siblingOffset;

      // Connector
      elements.push({
        id: id(),
        type: 'shape',
        x: level1X + nodeW,
        y: parentY + nodeH / 2 - 0.015,
        w: levelGapX * 0.5,
        h: 0.03,
        props: {
          shape: 'RECTANGLE',
          fill: P.textMuted,
        } as ShapeProps,
        semantic: { role: 'connector', weight: 'decorative' },
      });

      // Node box
      elements.push({
        id: id(),
        type: 'shape',
        x: level2X,
        y: nodeY,
        w: level2NodeW,
        h: level2NodeH,
        props: {
          shape: 'ROUNDED_RECTANGLE',
          fill: P.cardBg,
          rectRadius: 0.05,
          line: { color: P.secondary, width: 2 },
        } as ShapeProps,
        semantic: { role: 'org_node', weight: 'tertiary' },
      });

      elements.push({
        id: id(),
        type: 'text',
        x: level2X,
        y: nodeY + 0.08,
        w: level2NodeW,
        h: 0.28,
        props: {
          content: node.title,
          fontSize: 11,
          fontFace: F.header,
          color: P.text,
          bold: true,
          align: 'center',
          valign: 'middle',
        } as TextProps,
        semantic: { role: 'node_title', weight: 'tertiary' },
        hierarchy: { depth: 3, visual_priority: 0.6, reading_order: 3 + level1.length + i },
      });

      if (node.subtitle) {
        elements.push({
          id: id(),
          type: 'text',
          x: level2X,
          y: nodeY + 0.35,
          w: level2NodeW,
          h: 0.2,
          props: {
            content: node.subtitle,
            fontSize: 9,
            fontFace: F.body,
            color: P.textMuted,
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
