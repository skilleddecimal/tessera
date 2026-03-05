import type { GraphDefinition } from './graph.js';

export type NarrativeRole =
  | 'title' | 'problem_statement' | 'solution'
  | 'evidence' | 'mechanism' | 'comparison'
  | 'timeline' | 'architecture' | 'cta' | 'closing'
  | 'features' | 'team' | 'pricing' | 'roadmap';

export type LayoutArchetype =
  // Original 20 templates
  | 'title_slide' | 'closing_slide'
  | 'two_column' | 'stat_callout_single'
  | 'stat_callout_triple' | 'stat_callout_quad'
  | 'icon_grid_2x2' | 'icon_grid_2x3'
  | 'card_stack' | 'card_row'
  | 'process_flow_horizontal' | 'process_flow_vertical'
  | 'comparison_split' | 'quote_slide'
  | 'timeline' | 'diagram_full'
  | 'diagram_with_context' | 'hub_and_spoke'
  | 'pyramid' | 'data_table'
  // Phase 1: High-Value Business Templates
  | 'swot_analysis' | 'funnel' | 'pros_cons' | 'checklist'
  | 'venn_2circle' | 'cycle_diagram' | 'kpi_dashboard'
  | 'before_after' | 'testimonial' | 'bar_chart'
  | 'pie_chart' | 'line_chart' | 'org_chart'
  | 'roadmap' | 'pricing_table'
  // Phase 2: Advanced Diagrams
  | 'quadrant_matrix' | 'customer_journey' | 'gantt_chart'
  | 'staircase' | 'chevron_process' | 'target_rings'
  | 'venn_3circle' | 'gauge_chart' | 'feature_comparison'
  // Phase 3: Content & Navigation
  | 'bullet_list' | 'numbered_list' | 'agenda_list'
  | 'section_divider' | 'thank_you' | 'contact_slide'
  | 'image_fullbleed' | 'team_grid' | 'donut_chart'
  | 'progress_bars'
  // Phase 4: Specialized Frameworks
  | 'porter_five_forces' | 'pestel' | 'risk_matrix'
  | 'bcg_matrix' | 'ansoff_matrix' | 'priority_matrix'
  | 'onion_diagram' | 'hierarchy_vertical' | 'hierarchy_horizontal'
  | 'screenshot_annotated' | 'mockup_device'
  // Phase 5: Image & Graph Templates
  | 'image_text_split' | 'decision_tree' | 'mind_map';

export interface ComparisonSide {
  header: string;
  items: string[];
}

export interface ColumnContent {
  bullets?: string[];
}

export interface TimelineEvent {
  date?: string;
  title?: string;
  label?: string;
  description?: string;
  body?: string;
}

export interface SpokeItem {
  title: string;
  body?: string;
  icon?: string;
}

export interface PyramidLevel {
  title: string;
  body?: string;
}

export interface ChartDataPoint {
  label: string;
  value: number;
}

export interface SwotData {
  strengths: string[];
  weaknesses: string[];
  opportunities: string[];
  threats: string[];
}

export interface ChecklistItem {
  text: string;
  checked?: boolean;
}

export interface VennData {
  left: { label: string; items: string[] };
  right: { label: string; items: string[] };
  intersection?: { label: string; items: string[] };
}

export interface Venn3Data {
  circles: Array<{ label: string; items: string[] }>;
  center?: { label: string; items: string[] };
}

export interface OrgChartData {
  root: { title: string; subtitle?: string };
  level1?: Array<{ title: string; subtitle?: string }>;
  level2?: Array<{ title: string; subtitle?: string }>;
}

export interface GaugeData {
  value: number;
  max: number;
  label: string;
  zones?: Array<{ start: number; end: number; color: string; label?: string }>;
}

export interface FeatureComparisonData {
  products: string[];
  features: Array<{ name: string; availability: boolean[] }>;
  highlightColumn?: number;
}

export interface JourneyStage {
  stage: string;
  touchpoint: string;
  emotion?: 'happy' | 'neutral' | 'frustrated' | 'sad' | 'excited';
}

export interface GanttTask {
  name: string;
  start: number;
  duration: number;
  progress: number;
}

export interface QuadrantMatrixData {
  xAxisLabel?: string;
  yAxisLabel?: string;
  quadrants: Array<{ label: string; items: string[] }>;
}

export interface TargetRingData {
  label: string;
  description?: string;
}

export interface AgendaItem {
  topic: string;
  time?: string;
}

