// ---------- Semantic Tags ----------

export type SemanticRole =
  // Core roles
  | 'slide_title' | 'subtitle' | 'body_text' | 'pain_point'
  | 'benefit' | 'hero_stat' | 'supporting_stat' | 'feature'
  | 'process_step' | 'cta_button' | 'quote' | 'attribution'
  | 'icon_label' | 'card_title' | 'card_body'
  | 'section_divider' | 'background_shape' | 'decorative'
  | 'graph_node' | 'graph_edge' | 'graph_group'
  // Extended roles for additional templates
  | 'container' | 'content_card' | 'stat_label' | 'icon'
  | 'item_title' | 'item_description' | 'step_indicator' | 'step_label' | 'step_description'
  | 'connector' | 'column_header' | 'list_item' | 'quote_text' | 'decorative_element'
  | 'table_header_bg' | 'table_header' | 'table_row_bg' | 'table_cell' | 'table_border'
  | 'title_bar' | 'diagram_node' | 'diagram_edge' | 'placeholder' | 'placeholder_text'
  | 'context_heading' | 'context_body' | 'context_bullet'
  | 'spoke_node' | 'spoke_label' | 'hub_node' | 'hub_label'
  | 'pyramid_level' | 'level_title' | 'level_description'
  | 'timeline_axis' | 'timeline_arrow' | 'timeline_marker' | 'event_label' | 'event_description'
  // Additional UI element roles
  | 'tag_pill' | 'progress_bar' | 'badge' | 'divider'
  // Chart and data visualization roles
  | 'chart_background' | 'grid_line' | 'axis_label' | 'data_bar' | 'data_value' | 'data_point'
  | 'legend_swatch' | 'legend_label' | 'legend_value' | 'legend_item'
  | 'segment_indicator' | 'segment_percentage' | 'donut_center' | 'donut_hole' | 'donut_outer'
  | 'center_value' | 'center_label' | 'total_value'
  // Section and layout roles
  | 'section_header' | 'section_title' | 'section_description' | 'section_number'
  | 'accent_bar' | 'header_row' | 'row_background' | 'highlight_column'
  // Comparison and matrix roles
  | 'quadrant_label' | 'quadrant_item' | 'quadrant_label_bg'
  | 'before_container' | 'after_container' | 'transformation_indicator' | 'arrow_icon'
  | 'region_label' | 'venn_circle' | 'circle_label' | 'circle_item' | 'center_highlight'
  // Business template roles
  | 'kpi_card' | 'stat_value' | 'trend_indicator'
  | 'testimonial_card' | 'quote_mark' | 'avatar_placeholder' | 'avatar_initials'
  | 'author_name' | 'author_title' | 'rating'
  | 'pricing_card' | 'plan_name' | 'plan_price' | 'plan_period' | 'feature_item'
  | 'org_node' | 'node_title' | 'node_subtitle' | 'node_label'
  | 'milestone_marker' | 'milestone_date' | 'milestone_card' | 'milestone_title' | 'milestone_description'
  // Process and flow roles
  | 'step_number' | 'step_title' | 'step_platform' | 'step_riser'
  | 'chevron_shape' | 'flow_indicator' | 'detail_card' | 'detail_icon' | 'detail_text'
  | 'stage_marker' | 'stage_label' | 'touchpoint_card' | 'touchpoint_text' | 'emotion_indicator'
  | 'task_label' | 'task_bar_bg' | 'task_progress' | 'task_progress_text' | 'time_header' | 'today_marker' | 'today_label'
  // List roles
  | 'bullet' | 'checkbox' | 'number_bg' | 'agenda_number' | 'agenda_topic' | 'agenda_time'
  | 'progress_background' | 'progress_fill' | 'status_text' | 'metric_label' | 'bar_background' | 'bar_fill' | 'percentage'
  // Contact and closing roles
  | 'closing_message' | 'closing_subtitle' | 'contact_card' | 'contact_icon' | 'contact_label' | 'contact_value' | 'contact_info'
  | 'cta_text' | 'image_placeholder' | 'image_icon' | 'overlay'
  // Team and org roles
  | 'team_card' | 'avatar' | 'initials' | 'member_name' | 'member_role'
  // Target and gauge roles
  | 'target_ring' | 'bullseye' | 'ring_label' | 'ring_number' | 'ring_description' | 'legend_indicator'
  | 'gauge_background' | 'zone_indicator' | 'tick_mark' | 'tick_label' | 'needle_base' | 'needle_tip' | 'gauge_value' | 'gauge_label'
  // Feature comparison roles
  | 'product_header' | 'feature_name' | 'feature_availability'
  // Customer journey roles
  | 'journey_path' | 'journey_progress'
  // Cycle diagram roles
  | 'flow_arrow'
  // Additional misc roles
  | 'line_segment' | 'badge_text' | 'icon_container' | 'grid_background' | 'axis_indicator'
  | 'timeline_bar' | 'timeline_progress' | 'milestone_check' | 'background' | 'decorative_line'
  | 'step_number_bg' | 'growth_arrow' | 'diagram_shape' | 'stage_number' | 'section_label'
  | 'center_label_bg' | 'table_background' | 'supporting_text';

