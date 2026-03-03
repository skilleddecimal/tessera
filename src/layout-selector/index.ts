import type { SlideNarrative, LayoutArchetype } from '../types/index.js';

/**
 * Select the optimal layout archetype for a slide based on its content.
 *
 * This is a rule-based v1 implementation. Priority-ordered rules
 * determine the layout based on narrative role and content fields.
 * Will be replaced by a trained XGBoost classifier in Phase 4.
 *
 * @param slide - The slide narrative with extracted content
 * @returns The selected layout archetype
 */
export function selectLayout(slide: SlideNarrative): LayoutArchetype {
  // Rule 1: Explicit override - if layout is already set, return it
  if (slide.layout) {
    return slide.layout;
  }

  // Rule 2: Title/closing based on narrative role
  if (slide.role === 'title') {
    return 'title_slide';
  }
  if (slide.role === 'closing' || slide.role === 'cta') {
    return 'closing_slide';
  }

  // Rule 3: Graph content - diagrams take priority
  if (slide.graph) {
    // If there's also body text, use diagram_with_context
    if (slide.body && slide.body.length > 100) {
      return 'diagram_with_context';
    }
    return 'diagram_full';
  }

  // Rule 4: Quote content
  if (slide.quote) {
    return 'quote_slide';
  }

  // Rule 5: Comparison content
  if (slide.comparison) {
    return 'comparison_split';
  }

  // Rule 6: Process steps
  if (slide.steps && slide.steps.length > 0) {
    if (slide.steps.length <= 6) {
      return 'process_flow_horizontal';
    }
    return 'process_flow_vertical';
  }

  // Rule 6.5: Chart data - select appropriate chart type
  if (slide.chartData && slide.chartData.length > 0) {
    // Check title for hints about chart type
    const titleLower = (slide.title || '').toLowerCase();

    // Trend/time-based data → line chart
    if (
      titleLower.includes('trend') ||
      titleLower.includes('growth') ||
      titleLower.includes('over time') ||
      titleLower.includes('timeline') ||
      titleLower.includes('monthly') ||
      titleLower.includes('quarterly') ||
      titleLower.includes('yearly')
    ) {
      return 'line_chart';
    }

    // Proportion/percentage data → pie or donut chart
    if (
      titleLower.includes('distribution') ||
      titleLower.includes('breakdown') ||
      titleLower.includes('share') ||
      titleLower.includes('portion') ||
      titleLower.includes('composition')
    ) {
      // Check if completion/progress → donut
      if (
        titleLower.includes('complete') ||
        titleLower.includes('progress') ||
        titleLower.includes('status')
      ) {
        return 'donut_chart';
      }
      return 'pie_chart';
    }

    // Default to bar chart for categorical data
    return 'bar_chart';
  }

  // Rule 7: Statistics
  if (slide.stats && slide.stats.length > 0) {
    switch (slide.stats.length) {
      case 1:
        return 'stat_callout_single';
      case 2:
        // Two stats work well in two_column layout
        return 'two_column';
      case 3:
        return 'stat_callout_triple';
      case 4:
        return 'stat_callout_quad';
      default:
        // More than 4 stats - use triple and let overflow be handled
        return 'stat_callout_triple';
    }
  }

  // Rule 8: Features/icons
  if (slide.features && slide.features.length > 0) {
    const count = slide.features.length;
    if (count <= 4) {
      return 'icon_grid_2x2';
    }
    if (count <= 6) {
      return 'icon_grid_2x3';
    }
    // More than 6 features - use card_row
    return 'card_row';
  }

  // Rule 9: Cards
  if (slide.cards && slide.cards.length > 0) {
    const count = slide.cards.length;
    if (count <= 3) {
      return 'card_stack';
    }
    return 'card_row';
  }

  // Rule 10: Timeline narrative role
  if (slide.role === 'timeline' || slide.role === 'roadmap') {
    return 'timeline';
  }

  // Rule 11: Architecture narrative role
  if (slide.role === 'architecture') {
    return 'diagram_full';
  }

  // Rule 12: Image + text layouts
  if (slide.image_url) {
    return 'image_text_split';
  }

  // Rule 13: Decision tree (branching content)
  // Check for decision-related keywords in title or steps
  if (slide.title) {
    const titleLower = slide.title.toLowerCase();
    if (
      titleLower.includes('decision') ||
      titleLower.includes('choose') ||
      titleLower.includes('flowchart') ||
      titleLower.includes('yes/no') ||
      titleLower.includes('if-then')
    ) {
      return 'decision_tree';
    }
  }

  // Rule 14: Mind map (central topic with branches)
  // Use when hub/spokes data is present
  if (slide.hub && slide.spokes && slide.spokes.length > 0) {
    return 'mind_map';
  }
  // Or when title suggests brainstorming/mind mapping
  if (slide.title) {
    const titleLower = slide.title.toLowerCase();
    if (
      titleLower.includes('mind map') ||
      titleLower.includes('brainstorm') ||
      titleLower.includes('concept map') ||
      titleLower.includes('ideas')
    ) {
      return 'mind_map';
    }
  }

  // Rule 15: Default - two_column is the most versatile
  return 'two_column';
}