export interface TeamMember {
  name: string;
  role: string;
}

export interface PricingPlan {
  name: string;
  price: string;
  period?: string;
  features: string[];
  recommended?: boolean;
  cta?: string;
}

export interface ProgressMetric {
  label: string;
  value: number;
  max?: number;
}

export interface ContactDetails {
  name?: string;
  email?: string;
  phone?: string;
  website?: string;
  address?: string;
}

export interface SlideNarrative {
  role: NarrativeRole;
  layout: LayoutArchetype;
  visual_weight?: 'balanced' | 'left_heavy' | 'right_heavy';
  title?: string;
  subtitle?: string;
  body?: string;
  stats?: Array<{ value: string; label: string; trend?: string }>;
  features?: Array<{ title: string; body: string; icon?: string }>;
  steps?: Array<{ label?: string; title?: string; description?: string; body?: string; icon?: string }>;
  cards?: Array<{ title: string; body: string; accent?: string; icon?: string }>;
  quote?: { text: string; attribution: string };
  comparison?: { left: ComparisonSide; right: ComparisonSide };
  graph?: GraphDefinition;
  // Timeline events
  events?: TimelineEvent[];
  // Hub and spoke
  hub?: { title: string; body?: string };
  spokes?: SpokeItem[];
  // Pyramid levels
  levels?: PyramidLevel[];
  // Two-column bullet content
  left?: ColumnContent;
  right?: ColumnContent;
  // Closing slide
  cta?: string;
  contact?: string;
  // New template data
  chartData?: ChartDataPoint[];
  /** Funnel stages - alias for chartData for clarity */
  funnelStages?: ChartDataPoint[];
  /** Funnel stages raw data (backwards compatible) */
  stages?: Array<{ label: string; value: number | string; description?: string }>;
  swot?: SwotData;
  checklist?: ChecklistItem[];
  bulletItems?: string[];
  venn?: VennData;
  venn3?: Venn3Data;
  orgChart?: OrgChartData;
  gaugeData?: GaugeData;
  featureComparison?: FeatureComparisonData;
  journeyStages?: JourneyStage[];
  ganttTasks?: GanttTask[];
  ganttTimeUnits?: string[];
  quadrantMatrix?: QuadrantMatrixData;
  targetRings?: TargetRingData[];
  agendaItems?: AgendaItem[];
  teamMembers?: TeamMember[];
  pricingPlans?: PricingPlan[];
  progressMetrics?: ProgressMetric[];
  contactDetails?: ContactDetails;
  sectionNumber?: number;
  // Image support
  /** URL or path to image for image-based templates */
  image_url?: string;
  /** Position of image in split layouts */
  image_position?: 'left' | 'right' | 'background' | 'center';
}

export interface ColorPalette {
  primary: string;     // main dark color
  secondary: string;   // supporting color
  accent: string;      // highlight/CTA color
  background: string;  // slide background
  cardBg: string;      // card/block background
  /** Card background alias */
  cardBackground?: string;
  text: string;        // primary text
  /** Text primary alias for text */
  textPrimary?: string;
  textMuted: string;   // secondary text
  success: string;
  warning: string;
  danger: string;
}

export interface FontPairing {
  header: string;      // e.g. 'Trebuchet MS'
  /** Heading alias for header */
  heading?: string;
  body: string;        // e.g. 'Calibri'
}

export interface BrandTokens {
  border_radius: 'sharp' | 'soft' | 'rounded';
  shadow_style: 'none' | 'subtle' | 'medium' | 'heavy';
  density: 'compact' | 'comfortable' | 'spacious';
  mood: 'professional_dark' | 'corporate_light'
    | 'vibrant' | 'minimal';
  /** Company name for branding */
  company_name?: string;
  /** Logo URL */
  logo_url?: string;
  /** Subtheme ID for visual polish */
  subtheme?: string;
}

/**
 * Gradient configuration for hero/title slides
 */
export interface HeroGradient {
  type: 'vertical' | 'horizontal' | 'diagonal';
  from: string;  // hex color without #
  to: string;    // hex color without #
}

export interface PresentationMetadata {
  title: string;
  narrative_arc: NarrativeRole[];
  palette: ColorPalette;
  fonts: FontPairing;
  brand_tokens: BrandTokens;
  /** Optional gradient for title/closing slides */
  hero_gradient?: HeroGradient;
}

export interface NarrativePlan {
  metadata: PresentationMetadata;
  slides: SlideNarrative[];
}
