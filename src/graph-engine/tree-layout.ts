/**
 * Tree Layout (Reingold-Tilford)
 *
 * Implements the Reingold-Tilford tree layout algorithm.
 * Best for strict tree hierarchies with a single root.
 */

import type { GraphDefinition, GraphNode, GraphEdge } from '../types/index.js';
import type { GraphLayout, PositionedNode, PositionedEdge, PositionedGroup } from './dagre-layout.js';
import { getNodeSize } from './node-styles.js';

/**
 * Options for tree layout.
 */
export interface TreeLayoutOptions {
  /** Available width for the graph (inches) */
  width: number;
  /** Available height for the graph (inches) */
  height: number;
  /** Direction of tree growth */
  direction?: 'top_to_bottom' | 'left_to_right' | 'bottom_to_top' | 'right_to_left';
  /** Minimum horizontal separation between siblings */
  siblingSpacing?: number;
  /** Minimum vertical separation between levels */
  levelSpacing?: number;
  /** Padding around the graph */
  padding?: number;
}

/**
 * Internal tree node with layout data.
 */
interface TreeNode {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  node: GraphNode;
  children: TreeNode[];
  parent?: TreeNode;
  mod: number;       // Modifier for subtree shifting
  prelim: number;    // Preliminary x-coordinate
  thread?: TreeNode; // Thread for contour following
  ancestor: TreeNode;
}

/**
 * Build tree structure from graph.
 */
function buildTree(
  nodes: GraphNode[],
  edges: GraphEdge[],
  rootId?: string
): TreeNode | null {
  if (nodes.length === 0) return null;

  // Build parent-child map
  const childrenMap = new Map<string, string[]>();
  const parentMap = new Map<string, string>();

  for (const node of nodes) {
    childrenMap.set(node.id, []);
  }

  for (const edge of edges) {
    const children = childrenMap.get(edge.from) || [];
    children.push(edge.to);
    childrenMap.set(edge.from, children);
    parentMap.set(edge.to, edge.from);
  }

  // Find root (no parent)
  let root: string | undefined = rootId;
  if (!root) {
    for (const node of nodes) {
      if (!parentMap.has(node.id)) {
        root = node.id;
        break;
      }
    }
  }

  if (!root) {
    root = nodes[0].id;
  }

  // Build tree recursively
  const nodeMap = new Map<string, GraphNode>();
  for (const node of nodes) {
    nodeMap.set(node.id, node);
  }

  function buildNode(id: string, parent?: TreeNode): TreeNode | null {
    const graphNode = nodeMap.get(id);
    if (!graphNode) return null;

    const size = getNodeSize(graphNode.type || 'default');
    const treeNode: TreeNode = {
      id,
      x: 0,
      y: 0,
      width: size.defaultW,
      height: size.defaultH,
      node: graphNode,
      children: [],
      parent,
      mod: 0,
      prelim: 0,
      ancestor: null as unknown as TreeNode,
    };
    treeNode.ancestor = treeNode;

    const childIds = childrenMap.get(id) || [];
    for (const childId of childIds) {
      const childNode = buildNode(childId, treeNode);
      if (childNode) {
        treeNode.children.push(childNode);
      }
    }

    return treeNode;
  }

  return buildNode(root);
}

/**
 * First walk: compute preliminary positions.
 */
function firstWalk(node: TreeNode, siblingSpacing: number): void {
  if (node.children.length === 0) {
    // Leaf node
    if (node.parent && node.parent.children[0] !== node) {
      // Has left sibling
      const siblings = node.parent.children;
      const idx = siblings.indexOf(node);
      const leftSibling = siblings[idx - 1];
      node.prelim = leftSibling.prelim + siblingSpacing + leftSibling.width;
    } else {
      node.prelim = 0;
    }
  } else {
    // Internal node
    let defaultAncestor = node.children[0];

    for (const child of node.children) {
      firstWalk(child, siblingSpacing);
      defaultAncestor = apportion(child, defaultAncestor, siblingSpacing);
    }

    executeShifts(node);

    const leftmost = node.children[0];
    const rightmost = node.children[node.children.length - 1];
    const midpoint = (leftmost.prelim + rightmost.prelim) / 2;

    if (node.parent && node.parent.children[0] !== node) {
      const siblings = node.parent.children;
      const idx = siblings.indexOf(node);
      const leftSibling = siblings[idx - 1];
      node.prelim = leftSibling.prelim + siblingSpacing + leftSibling.width;
      node.mod = node.prelim - midpoint;
    } else {
      node.prelim = midpoint;
    }
  }
}

/**
 * Apportion: handle subtree conflicts.
 */