/**
 * Extract features from a slide for classifier training.
 * Returns a feature vector that can be used by an ML model.
 */
export interface SlideFeatures {
  narrative_role: string;
  content_type: string;
  element_count: number;
  has_statistics: boolean;
  stat_count: number;
  has_process_steps: boolean;
  step_count: number;
  has_comparison: boolean;
  has_quote: boolean;
  has_graph: boolean;
  graph_node_count: number;
  emotional_tone: string;
  text_length: number;
  is_title_slide: boolean;
  is_closing_slide: boolean;
  slide_position: number;
}

/**
 * Extract feature vector from a slide for ML training/inference.
 *
 * @param slide - The slide narrative
 * @param index - Slide index in the presentation
 * @param total - Total number of slides
 * @returns Feature vector for the slide
 */
export function extractFeatures(
  slide: SlideNarrative,
  index: number,
  total: number
): SlideFeatures {
  // Determine content type
  let content_type = 'text_heavy';
  if (slide.graph) content_type = 'diagram';
  else if (slide.stats && slide.stats.length > 0) content_type = 'data_driven';
  else if (slide.steps && slide.steps.length > 0) content_type = 'process';
  else if (slide.comparison) content_type = 'comparison';

  // Count total elements
  let element_count = 0;
  if (slide.title) element_count++;
  if (slide.subtitle) element_count++;
  if (slide.body) element_count++;
  element_count += slide.stats?.length || 0;
  element_count += slide.features?.length || 0;
  element_count += slide.steps?.length || 0;
  element_count += slide.cards?.length || 0;
  if (slide.quote) element_count++;
  if (slide.comparison) element_count += 2;
  element_count += slide.graph?.nodes?.length || 0;

  // Calculate text length
  let text_length = 0;
  if (slide.title) text_length += slide.title.length;
  if (slide.subtitle) text_length += slide.subtitle.length;
  if (slide.body) text_length += slide.body.length;

  // Default emotional tone based on role
  let emotional_tone = 'neutral';
  if (slide.role === 'problem_statement') emotional_tone = 'negative';
  else if (slide.role === 'solution' || slide.role === 'evidence') emotional_tone = 'positive';
  else if (slide.role === 'cta') emotional_tone = 'urgent';

  return {
    narrative_role: slide.role,
    content_type,
    element_count,
    has_statistics: Boolean(slide.stats && slide.stats.length > 0),
    stat_count: slide.stats?.length || 0,
    has_process_steps: Boolean(slide.steps && slide.steps.length > 0),
    step_count: slide.steps?.length || 0,
    has_comparison: Boolean(slide.comparison),
    has_quote: Boolean(slide.quote),
    has_graph: Boolean(slide.graph),
    graph_node_count: slide.graph?.nodes?.length || 0,
    emotional_tone,
    text_length,
    is_title_slide: slide.role === 'title',
    is_closing_slide: slide.role === 'closing' || slide.role === 'cta',
    slide_position: total > 1 ? index / (total - 1) : 0,
  };
}

/**
 * Validate that a layout archetype is valid.
 */