export type Emotion = 'negative' | 'neutral' | 'positive'
  | 'urgent' | 'celebratory';

export type VisualWeight = 'primary' | 'secondary'
  | 'tertiary' | 'decorative' | 'structural';

export type ContentDensity = 'low' | 'medium' | 'high';

export type DataType = 'percentage' | 'currency' | 'count'
  | 'duration' | 'label' | 'descriptive';

export interface SemanticTag {
  role: SemanticRole;
  emotion?: Emotion;
  weight?: VisualWeight;
  group_id?: string;
  group_position?: number;
  group_total?: number;
  content_density?: ContentDensity;
  data_type?: DataType;
}

export interface SpatialTag {
  zone: 'left' | 'center' | 'right' | 'top' | 'bottom' | 'full';
  row?: number;
  column?: number;
  alignment_group?: string;
  neighbors?: string[];
}

export interface HierarchyTag {
  depth: number;           // 0=slide, 1=section, 2=content, 3=detail
  parent_element?: string; // ID of containing element
  visual_priority: number; // 0.0–1.0
  reading_order: number;   // sequential
}

// ---------- Element Types ----------

export type ElementType =
  | 'shape' | 'text' | 'image' | 'icon'
  | 'card' | 'stat_number' | 'icon_circle'
  | 'node' | 'edge' | 'group_box' | 'swimlane'
  | 'connector' | 'tag_pill' | 'progress_bar'
  | 'divider' | 'badge' | 'chart';

