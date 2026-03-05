import type {
  SlideElement,
  SlideNarrative,
  PresentationMetadata,
  LayoutArchetype,
} from '../types/index.js';

// Import all template functions
// Original Phase 1 templates
import { composeTitleSlide } from './templates/title-slide.js';
import { composeClosingSlide } from './templates/closing-slide.js';
import { composeStatCalloutTriple } from './templates/stat-callout-triple.js';
import { composeTwoColumn } from './templates/two-column.js';
import { composeIconGrid2x3 } from './templates/icon-grid-2x3.js';
import { composeProcessFlowHorizontal } from './templates/process-flow-horizontal.js';
import { composeCardRow } from './templates/card-row.js';
// Original Phase 2 templates
import { composeStatCalloutSingle } from './templates/stat-callout-single.js';
import { composeStatCalloutQuad } from './templates/stat-callout-quad.js';
import { composeIconGrid2x2 } from './templates/icon-grid-2x2.js';
import { composeCardStack } from './templates/card-stack.js';
import { composeProcessFlowVertical } from './templates/process-flow-vertical.js';
import { composeComparisonSplit } from './templates/comparison-split.js';
import { composeQuoteSlide } from './templates/quote-slide.js';
import { composeTimeline } from './templates/timeline.js';
import { composeDiagramFull } from './templates/diagram-full.js';
import { composeDiagramWithContext } from './templates/diagram-with-context.js';
import { composeHubAndSpoke } from './templates/hub-and-spoke.js';
import { composePyramid } from './templates/pyramid.js';
import { composeDataTable } from './templates/data-table.js';
// New Phase 1: High-Value Business Templates
import { composeSwotAnalysis } from './templates/swot-analysis.js';
import { composeFunnel } from './templates/funnel.js';
import { composeProsCons } from './templates/pros-cons.js';
import { composeChecklist } from './templates/checklist.js';
import { composeVenn2Circle } from './templates/venn-2circle.js';
import { composeCycleDiagram } from './templates/cycle-diagram.js';
import { composeKpiDashboard } from './templates/kpi-dashboard.js';
import { composeBeforeAfter } from './templates/before-after.js';
import { composeTestimonial } from './templates/testimonial.js';
import { composeBarChart } from './templates/bar-chart.js';
import { composePieChart } from './templates/pie-chart.js';
import { composeLineChart } from './templates/line-chart.js';
import { composeOrgChart } from './templates/org-chart.js';
import { composeRoadmap } from './templates/roadmap.js';
import { composePricingTable } from './templates/pricing-table.js';
// New Phase 2: Advanced Diagrams
import { composeQuadrantMatrix } from './templates/quadrant-matrix.js';
import { composeCustomerJourney } from './templates/customer-journey.js';
import { composeGanttChart } from './templates/gantt-chart.js';
import { composeStaircase } from './templates/staircase.js';
import { composeChevronProcess } from './templates/chevron-process.js';
import { composeTargetRings } from './templates/target-rings.js';
import { composeVenn3Circle } from './templates/venn-3circle.js';
import { composeGaugeChart } from './templates/gauge-chart.js';
import { composeFeatureComparison } from './templates/feature-comparison.js';
// New Phase 3: Content & Navigation
import { composeBulletList } from './templates/bullet-list.js';
import { composeNumberedList } from './templates/numbered-list.js';
import { composeAgendaList } from './templates/agenda-list.js';
import { composeSectionDivider } from './templates/section-divider.js';
import { composeThankYou } from './templates/thank-you.js';
import { composeContactSlide } from './templates/contact-slide.js';
import { composeImageFullbleed } from './templates/image-fullbleed.js';
import { composeTeamGrid } from './templates/team-grid.js';
import { composeDonutChart } from './templates/donut-chart.js';
import { composeProgressBars } from './templates/progress-bars.js';
// New Phase 4: Specialized Frameworks
import { composePorterFiveForces } from './templates/porter-five-forces.js';
import { composePestel } from './templates/pestel.js';
import { composeRiskMatrix } from './templates/risk-matrix.js';
import { composeBcgMatrix } from './templates/bcg-matrix.js';
import { composeAnsoffMatrix } from './templates/ansoff-matrix.js';
import { composePriorityMatrix } from './templates/priority-matrix.js';
import { composeOnionDiagram } from './templates/onion-diagram.js';
import { composeHierarchyVertical } from './templates/hierarchy-vertical.js';
import { composeHierarchyHorizontal } from './templates/hierarchy-horizontal.js';
import { composeScreenshotAnnotated } from './templates/screenshot-annotated.js';
import { composeMockupDevice } from './templates/mockup-device.js';
// New Phase 5: Image & Graph Templates
import { composeImageTextSplit } from './templates/image-text-split.js';
import { composeDecisionTree } from './templates/decision-tree.js';
import { composeMindMap } from './templates/mind-map.js';

/**
 * Error thrown when composition fails.
 */
export class ComposerError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ComposerError';
  }
}

/**
 * Type for template composition functions.
 */
type TemplateFunction = (
  slide: SlideNarrative,
  meta: PresentationMetadata
) => SlideElement[];

