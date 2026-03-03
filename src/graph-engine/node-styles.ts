/**
 * Node Styles
 *
 * Defines visual styles and dimensions for all graph node types.
 * Used by layout algorithms and the graph composer.
 */

import type { ShapeType } from '../types/index.js';

/**
 * Node type as defined in GraphNode.
 */
export type NodeType =
  | 'process'
  | 'decision'
  | 'datastore'
  | 'entry_point'
  | 'exit_point'
  | 'service'
  | 'queue'
  | 'user'
  | 'external'
  | 'security'
  | 'monitoring'
  | 'default';

/**
 * Node size dimensions in inches.
 */
export interface NodeSize {
  minW: number;
  minH: number;
  defaultW: number;
  defaultH: number;
}

/**
 * Visual style properties for a node type.
 */
export interface NodeVisualStyle {
  shape: ShapeType;
  fillKey: 'primary' | 'secondary' | 'accent' | 'cardBg' | 'success' | 'warning' | 'danger' | 'textMuted';
  textColorKey: 'text' | 'textMuted' | 'white';
  borderColorKey: 'primary' | 'secondary' | 'accent' | 'textMuted' | 'danger';
  borderWidth: number;
  rectRadius: number;
  borderDashed: boolean;
  icon?: string;
}

/**
 * Size configurations for each node type.
 * Dimensions are in inches.
 */
export const NODE_SIZES: Record<NodeType, NodeSize> = {
  process: {
    minW: 1.0,
    minH: 0.6,
    defaultW: 1.6,   // Increased from 1.4 for better text fit
    defaultH: 1.0,   // Increased from 0.8 for better text fit
  },
  decision: {
    minW: 1.2,
    minH: 0.8,
    defaultW: 1.8,   // Increased from 1.6 for better text fit
    defaultH: 1.2,   // Increased from 1.0 for better text fit
  },
  datastore: {
    minW: 1.2,
    minH: 0.5,
    defaultW: 1.8,
    defaultH: 0.65,
  },
  entry_point: {
    minW: 0.8,
    minH: 0.5,
    defaultW: 1.1,
    defaultH: 0.65,
  },
  exit_point: {
    minW: 0.8,
    minH: 0.5,
    defaultW: 1.1,
    defaultH: 0.65,
  },
  service: {
    minW: 1.0,
    minH: 0.6,
    defaultW: 1.6,   // Increased from 1.4 for better text fit
    defaultH: 1.0,   // Increased from 0.8 for better text fit
  },
  queue: {
    minW: 1.0,
    minH: 0.5,
    defaultW: 1.4,
    defaultH: 0.7,
  },
  user: {
    minW: 0.9,
    minH: 0.6,
    defaultW: 1.2,
    defaultH: 0.8,
  },
  external: {
    minW: 1.0,
    minH: 0.6,
    defaultW: 1.4,
    defaultH: 0.8,
  },
  security: {
    minW: 1.0,
    minH: 0.6,
    defaultW: 1.4,
    defaultH: 0.8,
  },
  monitoring: {
    minW: 1.0,
    minH: 0.6,
    defaultW: 1.4,
    defaultH: 0.8,
  },
  default: {
    minW: 1.0,
    minH: 0.6,
    defaultW: 1.6,   // Increased from 1.4 for better text fit
    defaultH: 1.0,   // Increased from 0.8 for better text fit
  },
};

/**
 * Visual style configurations for each node type.
 */
export const NODE_VISUAL_STYLES: Record<NodeType, NodeVisualStyle> = {
  process: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'cardBg',
    textColorKey: 'text',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
  },
  decision: {
    shape: 'DIAMOND',
    fillKey: 'warning',
    textColorKey: 'white',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0,
    borderDashed: false,
    icon: 'FaQuestion',
  },
  datastore: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'success',
    textColorKey: 'white',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
    icon: 'FaDatabase',
  },
  entry_point: {
    shape: 'OVAL',
    fillKey: 'accent',
    textColorKey: 'white',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0,
    borderDashed: false,
    icon: 'FaPlay',
  },
  exit_point: {
    shape: 'OVAL',
    fillKey: 'accent',
    textColorKey: 'white',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0,
    borderDashed: false,
    icon: 'FaStop',
  },
  service: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'cardBg',
    textColorKey: 'text',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
    icon: 'FaServer',
  },
  queue: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'warning',
    textColorKey: 'white',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
    icon: 'FaList',
  },
  user: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'accent',
    textColorKey: 'white',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
    icon: 'FaUser',
  },
  external: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'textMuted',
    textColorKey: 'white',
    borderColorKey: 'textMuted',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: true,
    icon: 'FaCloud',
  },
  security: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'danger',
    textColorKey: 'white',
    borderColorKey: 'danger',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
    icon: 'FaShieldAlt',
  },
  monitoring: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'secondary',
    textColorKey: 'white',
    borderColorKey: 'secondary',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
    icon: 'FaChartLine',
  },
  default: {
    shape: 'ROUNDED_RECTANGLE',
    fillKey: 'cardBg',
    textColorKey: 'text',
    borderColorKey: 'accent',
    borderWidth: 2,
    rectRadius: 0.08,
    borderDashed: false,
  },
};

/**
 * Get node size for a given type.
 */
export function getNodeSize(nodeType: string): NodeSize {
  return NODE_SIZES[nodeType as NodeType] || NODE_SIZES.default;
}

/**
 * Get visual style for a given node type.
 */
export function getNodeVisualStyle(nodeType: string): NodeVisualStyle {
  return NODE_VISUAL_STYLES[nodeType as NodeType] || NODE_VISUAL_STYLES.default;
}

/**
 * Get node dimensions based on type, with scaling factor.
 */
export function getNodeDimensions(
  nodeType: string,
  scale: number = 1.0
): { width: number; height: number } {
  const size = getNodeSize(nodeType);
  return {
    width: size.defaultW * scale,
    height: size.defaultH * scale,
  };
}
