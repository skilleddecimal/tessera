/**
 * Edge Router
 *
 * Post-processes Dagre edge points into clean waypoints.
 * Ensures edges don't overlap node bounding boxes.
 * Converts control points to segmented straight lines.
 */

import type { GraphEdge, GraphNode } from '../types/graph.js';

export interface Point {
  x: number;
  y: number;
}

export interface NodeBounds {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface RoutedEdge {
  from: string;
  to: string;
  points: Point[];
  label?: string;
  labelPosition?: Point;
}

/**
 * Route edges to avoid overlapping nodes
 */
export function routeEdges(
  edges: Array<{
    from: string;
    to: string;
    points: Point[];
    label?: string;
  }>,
  nodes: NodeBounds[]
): RoutedEdge[] {
  return edges.map(edge => {
    const routedPoints = routeEdge(edge.points, edge.from, edge.to, nodes);
    const labelPosition = calculateLabelPosition(routedPoints);

    return {
      from: edge.from,
      to: edge.to,
      points: routedPoints,
      label: edge.label,
      labelPosition,
    };
  });
}

/**
 * Route a single edge to avoid nodes
 */
function routeEdge(
  points: Point[],
  fromId: string,
  toId: string,
  nodes: NodeBounds[]
): Point[] {
  if (points.length < 2) {
    return points;
  }

  // Clean up Dagre's control points - convert to straight line segments
  const cleanedPoints = simplifyPath(points);

  // Check each segment for node intersections
  const result: Point[] = [cleanedPoints[0]];

  for (let i = 1; i < cleanedPoints.length; i++) {
    const prev = result[result.length - 1];
    const curr = cleanedPoints[i];

    // Check if segment intersects any node (except source and target)
    const intersections = findIntersectingNodes(prev, curr, nodes, fromId, toId);

    if (intersections.length > 0) {
      // Route around the first intersection
      const detourPoints = routeAroundNode(prev, curr, intersections[0]);
      result.push(...detourPoints);
    }

    result.push(curr);
  }

  return result;
}

/**
 * Simplify a path by removing redundant control points
 * Convert Bezier-like curves to straight line segments
 */
function simplifyPath(points: Point[]): Point[] {
  if (points.length <= 2) {
    return snapToOrthogonal(points);
  }

  const result: Point[] = [points[0]];
  const tolerance = 0.1; // inches

  for (let i = 1; i < points.length - 1; i++) {
    const prev = result[result.length - 1];
    const curr = points[i];
    const next = points[i + 1];

    // Check if current point is collinear with prev and next
    const cross = crossProduct(
      { x: curr.x - prev.x, y: curr.y - prev.y },
      { x: next.x - curr.x, y: next.y - curr.y }
    );

    // If not collinear (or nearly so), keep the point
    if (Math.abs(cross) > tolerance) {
      result.push(curr);
    }
  }

  result.push(points[points.length - 1]);

  // Apply orthogonal snapping to fix micro-angles
  return snapToOrthogonal(result);
}

/**
 * Snap edge points to be perfectly horizontal or vertical
 * when they're almost aligned (within tolerance).
 * This fixes tilted connector lines caused by floating point errors.
 */
function snapToOrthogonal(points: Point[]): Point[] {
  if (points.length < 2) {
    return points;
  }

  const result: Point[] = [{ ...points[0] }];
  const snapTolerance = 0.08; // inches - snap if within this distance

  for (let i = 1; i < points.length; i++) {
    const prev = result[result.length - 1];
    const curr = { ...points[i] };

    // Calculate differences
    const dx = Math.abs(curr.x - prev.x);
    const dy = Math.abs(curr.y - prev.y);

    // If nearly horizontal (small vertical difference), snap to horizontal
    if (dy < snapTolerance && dx > dy) {
      curr.y = prev.y;
    }
    // If nearly vertical (small horizontal difference), snap to vertical
    else if (dx < snapTolerance && dy > dx) {
      curr.x = prev.x;
    }

    result.push(curr);
  }

  return result;
}

/**
 * Calculate cross product of two vectors
 */
function crossProduct(v1: Point, v2: Point): number {
  return v1.x * v2.y - v1.y * v2.x;
}

/**
 * Find nodes that a line segment intersects
 */
function findIntersectingNodes(
  p1: Point,
  p2: Point,
  nodes: NodeBounds[],
  excludeFrom: string,
  excludeTo: string
): NodeBounds[] {
  return nodes.filter(node => {
    // Skip source and target nodes
    if (node.id === excludeFrom || node.id === excludeTo) {
      return false;
    }

    return lineIntersectsRect(p1, p2, node);
  });
}

/**
 * Check if a line segment intersects a rectangle
 */
function lineIntersectsRect(p1: Point, p2: Point, rect: NodeBounds): boolean {
  // Expand rect slightly for margin
  const margin = 0.1;
  const left = rect.x - margin;
  const right = rect.x + rect.width + margin;
  const top = rect.y - margin;
  const bottom = rect.y + rect.height + margin;

  // Check if line is completely outside
  if ((p1.x < left && p2.x < left) || (p1.x > right && p2.x > right)) return false;
  if ((p1.y < top && p2.y < top) || (p1.y > bottom && p2.y > bottom)) return false;

  // Check if either endpoint is inside
  if (pointInRect(p1, left, right, top, bottom)) return true;
  if (pointInRect(p2, left, right, top, bottom)) return true;

  // Check line intersections with rect edges
  const edges: [Point, Point][] = [
    [{ x: left, y: top }, { x: right, y: top }],     // top
    [{ x: right, y: top }, { x: right, y: bottom }], // right
    [{ x: left, y: bottom }, { x: right, y: bottom }], // bottom
    [{ x: left, y: top }, { x: left, y: bottom }],   // left
  ];

  for (const [e1, e2] of edges) {
    if (linesIntersect(p1, p2, e1, e2)) {
      return true;
    }
  }

  return false;
}

/**
 * Check if a point is inside a rectangle
 */
function pointInRect(
  p: Point,
  left: number,
  right: number,
  top: number,
  bottom: number
): boolean {
  return p.x >= left && p.x <= right && p.y >= top && p.y <= bottom;
}

/**
 * Check if two line segments intersect
 */
function linesIntersect(p1: Point, p2: Point, p3: Point, p4: Point): boolean {
  const d1 = direction(p3, p4, p1);
  const d2 = direction(p3, p4, p2);
  const d3 = direction(p1, p2, p3);
  const d4 = direction(p1, p2, p4);

  if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) &&
      ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) {
    return true;
  }

  // Collinear cases
  if (d1 === 0 && onSegment(p3, p4, p1)) return true;
  if (d2 === 0 && onSegment(p3, p4, p2)) return true;
  if (d3 === 0 && onSegment(p1, p2, p3)) return true;
  if (d4 === 0 && onSegment(p1, p2, p4)) return true;

  return false;
}

