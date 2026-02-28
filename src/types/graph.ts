export type GraphType =
  | 'flowchart' | 'architecture' | 'decision_tree'
  | 'org_chart' | 'sequence' | 'network_topology'
  | 'data_pipeline';

export type GraphDirection =
  | 'top_to_bottom' | 'left_to_right'
  | 'bottom_to_top' | 'right_to_left';

export type NodeType =
  | 'process' | 'decision' | 'datastore' | 'entry_point'
  | 'exit_point' | 'service' | 'queue' | 'user'
  | 'external' | 'security' | 'monitoring';

export interface GraphNode {
  id: string;
  label: string;
  type: NodeType;
  icon?: string;
  sublabel?: string;
  emphasis?: boolean;
}

export interface GraphEdge {
  from: string;
  to: string;
  label?: string;
  style: 'solid' | 'dashed' | 'dotted';
  arrow: 'end' | 'start' | 'both' | 'none';
  critical_path?: boolean;
}

export interface GraphGroup {
  id: string;
  label: string;
  members: string[];
  style?: 'dashed_border' | 'shaded' | 'labeled_band';
}

export interface GraphDefinition {
  graph_type: GraphType;
  direction: GraphDirection;
  nodes: GraphNode[];
  edges: GraphEdge[];
  groups?: GraphGroup[];
}
