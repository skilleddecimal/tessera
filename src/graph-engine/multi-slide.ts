/**
 * Multi-Slide Graph Decomposition
 *
 * Splits large graphs (>12 nodes) across multiple slides:
 * - Overview slide with collapsed groups
 * - Detail slides for each group/subsystem
 */

import type { GraphDefinition, GraphNode, GraphEdge, GraphGroup } from '../types/graph.js';

export interface DecomposedGraph {
  /** Overview graph with collapsed groups */
  overview: GraphDefinition;
  /** Detail graphs for each group */
  details: GraphDefinition[];
  /** Mapping of original nodes to their group */
  nodeToGroup: Map<string, string>;
}

/**
 * Check if a graph needs decomposition
 */
export function needsDecomposition(graph: GraphDefinition): boolean {
  return graph.nodes.length > 12;
}

/**
 * Decompose a large graph into multiple slides
 */
export function decomposeGraph(graph: GraphDefinition): DecomposedGraph {
  // If groups are already defined, use them
  if (graph.groups && graph.groups.length > 0) {
    return decomposeByGroups(graph);
  }

  // Otherwise, detect communities
  const communities = detectCommunities(graph);
  return decomposeByCommunities(graph, communities);
}

/**
 * Decompose using predefined groups
 */
function decomposeByGroups(graph: GraphDefinition): DecomposedGraph {
  const groups = graph.groups!;
  const nodeToGroup = new Map<string, string>();

  // Map nodes to groups
  for (const group of groups) {
    for (const nodeId of group.members) {
      nodeToGroup.set(nodeId, group.id);
    }
  }

  // Assign ungrouped nodes to a "misc" group
  const ungroupedNodes: string[] = [];
  for (const node of graph.nodes) {
    if (!nodeToGroup.has(node.id)) {
      ungroupedNodes.push(node.id);
      nodeToGroup.set(node.id, '__misc__');
    }
  }

  if (ungroupedNodes.length > 0) {
    groups.push({
      id: '__misc__',
      label: 'Other',
      members: ungroupedNodes,
    });
  }

  // Create overview graph
  const overview = createOverviewGraph(graph, groups, nodeToGroup);

  // Create detail graphs
  const details = groups.map(group => createDetailGraph(graph, group, nodeToGroup));

  return { overview, details, nodeToGroup };
}

/**
 * Detect communities using connected components and simple clustering
 */
function detectCommunities(graph: GraphDefinition): GraphGroup[] {
  const adjacency = buildAdjacencyList(graph);
  const visited = new Set<string>();
  const communities: GraphGroup[] = [];
  let communityIndex = 0;

  // Find connected components
  for (const node of graph.nodes) {
    if (visited.has(node.id)) continue;

    const component: string[] = [];
    const queue = [node.id];

    while (queue.length > 0) {
      const current = queue.shift()!;
      if (visited.has(current)) continue;

      visited.add(current);
      component.push(current);

      const neighbors = adjacency.get(current) || [];
      for (const neighbor of neighbors) {
        if (!visited.has(neighbor)) {
          queue.push(neighbor);
        }
      }
    }

    // If component is small enough, keep as one community
    if (component.length <= 6) {
      communities.push({
        id: `community_${communityIndex++}`,
        label: `Section ${communityIndex}`,
        members: component,
      });
    } else {
      // Split large components into smaller groups
      const subgroups = splitComponent(component, adjacency);
      for (const subgroup of subgroups) {
        communities.push({
          id: `community_${communityIndex++}`,
          label: `Section ${communityIndex}`,
          members: subgroup,
        });
      }
    }
  }

  return communities;
}

/**
 * Build adjacency list from edges
 */
function buildAdjacencyList(graph: GraphDefinition): Map<string, string[]> {
  const adjacency = new Map<string, string[]>();

  for (const node of graph.nodes) {
    adjacency.set(node.id, []);
  }

  for (const edge of graph.edges) {
    adjacency.get(edge.from)?.push(edge.to);
    adjacency.get(edge.to)?.push(edge.from);
  }

  return adjacency;
}

/**
 * Split a large component into smaller groups
 */
function splitComponent(
  nodeIds: string[],
  adjacency: Map<string, string[]>
): string[][] {
  const targetSize = 5;
  const groups: string[][] = [];
  const used = new Set<string>();

  // Greedy clustering: start from high-degree nodes
  const sortedByDegree = [...nodeIds].sort((a, b) => {
    const degA = adjacency.get(a)?.length || 0;
    const degB = adjacency.get(b)?.length || 0;
    return degB - degA;
  });

  for (const startNode of sortedByDegree) {
    if (used.has(startNode)) continue;

    const group: string[] = [startNode];
    used.add(startNode);

    // Add nearby nodes
    const neighbors = adjacency.get(startNode) || [];
    for (const neighbor of neighbors) {
      if (!used.has(neighbor) && group.length < targetSize) {
        group.push(neighbor);
        used.add(neighbor);
      }
    }

    groups.push(group);
  }

  return groups;
}

/**
 * Decompose using detected communities
 */