/**
 * Calculate direction (cross product)
 */
function direction(p1: Point, p2: Point, p3: Point): number {
  return (p3.x - p1.x) * (p2.y - p1.y) - (p2.x - p1.x) * (p3.y - p1.y);
}

/**
 * Check if point p is on segment p1-p2
 */
function onSegment(p1: Point, p2: Point, p: Point): boolean {
  return p.x >= Math.min(p1.x, p2.x) && p.x <= Math.max(p1.x, p2.x) &&
         p.y >= Math.min(p1.y, p2.y) && p.y <= Math.max(p1.y, p2.y);
}

/**
 * Route around a node by adding detour points
 */
function routeAroundNode(p1: Point, p2: Point, node: NodeBounds): Point[] {
  const margin = 0.2;
  const left = node.x - margin;
  const right = node.x + node.width + margin;
  const top = node.y - margin;
  const bottom = node.y + node.height + margin;

  // Determine which side to route around
  const centerX = node.x + node.width / 2;
  const centerY = node.y + node.height / 2;

  const midX = (p1.x + p2.x) / 2;
  const midY = (p1.y + p2.y) / 2;

  // Go around the side closest to the line's midpoint
  const goLeft = midX < centerX;
  const goTop = midY < centerY;

  const detourPoints: Point[] = [];

  if (goLeft && goTop) {
    // Route around top-left corner
    detourPoints.push({ x: left, y: p1.y });
    detourPoints.push({ x: left, y: top });
    detourPoints.push({ x: p2.x, y: top });
  } else if (goLeft && !goTop) {
    // Route around bottom-left corner
    detourPoints.push({ x: left, y: p1.y });
    detourPoints.push({ x: left, y: bottom });
    detourPoints.push({ x: p2.x, y: bottom });
  } else if (!goLeft && goTop) {
    // Route around top-right corner
    detourPoints.push({ x: right, y: p1.y });
    detourPoints.push({ x: right, y: top });
    detourPoints.push({ x: p2.x, y: top });
  } else {
    // Route around bottom-right corner
    detourPoints.push({ x: right, y: p1.y });
    detourPoints.push({ x: right, y: bottom });
    detourPoints.push({ x: p2.x, y: bottom });
  }

  return detourPoints;
}