/**
 * Map of layout archetypes to their template functions.
 * 65 layouts implemented (20 original + 34 Phase 1-3 + 11 Phase 4).
 */
const TEMPLATE_MAP: Partial<Record<LayoutArchetype, TemplateFunction>> = {
  // Original Phase 1 templates
  title_slide: composeTitleSlide,
  closing_slide: composeClosingSlide,
  stat_callout_triple: composeStatCalloutTriple,
  two_column: composeTwoColumn,
  icon_grid_2x3: composeIconGrid2x3,
  process_flow_horizontal: composeProcessFlowHorizontal,
  card_row: composeCardRow,
  // Original Phase 2 templates
  stat_callout_single: composeStatCalloutSingle,
  stat_callout_quad: composeStatCalloutQuad,
  icon_grid_2x2: composeIconGrid2x2,
  card_stack: composeCardStack,
  process_flow_vertical: composeProcessFlowVertical,
  comparison_split: composeComparisonSplit,
  quote_slide: composeQuoteSlide,
  timeline: composeTimeline,
  diagram_full: composeDiagramFull,
  diagram_with_context: composeDiagramWithContext,
  hub_and_spoke: composeHubAndSpoke,
  pyramid: composePyramid,
  data_table: composeDataTable,
  // New Phase 1: High-Value Business Templates
  swot_analysis: composeSwotAnalysis,
  funnel: composeFunnel,
  pros_cons: composeProsCons,
  checklist: composeChecklist,
  venn_2circle: composeVenn2Circle,
  cycle_diagram: composeCycleDiagram,
  kpi_dashboard: composeKpiDashboard,
  before_after: composeBeforeAfter,
  testimonial: composeTestimonial,
  bar_chart: composeBarChart,
  pie_chart: composePieChart,
  line_chart: composeLineChart,
  org_chart: composeOrgChart,
  roadmap: composeRoadmap,
  pricing_table: composePricingTable,
  // New Phase 2: Advanced Diagrams
  quadrant_matrix: composeQuadrantMatrix,
  customer_journey: composeCustomerJourney,
  gantt_chart: composeGanttChart,
  staircase: composeStaircase,
  chevron_process: composeChevronProcess,
  target_rings: composeTargetRings,
  venn_3circle: composeVenn3Circle,
  gauge_chart: composeGaugeChart,
  feature_comparison: composeFeatureComparison,
  // New Phase 3: Content & Navigation
  bullet_list: composeBulletList,
  numbered_list: composeNumberedList,
  agenda_list: composeAgendaList,
  section_divider: composeSectionDivider,
  thank_you: composeThankYou,
  contact_slide: composeContactSlide,
  image_fullbleed: composeImageFullbleed,
  team_grid: composeTeamGrid,
  donut_chart: composeDonutChart,
  progress_bars: composeProgressBars,
  // New Phase 4: Specialized Frameworks
  porter_five_forces: composePorterFiveForces,
  pestel: composePestel,
  risk_matrix: composeRiskMatrix,
  bcg_matrix: composeBcgMatrix,
  ansoff_matrix: composeAnsoffMatrix,
  priority_matrix: composePriorityMatrix,
  onion_diagram: composeOnionDiagram,
  hierarchy_vertical: composeHierarchyVertical,
  hierarchy_horizontal: composeHierarchyHorizontal,
  screenshot_annotated: composeScreenshotAnnotated,
  mockup_device: composeMockupDevice,
  // New Phase 5: Image & Graph Templates
  image_text_split: composeImageTextSplit,
  decision_tree: composeDecisionTree,
  mind_map: composeMindMap,
};

/**
 * Fallback mappings for any future layouts.
 * All current layouts are implemented, so this is minimal.
 */
const FALLBACK_MAP: Partial<Record<LayoutArchetype, LayoutArchetype>> = {
  // All 20 layouts are now implemented
  // Fallbacks retained for resilience
};

/**
 * Compose a slide from its narrative definition.
 *
 * @param slide - The slide narrative with content and layout
 * @param meta - Presentation metadata (palette, fonts, tokens)
 * @returns Array of positioned slide elements
 * @throws ComposerError if layout is unknown and no fallback
 */
export function composeSlide(
  slide: SlideNarrative,
  meta: PresentationMetadata
): SlideElement[] {
  let layout = slide.layout;

  // Check if template exists
  let templateFn = TEMPLATE_MAP[layout];

  // If not, try fallback
  if (!templateFn) {
    const fallbackLayout = FALLBACK_MAP[layout];
    if (fallbackLayout) {
      templateFn = TEMPLATE_MAP[fallbackLayout];
      layout = fallbackLayout;
    }
  }

  // Final check
  if (!templateFn) {
    // Default to two_column as ultimate fallback
    templateFn = TEMPLATE_MAP.two_column;
    if (!templateFn) {
      throw new ComposerError(`No template found for layout: ${slide.layout}`);
    }
  }

  return templateFn(slide, meta);
}

/**
 * Get list of implemented layouts.
 */
export function getImplementedLayouts(): LayoutArchetype[] {
  return Object.keys(TEMPLATE_MAP) as LayoutArchetype[];
}