export type ShapeType =
  // Basic shapes (existing)
  | 'RECTANGLE' | 'ROUNDED_RECTANGLE' | 'OVAL' | 'LINE'
  | 'TRIANGLE' | 'DIAMOND' | 'ARC' | 'CHEVRON'

  // Flowchart shapes
  | 'FLOWCHART_PROCESS' | 'FLOWCHART_DECISION' | 'FLOWCHART_TERMINATOR'
  | 'FLOWCHART_IO' | 'FLOWCHART_DOCUMENT' | 'FLOWCHART_MULTIDOC'
  | 'FLOWCHART_CONNECTOR' | 'FLOWCHART_DELAY' | 'FLOWCHART_PREDEFINED'
  | 'FLOWCHART_MANUAL_INPUT' | 'FLOWCHART_PREPARATION' | 'FLOWCHART_DISPLAY'
  | 'FLOWCHART_SORT' | 'FLOWCHART_COLLATE' | 'FLOWCHART_OFFPAGE'
  | 'FLOWCHART_OR' | 'FLOWCHART_SUMMING'

  // Callout / Annotation shapes
  | 'CALLOUT_RECT' | 'CALLOUT_ROUND_RECT' | 'CALLOUT_OVAL' | 'CALLOUT_CLOUD'
  | 'CALLOUT_1' | 'CALLOUT_2' | 'CALLOUT_3' | 'BORDER_CALLOUT_1'

  // Arrows (directional/flow)
  | 'ARROW_RIGHT' | 'ARROW_LEFT' | 'ARROW_UP' | 'ARROW_DOWN'
  | 'BENT_ARROW' | 'BENT_UP_ARROW' | 'U_TURN_ARROW' | 'SWOOSH_ARROW'
  | 'LEFT_RIGHT_ARROW' | 'UP_DOWN_ARROW' | 'QUAD_ARROW'
  | 'LEFT_UP_ARROW' | 'LEFT_RIGHT_UP_ARROW'
  | 'LEFT_CIRCULAR_ARROW' | 'LEFT_RIGHT_CIRCULAR'
  | 'CURVED_LEFT_ARROW' | 'CURVED_UP_ARROW' | 'CURVED_RIGHT_ARROW' | 'CURVED_DOWN_ARROW'
  | 'NOTCHED_RIGHT_ARROW' | 'STRIPED_RIGHT_ARROW' | 'BLOCK_ARC'
  | 'CIRCULAR_ARROW' | 'HOME_PLATE'

  // Stars / Badges / Emphasis
  | 'STAR_4' | 'STAR_5' | 'STAR_6' | 'STAR_8' | 'STAR_12' | 'STAR_16' | 'STAR_24' | 'STAR_32'
  | 'SEAL_1' | 'SEAL_2'

  // Decorative / Visual polish
  | 'CLOUD' | 'HEART' | 'MOON' | 'SUN' | 'LIGHTNING' | 'TEARDROP'
  | 'FRAME' | 'FUNNEL' | 'PIE' | 'PIE_WEDGE' | 'WAVE' | 'DOUBLE_WAVE'
  | 'SMILEY' | 'NO_SMOKING' | 'DONUT' | 'CAN' | 'CUBE' | 'BEVEL'

  // Brackets / Braces (grouping/annotation)
  | 'BRACE_PAIR' | 'BRACKET_PAIR' | 'LEFT_BRACE' | 'RIGHT_BRACE'
  | 'LEFT_BRACKET' | 'RIGHT_BRACKET'

  // Tabs / Connectors
  | 'PLAQUE' | 'PLAQUE_TABS' | 'CORNER_TABS' | 'SQUARE_TABS'

  // Math symbols
  | 'MATH_PLUS' | 'MATH_MINUS' | 'MATH_MULTIPLY' | 'MATH_DIVIDE'
  | 'MATH_EQUAL' | 'MATH_NOT_EQUAL' | 'PLUS' | 'CROSS'

  // Gears / Mechanical
  | 'GEAR_6' | 'GEAR_9'

  // Rounded rect variants
  | 'ROUND_2_DIAG' | 'ROUND_2_SAME' | 'SNIP_2_DIAG' | 'SNIP_2_SAME' | 'SNIP_ROUND_RECT'

  // Polygons
  | 'PENTAGON' | 'HEXAGON' | 'HEPTAGON' | 'OCTAGON' | 'DECAGON' | 'DODECAGON'
  | 'RT_TRIANGLE' | 'PARALLELOGRAM' | 'TRAPEZOID' | 'NON_ISO_TRAPEZOID'

  // Ribbons / Scrolls
  | 'RIBBON' | 'RIBBON_2' | 'ELLIPSE_RIBBON' | 'ELLIPSE_RIBBON_2'
  | 'HORIZONTAL_SCROLL' | 'VERTICAL_SCROLL'

  // Misc
  | 'CORNER' | 'HALF_FRAME' | 'DIAG_STRIPE' | 'CHORD' | 'FOLDER_CORNER'
  | 'L_SHAPE' | 'SNIP_1_RECT' | 'SNIP_2_RECT' | 'ROUND_1_RECT' | 'ROUND_2_RECT';

// ---------- Props per Element Type ----------

export interface ShadowConfig {
  type: 'outer' | 'inner';
  blur: number;           // blur radius in points
  offset: number;         // offset in points
  opacity: number;        // 0-1
  color: string;          // hex without #
  angle: number;          // degrees (270 = below)
}

export interface GradientStop {
  color: string;          // hex color without #
  position: number;       // 0-100
}

export interface ShapeGradient {
  stops: GradientStop[];
  direction: 'up' | 'down' | 'left' | 'right' | 'diagonal-down' | 'diagonal-up';
}

export interface ShapeProps {
  shape: ShapeType;
  fill?: string;          // hex color
  gradient?: ShapeGradient; // native gradient fill
  opacity?: number;       // 0–1 (maps to transparency 0–100)
  rectRadius?: number;    // inches, for ROUNDED_RECTANGLE
  line?: { color: string; width: number; dashType?: string };
  rotation?: number;      // degrees
  shadow?: ShadowConfig;  // shadow configuration
}

export interface TextProps {
  content: string;
  fontSize: number;       // points
  fontFace: string;
  color: string;          // hex
  bold?: boolean;
  italic?: boolean;
  align?: 'left' | 'center' | 'right';
  valign?: 'top' | 'middle' | 'bottom';
  lineSpacingMultiple?: number;
  charSpacing?: number;
}