/**
 * Calculate the best position for an edge label
 */
function calculateLabelPosition(points: Point[]): Point {
  if (points.length === 0) {
    return { x: 0, y: 0 };
  }

  if (points.length === 1) {
    return points[0];
  }

  // Find the midpoint of the path
  let totalLength = 0;
  const segmentLengths: number[] = [];

  for (let i = 1; i < points.length; i++) {
    const dx = points[i].x - points[i - 1].x;
    const dy = points[i].y - points[i - 1].y;
    const length = Math.sqrt(dx * dx + dy * dy);
    segmentLengths.push(length);
    totalLength += length;
  }

  // Find the point at the middle of the path
  const targetLength = totalLength / 2;
  let accumulatedLength = 0;

  for (let i = 0; i < segmentLengths.length; i++) {
    if (accumulatedLength + segmentLengths[i] >= targetLength) {
      // Interpolate within this segment
      const t = (targetLength - accumulatedLength) / segmentLengths[i];
      return {
        x: points[i].x + t * (points[i + 1].x - points[i].x),
        y: points[i].y + t * (points[i + 1].y - points[i].y) - 0.15, // Offset above line
      };
    }
    accumulatedLength += segmentLengths[i];
  }

  // Fallback to simple midpoint
  const mid = Math.floor(points.length / 2);
  return {
    x: points[mid].x,
    y: points[mid].y - 0.15,
  };
}

/**
 * Create orthogonal edge routing (right angles only)
 */
export function orthogonalRoute(from: Point, to: Point): Point[] {
  // Simple L-shaped routing
  const midX = (from.x + to.x) / 2;

  return [
    from,
    { x: midX, y: from.y },
    { x: midX, y: to.y },
    to,
  ];
}

/**
 * Create a smooth curved path (for SVG rendering)
 */
export function smoothPath(points: Point[]): string {
  if (points.length < 2) return '';

  let path = `M ${points[0].x} ${points[0].y}`;

  if (points.length === 2) {
    path += ` L ${points[1].x} ${points[1].y}`;
    return path;
  }

  // Use quadratic curves for smooth corners
  for (let i = 1; i < points.length - 1; i++) {
    const prev = points[i - 1];
    const curr = points[i];
    const next = points[i + 1];

    // Control point is at the corner
    const startX = (prev.x + curr.x) / 2;
    const startY = (prev.y + curr.y) / 2;
    const endX = (curr.x + next.x) / 2;
    const endY = (curr.y + next.y) / 2;

    if (i === 1) {
      path += ` L ${startX} ${startY}`;
    }

    path += ` Q ${curr.x} ${curr.y} ${endX} ${endY}`;
  }

  path += ` L ${points[points.length - 1].x} ${points[points.length - 1].y}`;

  return path;
}