export function isValidLayout(layout: string): layout is LayoutArchetype {
  const validLayouts: Set<string> = new Set([
    // Original 20 templates
    'title_slide', 'closing_slide',
    'two_column', 'stat_callout_single',
    'stat_callout_triple', 'stat_callout_quad',
    'icon_grid_2x2', 'icon_grid_2x3',
    'card_stack', 'card_row',
    'process_flow_horizontal', 'process_flow_vertical',
    'comparison_split', 'quote_slide',
    'timeline', 'diagram_full',
    'diagram_with_context', 'hub_and_spoke',
    'pyramid', 'data_table',
    // Phase 1: High-Value Business Templates
    'swot_analysis', 'funnel', 'pros_cons', 'checklist',
    'venn_2circle', 'cycle_diagram', 'kpi_dashboard',
    'before_after', 'testimonial', 'bar_chart',
    'pie_chart', 'line_chart', 'org_chart',
    'roadmap', 'pricing_table',
    // Phase 2: Advanced Diagrams
    'quadrant_matrix', 'customer_journey', 'gantt_chart',
    'staircase', 'chevron_process', 'target_rings',
    'venn_3circle', 'gauge_chart', 'feature_comparison',
    // Phase 3: Content & Navigation
    'bullet_list', 'numbered_list', 'agenda_list',
    'section_divider', 'thank_you', 'contact_slide',
    'image_fullbleed', 'team_grid', 'donut_chart',
    'progress_bars',
    // Phase 4: Specialized Frameworks
    'porter_five_forces', 'pestel', 'risk_matrix',
    'bcg_matrix', 'ansoff_matrix', 'priority_matrix',
    'onion_diagram', 'hierarchy_vertical', 'hierarchy_horizontal',
    'screenshot_annotated', 'mockup_device',
  ]);
  return validLayouts.has(layout);
}

/**
 * Get metadata about a layout archetype.
 */
export interface LayoutMetadata {
  name: LayoutArchetype;
  description: string;
  minElements: number;
  maxElements: number;
  supportsGraph: boolean;
}