function apportion(
  node: TreeNode,
  defaultAncestor: TreeNode,
  siblingSpacing: number
): TreeNode {
  if (node.parent && node.parent.children[0] !== node) {
    const siblings = node.parent.children;
    const idx = siblings.indexOf(node);
    const leftSibling = siblings[idx - 1];

    let vInnerRight = node;
    let vOuterRight = node;
    let vInnerLeft = leftSibling;
    let vOuterLeft = node.parent.children[0];

    let sInnerRight = node.mod;
    let sOuterRight = node.mod;
    let sInnerLeft = vInnerLeft.mod;
    let sOuterLeft = vOuterLeft.mod;

    while (nextRight(vInnerLeft) && nextLeft(vInnerRight)) {
      vInnerLeft = nextRight(vInnerLeft)!;
      vInnerRight = nextLeft(vInnerRight)!;
      vOuterLeft = nextLeft(vOuterLeft)!;
      vOuterRight = nextRight(vOuterRight)!;

      vOuterRight.ancestor = node;

      const shift = (vInnerLeft.prelim + sInnerLeft) -
                   (vInnerRight.prelim + sInnerRight) +
                   siblingSpacing + vInnerLeft.width;

      if (shift > 0) {
        moveSubtree(ancestor(vInnerLeft, node, defaultAncestor), node, shift);
        sInnerRight += shift;
        sOuterRight += shift;
      }

      sInnerLeft += vInnerLeft.mod;
      sInnerRight += vInnerRight.mod;
      sOuterLeft += vOuterLeft.mod;
      sOuterRight += vOuterRight.mod;
    }

    if (nextRight(vInnerLeft) && !nextRight(vOuterRight)) {
      vOuterRight.thread = nextRight(vInnerLeft);
      vOuterRight.mod += sInnerLeft - sOuterRight;
    }

    if (nextLeft(vInnerRight) && !nextLeft(vOuterLeft)) {
      vOuterLeft.thread = nextLeft(vInnerRight);
      vOuterLeft.mod += sInnerRight - sOuterLeft;
      defaultAncestor = node;
    }
  }

  return defaultAncestor;
}

function nextLeft(node: TreeNode): TreeNode | undefined {
  return node.children.length > 0 ? node.children[0] : node.thread;
}

function nextRight(node: TreeNode): TreeNode | undefined {
  return node.children.length > 0 ? node.children[node.children.length - 1] : node.thread;
}

function moveSubtree(wl: TreeNode, wr: TreeNode, shift: number): void {
  const siblings = wr.parent?.children || [];
  const wlIdx = siblings.indexOf(wl);
  const wrIdx = siblings.indexOf(wr);
  const subtrees = wrIdx - wlIdx;

  if (subtrees > 0) {
    wr.mod += shift;
    wr.prelim += shift;
  }
}

function executeShifts(node: TreeNode): void {
  let shift = 0;
  let change = 0;

  for (let i = node.children.length - 1; i >= 0; i--) {
    const child = node.children[i];
    child.prelim += shift;
    child.mod += shift;
    change += 0; // Simplified - full algorithm tracks change per node
    shift += 0;
  }
}

function ancestor(
  vil: TreeNode,
  v: TreeNode,
  defaultAncestor: TreeNode
): TreeNode {
  if (v.parent && v.parent.children.includes(vil.ancestor)) {
    return vil.ancestor;
  }
  return defaultAncestor;
}

/**
 * Second walk: compute final positions.
 */
function secondWalk(
  node: TreeNode,
  m: number,
  level: number,
  levelSpacing: number
): void {
  node.x = node.prelim + m;
  node.y = level * levelSpacing;

  for (const child of node.children) {
    secondWalk(child, m + node.mod, level + 1, levelSpacing);
  }
}

/**
 * Normalize positions to fit within bounds.
 */