export interface ImageProps {
  src: string;            // path, base64, or URL
  sizing?: 'contain' | 'cover' | 'crop';
  rounding?: number;      // border radius
  altText?: string;
}

export interface CardProps {
  title: string;
  body?: string;
  fill: string;
  accentColor?: string;   // left accent bar color
  titleColor?: string;
  bodyColor?: string;
  shadow?: boolean | ShadowConfig;
  rectRadius?: number;
}

export interface StatNumberProps {
  value: string;          // '85%', '$2.4M', '24/7'
  label: string;
  valueColor: string;
  labelColor: string;
  valueSize?: number;     // fontSize for the big number
  labelSize?: number;
}

export interface IconCircleProps {
  icon: string;           // react-icons name e.g. 'FaShieldAlt'
  bgColor: string;        // circle background hex
  iconColor: string;      // icon fill hex
  label?: string;
  labelColor?: string;
}

export interface NodeProps {
  nodeId?: string;        // Node identifier for graph reference
  label: string;
  sublabel?: string;
  nodeType: 'process' | 'decision' | 'datastore' | 'entry_point'
    | 'exit_point' | 'service' | 'queue' | 'user'
    | 'external' | 'security' | 'monitoring' | 'default';
  icon?: string;
  emphasis?: boolean;
  badge?: string;
}

export interface EdgeProps {
  from_node: string;
  to_node: string;
  waypoints?: Array<{ x: number; y: number }>;
  label?: string;
  style: 'solid' | 'dashed' | 'dotted';
  arrow: 'end' | 'start' | 'both' | 'none';
  critical_path?: boolean;
}

export interface GroupBoxProps {
  label: string;
  fill?: string;
  borderColor?: string;
  borderStyle?: 'solid' | 'dashed';
  labelPosition?: 'top' | 'bottom';
  padding?: number;       // inches
}

export interface SwimlaneProps {
  labels: string[];
  orientation: 'horizontal' | 'vertical';
  dividerStyle?: 'solid' | 'dashed' | 'dotted';
}

export interface ConnectorProps {
  style: 'solid' | 'dashed' | 'dotted';
  color: string;
  weight: number;         // line thickness in px
  arrowEnd?: boolean;
  arrowStart?: boolean;
  flipH?: boolean;        // flip connector horizontally
  flipV?: boolean;        // flip connector vertically
}

export interface TagPillProps {
  text: string;
  borderColor: string;
  textColor: string;
  fill?: string;
}

export interface ProgressBarProps {
  value: number;          // 0–1.0
  color: string;
  trackColor: string;
  height: number;
}

export interface DividerProps {
  color: string;
  thickness: number;
  style: 'solid' | 'dashed' | 'dotted';
}

export interface BadgeProps {
  text: string;
  color: string;
  bgColor: string;
  position: 'top-right' | 'top-left';
}

/**
 * Native chart types supported by PptxGenJS
 */
export type NativeChartType =
  | 'bar'
  | 'bar3D'
  | 'line'
  | 'area'
  | 'pie'
  | 'doughnut'
  | 'scatter';

/**
 * Chart data series for native PptxGenJS charts
 */
export interface ChartSeries {
  name: string;
  labels: string[];
  values: number[];
}

/**
 * Scatter data point
 */
export interface ScatterDataPoint {
  x: number;
  y: number;
}

/**
 * Scatter chart series
 */
export interface ScatterSeries {
  name: string;
  values: ScatterDataPoint[];
}

/**
 * Chart axis configuration
 */
export interface ChartAxisConfig {
  title?: string;
  showTitle?: boolean;
  min?: number;
  max?: number;
  gridLine?: {
    color?: string;
    style?: 'solid' | 'dash' | 'dot' | 'none';
  };
}

/**
 * Chart legend configuration
 */
export interface ChartLegendConfig {
  show?: boolean;
  position?: 'top' | 'bottom' | 'left' | 'right' | 'topRight';
}

/**
 * Props for native chart element
 */
