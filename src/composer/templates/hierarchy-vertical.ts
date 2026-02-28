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
 * Compose a vertical hierarchy/tree diagram layout.
 *
 * Structure:
 * - Title at top
 * - Top-down tree with parent-child relationships
 * - Connectors between levels
 */
export function composeHierarchyVertical(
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
    root: { title: 'CEO', subtitle: 'Chief Executive' },
    level1: [
      { title: 'CTO', subtitle: 'Technology' },
      { title: 'CFO', subtitle: 'Finance' },
      { title: 'COO', subtitle: 'Operations' },
    ],
    level2: [
      { title: 'Dev Lead', subtitle: 'Engineering' },
      { title: 'DevOps', subtitle: 'Infrastructure' },
      { title: 'Controller', subtitle: 'Accounting' },
      { title: 'Analyst', subtitle: 'Planning' },
      { title: 'PM', subtitle: 'Projects' },
      { title: 'HR', subtitle: 'People' },
    ],
  };

  const hierarchy = slide.orgChart || defaultHierarchy;
  const nodeW = 1.5;
  const nodeH = 0.8;
  const levelGap = 1.0;
  const startY = 1.3;

  // Level 0: Root node
  const rootX = SLIDE.MARGIN + SLIDE.CONTENT_W / 2 - nodeW / 2;
  const rootY = startY;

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
    h: 0.35,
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
      y: rootY + 0.4,
      w: nodeW,
      h: 0.3,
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

  // Level 1: Direct reports
  const level1 = hierarchy.level1 || [];
  const level1Y = rootY + nodeH + levelGap;
  const level1TotalW = level1.length * nodeW + (level1.length - 1) * GAP.MD;
  const level1StartX = SLIDE.MARGIN + (SLIDE.CONTENT_W - level1TotalW) / 2;

  level1.forEach((node, i) => {
    const nodeX = level1StartX + i * (nodeW + GAP.MD);

    // Connector from root
    elements.push({
      id: id(),
      type: 'connector',
      x: rootX + nodeW / 2,
      y: rootY + nodeH,
      w: nodeX + nodeW / 2 - (rootX + nodeW / 2),
      h: level1Y - (rootY + nodeH),
      props: {
        style: 'solid',
        color: P.textMuted,
        weight: 1,
        arrowEnd: false,
      } as ConnectorProps,
      semantic: { role: 'connector', weight: 'decorative' },
    });

    // Node box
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
        rectRadius: 0.06,
      } as ShapeProps,
      semantic: { role: 'org_node', weight: 'secondary' },
    });

    elements.push({
      id: id(),
      type: 'text',
      x: nodeX,
      y: level1Y + 0.1,
      w: nodeW,
      h: 0.35,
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
        x: nodeX,
        y: level1Y + 0.4,
        w: nodeW,
        h: 0.3,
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

  // Level 2: Sub-reports (distribute under level 1)
  const level2 = hierarchy.level2 || [];
  if (level2.length > 0 && level1.length > 0) {
    const level2Y = level1Y + nodeH + levelGap;
    const nodesPerParent = Math.ceil(level2.length / level1.length);
    const level2NodeW = nodeW * 0.85;
    const level2NodeH = nodeH * 0.85;

    level2.forEach((node, i) => {
      const parentIdx = Math.floor(i / nodesPerParent);
      const siblingIdx = i % nodesPerParent;
      const parentX = level1StartX + parentIdx * (nodeW + GAP.MD);

      // Position under parent
      const offset = (siblingIdx - (nodesPerParent - 1) / 2) * (level2NodeW + GAP.SM * 0.5);
      const nodeX = parentX + nodeW / 2 - level2NodeW / 2 + offset;

      // Connector from parent
      elements.push({
        id: id(),
        type: 'shape',
        x: parentX + nodeW / 2 - 0.02,
        y: level1Y + nodeH,
        w: 0.04,
        h: (level2Y - (level1Y + nodeH)) * 0.4,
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
        x: nodeX,
        y: level2Y,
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
        x: nodeX,
        y: level2Y + 0.08,
        w: level2NodeW,
        h: 0.3,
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
          x: nodeX,
          y: level2Y + 0.35,
          w: level2NodeW,
          h: 0.25,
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