/**
 * Check if a layout is fully implemented.
 */
export function isLayoutImplemented(layout: LayoutArchetype): boolean {
  return layout in TEMPLATE_MAP;
}

/**
 * Get the fallback layout for an unimplemented layout.
 */
export function getFallbackLayout(layout: LayoutArchetype): LayoutArchetype | undefined {
  return FALLBACK_MAP[layout];
}

// Re-export algorithms for external use
export * from './algorithms/index.js';

// Re-export individual templates for direct use
// Original Phase 1 templates
export { composeTitleSlide } from './templates/title-slide.js';
export { composeClosingSlide } from './templates/closing-slide.js';
export { composeStatCalloutTriple } from './templates/stat-callout-triple.js';
export { composeTwoColumn } from './templates/two-column.js';
export { composeIconGrid2x3 } from './templates/icon-grid-2x3.js';
export { composeProcessFlowHorizontal } from './templates/process-flow-horizontal.js';
export { composeCardRow } from './templates/card-row.js';
// Original Phase 2 templates
export { composeStatCalloutSingle } from './templates/stat-callout-single.js';
export { composeStatCalloutQuad } from './templates/stat-callout-quad.js';
export { composeIconGrid2x2 } from './templates/icon-grid-2x2.js';
export { composeCardStack } from './templates/card-stack.js';
export { composeProcessFlowVertical } from './templates/process-flow-vertical.js';
export { composeComparisonSplit } from './templates/comparison-split.js';
export { composeQuoteSlide } from './templates/quote-slide.js';
export { composeTimeline } from './templates/timeline.js';
export { composeDiagramFull } from './templates/diagram-full.js';
export { composeDiagramWithContext } from './templates/diagram-with-context.js';
export { composeHubAndSpoke } from './templates/hub-and-spoke.js';
export { composePyramid } from './templates/pyramid.js';
export { composeDataTable } from './templates/data-table.js';
// New Phase 1: High-Value Business Templates
export { composeSwotAnalysis } from './templates/swot-analysis.js';
export { composeFunnel } from './templates/funnel.js';
export { composeProsCons } from './templates/pros-cons.js';
export { composeChecklist } from './templates/checklist.js';
export { composeVenn2Circle } from './templates/venn-2circle.js';
export { composeCycleDiagram } from './templates/cycle-diagram.js';
export { composeKpiDashboard } from './templates/kpi-dashboard.js';
export { composeBeforeAfter } from './templates/before-after.js';
export { composeTestimonial } from './templates/testimonial.js';
export { composeBarChart } from './templates/bar-chart.js';
export { composePieChart } from './templates/pie-chart.js';
export { composeLineChart } from './templates/line-chart.js';
export { composeOrgChart } from './templates/org-chart.js';
export { composeRoadmap } from './templates/roadmap.js';
export { composePricingTable } from './templates/pricing-table.js';
// New Phase 2: Advanced Diagrams
export { composeQuadrantMatrix } from './templates/quadrant-matrix.js';
export { composeCustomerJourney } from './templates/customer-journey.js';
export { composeGanttChart } from './templates/gantt-chart.js';
export { composeStaircase } from './templates/staircase.js';
export { composeChevronProcess } from './templates/chevron-process.js';
export { composeTargetRings } from './templates/target-rings.js';
export { composeVenn3Circle } from './templates/venn-3circle.js';
export { composeGaugeChart } from './templates/gauge-chart.js';
export { composeFeatureComparison } from './templates/feature-comparison.js';
// New Phase 3: Content & Navigation
export { composeBulletList } from './templates/bullet-list.js';
export { composeNumberedList } from './templates/numbered-list.js';
export { composeAgendaList } from './templates/agenda-list.js';
export { composeSectionDivider } from './templates/section-divider.js';
export { composeThankYou } from './templates/thank-you.js';
export { composeContactSlide } from './templates/contact-slide.js';
export { composeImageFullbleed } from './templates/image-fullbleed.js';
export { composeTeamGrid } from './templates/team-grid.js';
export { composeDonutChart } from './templates/donut-chart.js';
export { composeProgressBars } from './templates/progress-bars.js';
// New Phase 4: Specialized Frameworks
export { composePorterFiveForces } from './templates/porter-five-forces.js';
export { composePestel } from './templates/pestel.js';
export { composeRiskMatrix } from './templates/risk-matrix.js';
export { composeBcgMatrix } from './templates/bcg-matrix.js';
export { composeAnsoffMatrix } from './templates/ansoff-matrix.js';
export { composePriorityMatrix } from './templates/priority-matrix.js';
export { composeOnionDiagram } from './templates/onion-diagram.js';
export { composeHierarchyVertical } from './templates/hierarchy-vertical.js';
export { composeHierarchyHorizontal } from './templates/hierarchy-horizontal.js';
export { composeScreenshotAnnotated } from './templates/screenshot-annotated.js';
export { composeMockupDevice } from './templates/mockup-device.js';
// New Phase 5: Image & Graph Templates
export { composeImageTextSplit } from './templates/image-text-split.js';
export { composeDecisionTree } from './templates/decision-tree.js';
export { composeMindMap } from './templates/mind-map.js';