export interface ChartProps {
  /** Chart type */
  chartType: NativeChartType;
  /** Chart data series */
  data: ChartSeries[] | ScatterSeries[];
  /** Chart colors (hex without #) */
  chartColors?: string[];
  /** Show legend */
  showLegend?: boolean;
  /** Legend position */
  legendPos?: 'top' | 'bottom' | 'left' | 'right' | 'topRight';
  /** Show data labels/values */
  showValue?: boolean;
  /** Data label position */
  dataLabelPosition?: 'outEnd' | 'inEnd' | 'center' | 'top' | 'bottom';
  /** Data label font size */
  dataLabelFontSize?: number;
  /** Data label color */
  dataLabelColor?: string;
  /** Data label bold */
  dataLabelFontBold?: boolean;
  /** Chart title */
  chartTitle?: string;
  /** Show chart title */
  showTitle?: boolean;
  /** Category axis configuration */
  catAxis?: ChartAxisConfig;
  /** Value axis configuration */
  valAxis?: ChartAxisConfig;
  /** Bar grouping for bar charts */
  barGrouping?: 'clustered' | 'stacked' | 'percentStacked';
  /** Bar direction */
  barDir?: 'col' | 'bar'; // col = vertical, bar = horizontal
  /** Gap between bars (percentage) */
  barGapWidthPct?: number;
  /** Line smoothing for line charts */
  lineSmooth?: boolean;
  /** Line marker symbol */
  lineDataSymbol?: 'circle' | 'square' | 'diamond' | 'triangle' | 'none';
  /** Line marker size */
  lineDataSymbolSize?: number;
  /** Line thickness */
  lineSize?: number;
  /** Hole size for doughnut charts (percentage) */
  holeSize?: number;
  /** Show percentages for pie/doughnut */
  showPercent?: boolean;
  /** Show leader lines for pie charts */
  showLeaderLines?: boolean;
}

export type ElementProps =
  | ShapeProps
  | TextProps
  | ImageProps
  | CardProps
  | StatNumberProps
  | IconCircleProps
  | NodeProps
  | EdgeProps
  | GroupBoxProps
  | SwimlaneProps
  | ConnectorProps
  | TagPillProps
  | ProgressBarProps
  | DividerProps
  | BadgeProps
  | ChartProps;

// ---------- Positioned Element ----------

export interface SlideElement {
  id: string;             // unique per slide, e.g. 'el_001'
  type: ElementType;
  x: number;              // inches from left
  y: number;              // inches from top
  w: number;              // width in inches
  h: number;              // height in inches
  /** Width alias for w (optional, use w or width) */
  width?: number;
  /** Height alias for h (optional, use w or height) */
  height?: number;
  props: ElementProps;
  semantic?: SemanticTag;
  spatial?: SpatialTag;
  hierarchy?: HierarchyTag;

  // Flattened properties for convenient access (mirrors props)
  /** Text content (text elements) */
  content?: string;
  /** Font size in points */
  fontSize?: number;
  /** Font weight */
  fontWeight?: 'normal' | 'bold';
  /** Font family */
  fontFamily?: string;
  /** Text/icon color */
  color?: string;
  /** Text alignment */
  align?: 'left' | 'center' | 'right';
  /** Fill color (shapes, nodes) */
  fill?: string;
  /** Stroke color */
  stroke?: string;
  /** Stroke width */
  strokeWidth?: number;
  /** Corner radius */
  cornerRadius?: number;
  /** Opacity (0-1) */
  opacity?: number;
  /** Shape type (shape elements) */
  shapeType?: string;
  /** Image source */
  src?: string;
  /** Background color */
  bgColor?: string;
  /** Icon name */
  iconName?: string;
  /** Label text (nodes, icons) */
  label?: string;
  /** Sublabel text (nodes) */
  sublabel?: string;
  /** Node ID for graph nodes */
  nodeId?: string;
  /** Node visual style */
  nodeStyle?: {
    shape?: string;
    fill?: string;
    stroke?: string;
    strokeWidth?: number;
    cornerRadius?: number;
    shadow?: boolean;
  };
  /** Edge visual style */
  edgeStyle?: {
    stroke?: string;
    strokeWidth?: number;
    dashArray?: number[];
    style?: 'solid' | 'dashed' | 'dotted';
    arrowHead?: boolean;
    critical?: boolean;
  };
  /** Edge points for graph edges */
  points?: Array<{ x: number; y: number }>;
  /** Edge label */
  edgeLabel?: string;
  /** Card title */
  title?: string;
  /** Card body */
  body?: string;
  /** Title color */
  titleColor?: string;
  /** Body color */
  bodyColor?: string;
  /** Accent color */
  accentColor?: string;
  /** Shadow enabled */
  shadow?: boolean;
}