function normalize(
  root: TreeNode,
  width: number,
  height: number,
  padding: number,
  direction: TreeLayoutOptions['direction']
): void {
  // Collect all nodes
  const allNodes: TreeNode[] = [];
  function collect(node: TreeNode) {
    allNodes.push(node);
    for (const child of node.children) {
      collect(child);
    }
  }
  collect(root);

  if (allNodes.length === 0) return;

  // Find bounds
  const minX = Math.min(...allNodes.map(n => n.x));
  const maxX = Math.max(...allNodes.map(n => n.x + n.width));
  const minY = Math.min(...allNodes.map(n => n.y));
  const maxY = Math.max(...allNodes.map(n => n.y + n.height));

  const graphW = maxX - minX;
  const graphH = maxY - minY;
  const availW = width - 2 * padding;
  const availH = height - 2 * padding;

  // Scale to fit
  const scaleX = graphW > 0 ? availW / graphW : 1;
  const scaleY = graphH > 0 ? availH / graphH : 1;
  const scale = Math.min(scaleX, scaleY, 1);

  // Center
  const offsetX = padding + (availW - graphW * scale) / 2 - minX * scale;
  const offsetY = padding + (availH - graphH * scale) / 2 - minY * scale;

  // Apply transformation based on direction
  for (const node of allNodes) {
    let finalX = node.x * scale + offsetX;
    let finalY = node.y * scale + offsetY;
    let finalW = node.width * scale;
    let finalH = node.height * scale;

    // Rotate based on direction
    if (direction === 'left_to_right') {
      [finalX, finalY] = [finalY, finalX];
      [finalW, finalH] = [finalH, finalW];
    } else if (direction === 'bottom_to_top') {
      finalY = height - finalY - finalH;
    } else if (direction === 'right_to_left') {
      [finalX, finalY] = [height - finalY - finalH, finalX];
      [finalW, finalH] = [finalH, finalW];
    }

    node.x = finalX;
    node.y = finalY;
    node.width = finalW;
    node.height = finalH;
  }
}

/**
 * Layout a tree using Reingold-Tilford algorithm.
 */
export function treeLayout(
  graph: GraphDefinition,
  options: TreeLayoutOptions
): GraphLayout {
  const {
    width,
    height,
    direction = 'top_to_bottom',
    siblingSpacing = 0.4,
    levelSpacing = 1.0,
    padding = 0.2,
  } = options;

  const nodes = graph.nodes || [];
  const edges = graph.edges || [];

  if (nodes.length === 0) {
    return { nodes: [], edges: [], groups: [], width: 0, height: 0 };
  }

  // Build tree
  const root = buildTree(nodes, edges);
  if (!root) {
    return { nodes: [], edges: [], groups: [], width: 0, height: 0 };
  }

  // Run Reingold-Tilford
  firstWalk(root, siblingSpacing);
  secondWalk(root, -root.prelim, 0, levelSpacing);
  normalize(root, width, height, padding, direction);

  // Collect positioned nodes
  const positionedNodes: PositionedNode[] = [];
  function collectNodes(node: TreeNode) {
    positionedNodes.push({
      id: node.id,
      x: node.x,
      y: node.y,
      width: node.width,
      height: node.height,
      node: node.node,
    });
    for (const child of node.children) {
      collectNodes(child);
    }
  }
  collectNodes(root);

  // Create node lookup
  const nodeMap = new Map<string, PositionedNode>();
  for (const node of positionedNodes) {
    nodeMap.set(node.id, node);
  }

  // Calculate edge points
  const positionedEdges: PositionedEdge[] = edges.map(edge => {
    const fromNode = nodeMap.get(edge.from);
    const toNode = nodeMap.get(edge.to);

    const points: Array<{ x: number; y: number }> = [];
    if (fromNode && toNode) {
      points.push({
        x: fromNode.x + fromNode.width / 2,
        y: fromNode.y + fromNode.height / 2,
      });
      points.push({
        x: toNode.x + toNode.width / 2,
        y: toNode.y + toNode.height / 2,
      });
    }

    return {
      from: edge.from,
      to: edge.to,
      points,
      edge,
    };
  });

  // Handle groups
  const positionedGroups: PositionedGroup[] = [];
  if (graph.groups) {
    for (const group of graph.groups) {
      const memberNodes = group.members
        .map(id => nodeMap.get(id))
        .filter((n): n is PositionedNode => n !== undefined);

      if (memberNodes.length === 0) continue;

      const minX = Math.min(...memberNodes.map(n => n.x)) - 0.1;
      const minY = Math.min(...memberNodes.map(n => n.y)) - 0.1;
      const maxX = Math.max(...memberNodes.map(n => n.x + n.width)) + 0.1;
      const maxY = Math.max(...memberNodes.map(n => n.y + n.height)) + 0.1;

      positionedGroups.push({
        id: group.id,
        x: minX,
        y: minY,
        width: maxX - minX,
        height: maxY - minY,
        group,
      });
    }
  }

  // Calculate actual bounds
  const allX = positionedNodes.flatMap(n => [n.x, n.x + n.width]);
  const allY = positionedNodes.flatMap(n => [n.y, n.y + n.height]);
  const actualWidth = allX.length > 0 ? Math.max(...allX) - Math.min(...allX) : 0;
  const actualHeight = allY.length > 0 ? Math.max(...allY) - Math.min(...allY) : 0;

  return {
    nodes: positionedNodes,
    edges: positionedEdges,
    groups: positionedGroups,
    width: actualWidth,
    height: actualHeight,
  };
}