function decomposeByCommunities(
  graph: GraphDefinition,
  communities: GraphGroup[]
): DecomposedGraph {
  const nodeToGroup = new Map<string, string>();

  for (const community of communities) {
    for (const nodeId of community.members) {
      nodeToGroup.set(nodeId, community.id);
    }
  }

  const overview = createOverviewGraph(graph, communities, nodeToGroup);
  const details = communities.map(group => createDetailGraph(graph, group, nodeToGroup));

  return { overview, details, nodeToGroup };
}

/**
 * Create overview graph with collapsed groups
 */
function createOverviewGraph(
  graph: GraphDefinition,
  groups: GraphGroup[],
  nodeToGroup: Map<string, string>
): GraphDefinition {
  // Create one node per group
  const overviewNodes: GraphNode[] = groups.map(group => ({
    id: group.id,
    label: group.label,
    type: 'process',
    sublabel: `${group.members.length} items`,
    emphasis: false,
  }));

  // Create edges between groups (based on inter-group edges)
  const interGroupEdges = new Map<string, GraphEdge>();

  for (const edge of graph.edges) {
    const fromGroup = nodeToGroup.get(edge.from);
    const toGroup = nodeToGroup.get(edge.to);

    if (fromGroup && toGroup && fromGroup !== toGroup) {
      const key = `${fromGroup}->${toGroup}`;

      if (!interGroupEdges.has(key)) {
        interGroupEdges.set(key, {
          from: fromGroup,
          to: toGroup,
          style: 'solid',
          arrow: 'end',
        });
      }
    }
  }

  return {
    graph_type: graph.graph_type,
    direction: graph.direction,
    nodes: overviewNodes,
    edges: Array.from(interGroupEdges.values()),
  };
}

/**
 * Create detail graph for a single group
 */
function createDetailGraph(
  graph: GraphDefinition,
  group: GraphGroup,
  nodeToGroup: Map<string, string>
): GraphDefinition {
  const memberSet = new Set(group.members);

  // Include all nodes in the group
  const detailNodes = graph.nodes.filter(node => memberSet.has(node.id));

  // Include internal edges
  const internalEdges = graph.edges.filter(
    edge => memberSet.has(edge.from) && memberSet.has(edge.to)
  );

  // Add stub nodes for external connections
  const stubNodes: GraphNode[] = [];
  const stubEdges: GraphEdge[] = [];
  const addedStubs = new Set<string>();

  for (const edge of graph.edges) {
    const fromInGroup = memberSet.has(edge.from);
    const toInGroup = memberSet.has(edge.to);

    if (fromInGroup && !toInGroup && !addedStubs.has(edge.to)) {
      // Outgoing connection
      const targetGroup = nodeToGroup.get(edge.to);
      const targetGroupObj = graph.groups?.find(g => g.id === targetGroup);

      stubNodes.push({
        id: `stub_${edge.to}`,
        label: targetGroupObj?.label || 'External',
        type: 'external',
        sublabel: '→',
      });
      stubEdges.push({
        from: edge.from,
        to: `stub_${edge.to}`,
        style: 'dashed',
        arrow: 'end',
        label: edge.label,
      });
      addedStubs.add(edge.to);
    }

    if (!fromInGroup && toInGroup && !addedStubs.has(edge.from)) {
      // Incoming connection
      const sourceGroup = nodeToGroup.get(edge.from);
      const sourceGroupObj = graph.groups?.find(g => g.id === sourceGroup);

      stubNodes.push({
        id: `stub_${edge.from}`,
        label: sourceGroupObj?.label || 'External',
        type: 'external',
        sublabel: '←',
      });
      stubEdges.push({
        from: `stub_${edge.from}`,
        to: edge.to,
        style: 'dashed',
        arrow: 'end',
        label: edge.label,
      });
      addedStubs.add(edge.from);
    }
  }

  return {
    graph_type: graph.graph_type,
    direction: graph.direction,
    nodes: [...detailNodes, ...stubNodes],
    edges: [...internalEdges, ...stubEdges],
    groups: [{
      id: group.id,
      label: group.label,
      members: group.members,
      style: 'labeled_band',
    }],
  };
}

/**
 * Get slide titles for decomposed graph
 */
export function getSlideInfo(decomposed: DecomposedGraph): {
  overview: { title: string; subtitle: string };
  details: Array<{ title: string; subtitle: string }>;
} {
  return {
    overview: {
      title: 'System Overview',
      subtitle: `${decomposed.details.length} subsystems`,
    },
    details: decomposed.details.map((detail, i) => {
      const group = detail.groups?.[0];
      return {
        title: group?.label || `Section ${i + 1}`,
        subtitle: `${detail.nodes.length} components`,
      };
    }),
  };
}

/**
 * Estimate the number of slides needed for a graph
 */
export function estimateSlideCount(graph: GraphDefinition): number {
  if (!needsDecomposition(graph)) {
    return 1;
  }

  // 1 overview + details
  const nodeCount = graph.nodes.length;
  const detailSlides = Math.ceil(nodeCount / 6);

  return 1 + detailSlides;
}