export const LAYOUT_METADATA: Record<LayoutArchetype, LayoutMetadata> = {
  title_slide: {
    name: 'title_slide',
    description: 'Opening slide with title, subtitle, and optional tags',
    minElements: 1,
    maxElements: 6,
    supportsGraph: false,
  },
  closing_slide: {
    name: 'closing_slide',
    description: 'Final slide with CTA and contact info',
    minElements: 1,
    maxElements: 5,
    supportsGraph: false,
  },
  two_column: {
    name: 'two_column',
    description: 'Text on left, visual on right',
    minElements: 2,
    maxElements: 8,
    supportsGraph: false,
  },
  stat_callout_single: {
    name: 'stat_callout_single',
    description: 'One dominant metric centered',
    minElements: 1,
    maxElements: 3,
    supportsGraph: false,
  },
  stat_callout_triple: {
    name: 'stat_callout_triple',
    description: 'Three key metrics side by side',
    minElements: 3,
    maxElements: 7,
    supportsGraph: false,
  },
  stat_callout_quad: {
    name: 'stat_callout_quad',
    description: 'Four metrics in a row',
    minElements: 4,
    maxElements: 8,
    supportsGraph: false,
  },
  icon_grid_2x2: {
    name: 'icon_grid_2x2',
    description: '4 features in 2x2 grid',
    minElements: 4,
    maxElements: 5,
    supportsGraph: false,
  },
  icon_grid_2x3: {
    name: 'icon_grid_2x3',
    description: '6 features in 2x3 grid',
    minElements: 6,
    maxElements: 7,
    supportsGraph: false,
  },
  card_stack: {
    name: 'card_stack',
    description: '2-3 vertical cards',
    minElements: 2,
    maxElements: 4,
    supportsGraph: false,
  },
  card_row: {
    name: 'card_row',
    description: '3-4 horizontal cards',
    minElements: 3,
    maxElements: 5,
    supportsGraph: false,
  },
  process_flow_horizontal: {
    name: 'process_flow_horizontal',
    description: '3-6 steps with connectors',
    minElements: 3,
    maxElements: 12,
    supportsGraph: false,
  },
  process_flow_vertical: {
    name: 'process_flow_vertical',
    description: '4-8 steps with descriptions',
    minElements: 4,
    maxElements: 16,
    supportsGraph: false,
  },
  comparison_split: {
    name: 'comparison_split',
    description: 'Before/after or A vs B',
    minElements: 2,
    maxElements: 12,
    supportsGraph: false,
  },
  quote_slide: {
    name: 'quote_slide',
    description: 'Large testimonial or insight',
    minElements: 1,
    maxElements: 3,
    supportsGraph: false,
  },
  timeline: {
    name: 'timeline',
    description: 'Chronological events',
    minElements: 3,
    maxElements: 8,
    supportsGraph: false,
  },
  diagram_full: {
    name: 'diagram_full',
    description: 'Flowchart fills entire slide',
    minElements: 1,
    maxElements: 30,
    supportsGraph: true,
  },
  diagram_with_context: {
    name: 'diagram_with_context',
    description: '60% diagram + 40% text',
    minElements: 2,
    maxElements: 20,
    supportsGraph: true,
  },
  hub_and_spoke: {
    name: 'hub_and_spoke',
    description: 'Central node with radiating items',
    minElements: 3,
    maxElements: 10,
    supportsGraph: true,
  },
  pyramid: {
    name: 'pyramid',
    description: 'Hierarchical stacked layers',
    minElements: 3,
    maxElements: 6,
    supportsGraph: false,
  },
  data_table: {
    name: 'data_table',
    description: 'Structured tabular data',
    minElements: 2,
    maxElements: 30,
    supportsGraph: false,
  },
  // Phase 1: High-Value Business Templates
  swot_analysis: {
    name: 'swot_analysis',
    description: '2x2 SWOT analysis grid',
    minElements: 4,
    maxElements: 20,
    supportsGraph: false,
  },
  funnel: {
    name: 'funnel',
    description: 'Narrowing stages funnel diagram',
    minElements: 3,
    maxElements: 8,
    supportsGraph: false,
  },
  pros_cons: {
    name: 'pros_cons',
    description: 'Two-column pros and cons comparison',
    minElements: 2,
    maxElements: 16,
    supportsGraph: false,
  },
  checklist: {
    name: 'checklist',
    description: 'Checkbox items with status indicators',
    minElements: 3,
    maxElements: 12,
    supportsGraph: false,
  },
  venn_2circle: {
    name: 'venn_2circle',
    description: 'Two overlapping circles showing relationships',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  cycle_diagram: {
    name: 'cycle_diagram',
    description: 'Circular repeating process flow',
    minElements: 3,
    maxElements: 8,
    supportsGraph: false,
  },
  kpi_dashboard: {
    name: 'kpi_dashboard',
    description: '4-6 metric cards in a grid layout',
    minElements: 4,
    maxElements: 8,
    supportsGraph: false,
  },
  before_after: {
    name: 'before_after',
    description: 'Side-by-side transformation comparison',
    minElements: 2,
    maxElements: 12,
    supportsGraph: false,
  },
  testimonial: {
    name: 'testimonial',
    description: 'Quote with photo and attribution',
    minElements: 2,
    maxElements: 5,
    supportsGraph: false,
  },
  bar_chart: {
    name: 'bar_chart',
    description: 'Horizontal or vertical bar comparison',
    minElements: 2,
    maxElements: 12,
    supportsGraph: false,
  },
  pie_chart: {
    name: 'pie_chart',
    description: 'Proportional segments visualization',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  line_chart: {
    name: 'line_chart',
    description: 'Trend line over time',
    minElements: 3,
    maxElements: 15,
    supportsGraph: false,
  },
  org_chart: {
    name: 'org_chart',
    description: 'Hierarchical organizational tree',
    minElements: 2,
    maxElements: 15,
    supportsGraph: true,
  },
  roadmap: {
    name: 'roadmap',
    description: 'Timeline with milestones',
    minElements: 3,
    maxElements: 10,
    supportsGraph: false,
  },
  pricing_table: {
    name: 'pricing_table',
    description: '3-tier pricing cards comparison',
    minElements: 2,
    maxElements: 4,
    supportsGraph: false,
  },
  // Phase 2: Advanced Diagrams
  quadrant_matrix: {
    name: 'quadrant_matrix',
    description: '2x2 positioning grid (BCG, priority matrix)',
    minElements: 4,
    maxElements: 20,
    supportsGraph: false,
  },
  customer_journey: {
    name: 'customer_journey',
    description: 'Stage-based customer experience path',
    minElements: 3,
    maxElements: 10,
    supportsGraph: false,
  },
  gantt_chart: {
    name: 'gantt_chart',
    description: 'Time-based task bars for project planning',
    minElements: 2,
    maxElements: 15,
    supportsGraph: false,
  },
  staircase: {
    name: 'staircase',
    description: 'Ascending steps showing growth stages',
    minElements: 3,
    maxElements: 8,
    supportsGraph: false,
  },
  chevron_process: {
    name: 'chevron_process',
    description: 'Arrow-shaped process steps',
    minElements: 3,
    maxElements: 6,
    supportsGraph: false,
  },
  target_rings: {
    name: 'target_rings',
    description: 'Concentric circles showing goals/focus areas',
    minElements: 2,
    maxElements: 6,
    supportsGraph: false,
  },
  venn_3circle: {
    name: 'venn_3circle',
    description: 'Three overlapping circles for complex relationships',
    minElements: 3,
    maxElements: 12,
    supportsGraph: false,
  },
  gauge_chart: {
    name: 'gauge_chart',
    description: 'Speedometer-style dial for single KPI',
    minElements: 1,
    maxElements: 5,
    supportsGraph: false,
  },
  feature_comparison: {
    name: 'feature_comparison',
    description: 'Multi-row feature checkmark comparison table',
    minElements: 4,
    maxElements: 25,
    supportsGraph: false,
  },
  // Phase 3: Content & Navigation
  bullet_list: {
    name: 'bullet_list',
    description: 'Simple bullet point list',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  numbered_list: {
    name: 'numbered_list',
    description: 'Ordered numbered steps',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  agenda_list: {
    name: 'agenda_list',
    description: 'Meeting agenda with time slots',
    minElements: 2,
    maxElements: 8,
    supportsGraph: false,
  },
  section_divider: {
    name: 'section_divider',
    description: 'Bold section header for transitions',
    minElements: 1,
    maxElements: 3,
    supportsGraph: false,
  },
  thank_you: {
    name: 'thank_you',
    description: 'Appreciation slide with CTA',
    minElements: 1,
    maxElements: 4,
    supportsGraph: false,
  },
  contact_slide: {
    name: 'contact_slide',
    description: 'Contact information layout',
    minElements: 2,
    maxElements: 8,
    supportsGraph: false,
  },
  image_fullbleed: {
    name: 'image_fullbleed',
    description: 'Full-slide impact image',
    minElements: 1,
    maxElements: 3,
    supportsGraph: false,
  },
  team_grid: {
    name: 'team_grid',
    description: 'Team member cards with photos',
    minElements: 2,
    maxElements: 8,
    supportsGraph: false,
  },
  donut_chart: {
    name: 'donut_chart',
    description: 'Pie chart with center cutout',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  progress_bars: {
    name: 'progress_bars',
    description: 'Multiple horizontal progress bars',
    minElements: 2,
    maxElements: 8,
    supportsGraph: false,
  },
  // Phase 4: Specialized Frameworks
  porter_five_forces: {
    name: 'porter_five_forces',
    description: "Porter's Five Forces competitive analysis",
    minElements: 5,
    maxElements: 15,
    supportsGraph: false,
  },
  pestel: {
    name: 'pestel',
    description: 'PESTEL macro-environment analysis (6 factors)',
    minElements: 6,
    maxElements: 18,
    supportsGraph: false,
  },
  risk_matrix: {
    name: 'risk_matrix',
    description: 'Impact vs likelihood risk assessment grid',
    minElements: 2,
    maxElements: 15,
    supportsGraph: false,
  },
  bcg_matrix: {
    name: 'bcg_matrix',
    description: 'BCG growth-share matrix (stars, cash cows, dogs, question marks)',
    minElements: 4,
    maxElements: 20,
    supportsGraph: false,
  },
  ansoff_matrix: {
    name: 'ansoff_matrix',
    description: 'Ansoff product-market growth matrix',
    minElements: 4,
    maxElements: 20,
    supportsGraph: false,
  },
  priority_matrix: {
    name: 'priority_matrix',
    description: 'Effort vs impact prioritization grid',
    minElements: 4,
    maxElements: 20,
    supportsGraph: false,
  },
  onion_diagram: {
    name: 'onion_diagram',
    description: 'Layered concentric circles (core to periphery)',
    minElements: 2,
    maxElements: 8,
    supportsGraph: false,
  },
  hierarchy_vertical: {
    name: 'hierarchy_vertical',
    description: 'Top-down organizational tree',
    minElements: 2,
    maxElements: 20,
    supportsGraph: true,
  },
  hierarchy_horizontal: {
    name: 'hierarchy_horizontal',
    description: 'Left-to-right organizational tree',
    minElements: 2,
    maxElements: 20,
    supportsGraph: true,
  },
  screenshot_annotated: {
    name: 'screenshot_annotated',
    description: 'Screenshot with numbered callouts',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  mockup_device: {
    name: 'mockup_device',
    description: 'Phone/device frame with feature callouts',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  // Phase 5: Image & Graph Templates
  image_text_split: {
    name: 'image_text_split',
    description: 'Image on one side with text content on the other',
    minElements: 2,
    maxElements: 10,
    supportsGraph: false,
  },
  decision_tree: {
    name: 'decision_tree',
    description: 'Binary decision flow with yes/no branches',
    minElements: 3,
    maxElements: 15,
    supportsGraph: true,
  },
  mind_map: {
    name: 'mind_map',
    description: 'Central topic with radiating branches',
    minElements: 3,
    maxElements: 12,
    supportsGraph: true,
  },
};
