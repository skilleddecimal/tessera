/**
 * Generate a PPTX showcase of all 65 templates for visual review.
 */
import { generateFromPlan } from '../src/index.js';
import type { NarrativePlan, SlideNarrative } from '../src/types/index.js';
import * as path from 'path';

// All 65 templates with sample data
const templateSlides: SlideNarrative[] = [
  // Original 20 templates
  { role: 'title', layout: 'title_slide', title: 'Title Slide Template', subtitle: 'A compelling subtitle goes here' },
  { role: 'closing', layout: 'closing_slide', title: 'Thank You', subtitle: 'Contact us today', cta: 'Get Started', contact: 'hello@example.com' },
  { role: 'evidence', layout: 'two_column', title: 'Two Column Layout', body: 'Left column content with key information', left: { bullets: ['Point one', 'Point two', 'Point three'] }, right: { bullets: ['Detail A', 'Detail B', 'Detail C'] } },
  { role: 'evidence', layout: 'stat_callout_single', title: 'Single Stat Callout', stats: [{ value: '95%', label: 'Customer Satisfaction' }] },
  { role: 'evidence', layout: 'stat_callout_triple', title: 'Triple Stat Callout', stats: [{ value: '50K+', label: 'Users' }, { value: '99.9%', label: 'Uptime' }, { value: '24/7', label: 'Support' }] },
  { role: 'evidence', layout: 'stat_callout_quad', title: 'Quad Stat Callout', stats: [{ value: '100+', label: 'Clients' }, { value: '$5M', label: 'Revenue' }, { value: '45%', label: 'Growth' }, { value: '12', label: 'Awards' }] },
  { role: 'features', layout: 'icon_grid_2x2', title: 'Icon Grid 2x2', features: [{ title: 'Fast', body: 'Lightning speed', icon: 'FaBolt' }, { title: 'Secure', body: 'Enterprise security', icon: 'FaShieldAlt' }, { title: 'Scalable', body: 'Grows with you', icon: 'FaChartLine' }, { title: 'Support', body: '24/7 assistance', icon: 'FaHeadset' }] },
  { role: 'features', layout: 'icon_grid_2x3', title: 'Icon Grid 2x3', features: [{ title: 'Feature 1', body: 'Description', icon: 'FaStar' }, { title: 'Feature 2', body: 'Description', icon: 'FaRocket' }, { title: 'Feature 3', body: 'Description', icon: 'FaCog' }, { title: 'Feature 4', body: 'Description', icon: 'FaHeart' }, { title: 'Feature 5', body: 'Description', icon: 'FaGlobe' }, { title: 'Feature 6', body: 'Description', icon: 'FaUsers' }] },
  { role: 'features', layout: 'card_stack', title: 'Card Stack', cards: [{ title: 'Card One', body: 'First card description' }, { title: 'Card Two', body: 'Second card description' }, { title: 'Card Three', body: 'Third card description' }] },
  { role: 'features', layout: 'card_row', title: 'Card Row', cards: [{ title: 'Option A', body: 'First option' }, { title: 'Option B', body: 'Second option' }, { title: 'Option C', body: 'Third option' }] },
  { role: 'mechanism', layout: 'process_flow_horizontal', title: 'Process Flow Horizontal', steps: [{ title: 'Step 1', body: 'Begin' }, { title: 'Step 2', body: 'Process' }, { title: 'Step 3', body: 'Review' }, { title: 'Step 4', body: 'Complete' }] },
  { role: 'mechanism', layout: 'process_flow_vertical', title: 'Process Flow Vertical', steps: [{ title: 'Phase 1', body: 'Discovery' }, { title: 'Phase 2', body: 'Design' }, { title: 'Phase 3', body: 'Development' }, { title: 'Phase 4', body: 'Delivery' }] },
  { role: 'comparison', layout: 'comparison_split', title: 'Comparison Split', comparison: { left: { header: 'Before', items: ['Manual processes', 'Slow turnaround', 'High costs'] }, right: { header: 'After', items: ['Automated workflows', 'Instant results', 'Cost savings'] } } },
  { role: 'evidence', layout: 'quote_slide', title: 'Quote Slide', quote: { text: 'This product transformed our business completely. We saw results within weeks.', attribution: 'Jane Doe, CEO at TechCorp' } },
  { role: 'timeline', layout: 'timeline', title: 'Timeline', events: [{ date: 'Q1', title: 'Launch', description: 'Initial release' }, { date: 'Q2', title: 'Growth', description: 'Expand market' }, { date: 'Q3', title: 'Scale', description: 'Enterprise features' }, { date: 'Q4', title: 'Optimize', description: 'Performance improvements' }] },
  { role: 'architecture', layout: 'diagram_full', title: 'Diagram Full', graph: { nodes: [{ id: 'a', label: 'Start', type: 'entry_point' }, { id: 'b', label: 'Process', type: 'process' }, { id: 'c', label: 'End', type: 'exit_point' }], edges: [{ from: 'a', to: 'b' }, { from: 'b', to: 'c' }] } },
  { role: 'architecture', layout: 'diagram_with_context', title: 'Diagram with Context', body: 'This diagram shows the system architecture with all major components and data flows.', graph: { nodes: [{ id: 'a', label: 'Client', type: 'user' }, { id: 'b', label: 'API', type: 'service' }, { id: 'c', label: 'Database', type: 'datastore' }], edges: [{ from: 'a', to: 'b' }, { from: 'b', to: 'c' }] } },
  { role: 'features', layout: 'hub_and_spoke', title: 'Hub and Spoke', hub: { title: 'Core Platform', body: 'Central system' }, spokes: [{ title: 'Module A', body: 'Feature set' }, { title: 'Module B', body: 'Extensions' }, { title: 'Module C', body: 'Integrations' }, { title: 'Module D', body: 'Analytics' }] },
  { role: 'mechanism', layout: 'pyramid', title: 'Pyramid', levels: [{ title: 'Vision', body: 'Strategic direction' }, { title: 'Strategy', body: 'Long-term plans' }, { title: 'Tactics', body: 'Short-term actions' }, { title: 'Operations', body: 'Daily execution' }] },
  { role: 'evidence', layout: 'data_table', title: 'Data Table', stats: [{ value: 'Product A', label: '$100K' }, { value: 'Product B', label: '$250K' }, { value: 'Product C', label: '$175K' }] },

  // Phase 1: High-Value Business Templates (15)
  { role: 'evidence', layout: 'swot_analysis', title: 'SWOT Analysis', swot: { strengths: ['Strong brand', 'Loyal customers'], weaknesses: ['Limited reach', 'High costs'], opportunities: ['New markets', 'Partnerships'], threats: ['Competition', 'Regulation'] } },
  { role: 'mechanism', layout: 'funnel', title: 'Sales Funnel', steps: [{ title: 'Awareness', body: '10,000 visitors' }, { title: 'Interest', body: '3,000 leads' }, { title: 'Decision', body: '500 opportunities' }, { title: 'Action', body: '100 customers' }] },
  { role: 'comparison', layout: 'pros_cons', title: 'Pros and Cons', comparison: { left: { header: 'Pros', items: ['Cost effective', 'Easy to use', 'Scalable'] }, right: { header: 'Cons', items: ['Learning curve', 'Limited integrations'] } } },
  { role: 'features', layout: 'checklist', title: 'Project Checklist', checklist: [{ text: 'Requirements gathered', checked: true }, { text: 'Design approved', checked: true }, { text: 'Development complete', checked: false }, { text: 'Testing done', checked: false }, { text: 'Deployed to production', checked: false }] },
  { role: 'comparison', layout: 'venn_2circle', title: 'Venn Diagram (2 Circle)', venn: { left: { label: 'Marketing', items: ['Brand awareness', 'Lead generation'] }, right: { label: 'Sales', items: ['Closing deals', 'Account management'] }, intersection: { label: 'Overlap', items: ['Customer focus', 'Revenue goals'] } } },
  { role: 'mechanism', layout: 'cycle_diagram', title: 'Cycle Diagram', steps: [{ title: 'Plan', body: 'Define objectives' }, { title: 'Do', body: 'Execute tasks' }, { title: 'Check', body: 'Review results' }, { title: 'Act', body: 'Improve process' }] },
  { role: 'evidence', layout: 'kpi_dashboard', title: 'KPI Dashboard', stats: [{ value: '$2.4M', label: 'Revenue', trend: '+15%' }, { value: '1,250', label: 'New Customers', trend: '+8%' }, { value: '94%', label: 'Satisfaction', trend: '+2%' }, { value: '45', label: 'NPS Score', trend: '+5' }] },
  { role: 'comparison', layout: 'before_after', title: 'Before & After', comparison: { left: { header: 'Before', items: ['Manual reporting', '2-day turnaround', 'Error-prone'] }, right: { header: 'After', items: ['Automated dashboards', 'Real-time data', '99.9% accuracy'] } } },
  { role: 'evidence', layout: 'testimonial', title: 'Customer Testimonial', quote: { text: 'Implementing this solution reduced our operational costs by 40% in just 6 months.', attribution: 'John Smith, CTO at Acme Inc' } },
  { role: 'evidence', layout: 'bar_chart', title: 'Bar Chart', chartData: [{ label: 'Q1', value: 120 }, { label: 'Q2', value: 180 }, { label: 'Q3', value: 240 }, { label: 'Q4', value: 300 }] },
  { role: 'evidence', layout: 'pie_chart', title: 'Pie Chart', chartData: [{ label: 'Product A', value: 35 }, { label: 'Product B', value: 25 }, { label: 'Product C', value: 20 }, { label: 'Other', value: 20 }] },
  { role: 'evidence', layout: 'line_chart', title: 'Line Chart', chartData: [{ label: 'Jan', value: 50 }, { label: 'Feb', value: 65 }, { label: 'Mar', value: 80 }, { label: 'Apr', value: 95 }, { label: 'May', value: 120 }] },
  { role: 'team', layout: 'org_chart', title: 'Organization Chart', orgChart: { root: { title: 'CEO', subtitle: 'John Doe' }, level1: [{ title: 'CTO', subtitle: 'Jane Smith' }, { title: 'CFO', subtitle: 'Bob Wilson' }, { title: 'COO', subtitle: 'Alice Brown' }] } },
  { role: 'roadmap', layout: 'roadmap', title: 'Product Roadmap', events: [{ date: 'Q1 2024', title: 'MVP Launch', description: 'Core features' }, { date: 'Q2 2024', title: 'Beta Release', description: 'Public testing' }, { date: 'Q3 2024', title: 'V1.0', description: 'Full release' }, { date: 'Q4 2024', title: 'Enterprise', description: 'Advanced features' }] },
  { role: 'pricing', layout: 'pricing_table', title: 'Pricing Plans', pricingPlans: [{ name: 'Starter', price: '$29', period: '/month', features: ['5 users', '10GB storage', 'Email support'] }, { name: 'Pro', price: '$79', period: '/month', features: ['25 users', '100GB storage', 'Priority support'], recommended: true }, { name: 'Enterprise', price: '$199', period: '/month', features: ['Unlimited users', '1TB storage', '24/7 support'] }] },

  // Phase 2: Advanced Diagrams (9)
  { role: 'evidence', layout: 'quadrant_matrix', title: 'Quadrant Matrix', quadrantMatrix: { xAxisLabel: 'Effort', yAxisLabel: 'Impact', quadrants: [{ label: 'Quick Wins', items: ['Task A', 'Task B'] }, { label: 'Major Projects', items: ['Project X'] }, { label: 'Fill-Ins', items: ['Task C'] }, { label: 'Avoid', items: ['Task D'] }] } },
  { role: 'mechanism', layout: 'customer_journey', title: 'Customer Journey', journeyStages: [{ stage: 'Awareness', touchpoint: 'Social media ads', emotion: 'neutral' }, { stage: 'Consideration', touchpoint: 'Website visit', emotion: 'happy' }, { stage: 'Purchase', touchpoint: 'Checkout', emotion: 'excited' }, { stage: 'Retention', touchpoint: 'Support', emotion: 'happy' }] },
  { role: 'roadmap', layout: 'gantt_chart', title: 'Gantt Chart', ganttTasks: [{ name: 'Research', start: 0, duration: 2, progress: 100 }, { name: 'Design', start: 1, duration: 3, progress: 75 }, { name: 'Development', start: 3, duration: 4, progress: 30 }, { name: 'Testing', start: 6, duration: 2, progress: 0 }], ganttTimeUnits: ['Week 1', 'Week 2', 'Week 3', 'Week 4', 'Week 5', 'Week 6', 'Week 7', 'Week 8'] },
  { role: 'mechanism', layout: 'staircase', title: 'Staircase Diagram', steps: [{ title: 'Foundation', body: 'Build the base' }, { title: 'Growth', body: 'Expand reach' }, { title: 'Maturity', body: 'Optimize' }, { title: 'Excellence', body: 'Lead market' }] },
  { role: 'mechanism', layout: 'chevron_process', title: 'Chevron Process', steps: [{ title: 'Discover', body: 'Research needs' }, { title: 'Define', body: 'Set requirements' }, { title: 'Develop', body: 'Build solution' }, { title: 'Deliver', body: 'Ship product' }, { title: 'Delight', body: 'Support users' }] },
  { role: 'evidence', layout: 'target_rings', title: 'Target Rings', targetRings: [{ label: 'Core', description: 'Essential values' }, { label: 'Strategy', description: 'Long-term direction' }, { label: 'Tactics', description: 'Short-term actions' }, { label: 'Operations', description: 'Daily activities' }] },
  { role: 'comparison', layout: 'venn_3circle', title: 'Venn Diagram (3 Circle)', venn3: { circles: [{ label: 'Design', items: ['UX', 'Visual'] }, { label: 'Technology', items: ['Code', 'Infrastructure'] }, { label: 'Business', items: ['Revenue', 'Growth'] }], center: { label: 'Sweet Spot', items: ['Innovation'] } } },
  { role: 'evidence', layout: 'gauge_chart', title: 'Gauge Chart', gaugeData: { value: 72, max: 100, label: 'Performance Score', zones: [{ start: 0, end: 40, color: '#E53E3E', label: 'Poor' }, { start: 40, end: 70, color: '#ECC94B', label: 'Fair' }, { start: 70, end: 100, color: '#38A169', label: 'Good' }] } },
  { role: 'comparison', layout: 'feature_comparison', title: 'Feature Comparison', featureComparison: { products: ['Basic', 'Pro', 'Enterprise'], features: [{ name: 'Users', availability: [true, true, true] }, { name: 'Storage', availability: [true, true, true] }, { name: 'API Access', availability: [false, true, true] }, { name: 'SSO', availability: [false, false, true] }, { name: '24/7 Support', availability: [false, false, true] }], highlightColumn: 1 } },

  // Phase 3: Content & Navigation (10)
  { role: 'features', layout: 'bullet_list', title: 'Bullet List', bulletItems: ['First important point to cover', 'Second key consideration', 'Third critical element', 'Fourth supporting detail', 'Fifth concluding thought'] },
  { role: 'mechanism', layout: 'numbered_list', title: 'Numbered List', steps: [{ title: 'Step One', body: 'Begin with research' }, { title: 'Step Two', body: 'Create a plan' }, { title: 'Step Three', body: 'Execute the plan' }, { title: 'Step Four', body: 'Review results' }] },
  { role: 'features', layout: 'agenda_list', title: 'Meeting Agenda', agendaItems: [{ topic: 'Welcome & Introductions', time: '5 min' }, { topic: 'Project Status Update', time: '15 min' }, { topic: 'Q3 Planning Discussion', time: '20 min' }, { topic: 'Action Items & Next Steps', time: '10 min' }] },
  { role: 'title', layout: 'section_divider', title: 'Section 2', subtitle: 'Market Analysis', sectionNumber: 2 },
  { role: 'closing', layout: 'thank_you', title: 'Thank You!', subtitle: 'Questions?', cta: 'Schedule a Demo' },
  { role: 'closing', layout: 'contact_slide', title: 'Get In Touch', contactDetails: { name: 'Jane Doe', email: 'jane@company.com', phone: '+1 (555) 123-4567', website: 'www.company.com' } },
  { role: 'evidence', layout: 'image_fullbleed', title: 'Full Bleed Image', body: 'A stunning visual to capture attention' },
  { role: 'team', layout: 'team_grid', title: 'Our Team', teamMembers: [{ name: 'Alice Johnson', role: 'CEO' }, { name: 'Bob Smith', role: 'CTO' }, { name: 'Carol White', role: 'CFO' }, { name: 'David Brown', role: 'COO' }] },
  { role: 'evidence', layout: 'donut_chart', title: 'Donut Chart', chartData: [{ label: 'Segment A', value: 40 }, { label: 'Segment B', value: 30 }, { label: 'Segment C', value: 20 }, { label: 'Segment D', value: 10 }] },
  { role: 'evidence', layout: 'progress_bars', title: 'Progress Bars', progressMetrics: [{ label: 'Project Alpha', value: 85, max: 100 }, { label: 'Project Beta', value: 60, max: 100 }, { label: 'Project Gamma', value: 40, max: 100 }, { label: 'Project Delta', value: 95, max: 100 }] },

  // Phase 4: Specialized Frameworks (11)
  { role: 'evidence', layout: 'porter_five_forces', title: "Porter's Five Forces", features: [{ title: 'Threat of New Entrants', body: 'High barriers to entry' }, { title: 'Supplier Power', body: 'Moderate concentration' }, { title: 'Buyer Power', body: 'Price sensitivity high' }, { title: 'Threat of Substitutes', body: 'Limited alternatives' }, { title: 'Industry Rivalry', body: 'Intense competition' }] },
  { role: 'evidence', layout: 'pestel', title: 'PESTEL Analysis', features: [{ title: 'Political', body: 'Government policies, trade regulations' }, { title: 'Economic', body: 'GDP growth, inflation rates' }, { title: 'Social', body: 'Demographics, cultural trends' }, { title: 'Technological', body: 'Innovation, automation' }, { title: 'Environmental', body: 'Sustainability, climate' }, { title: 'Legal', body: 'Compliance, regulations' }] },
  { role: 'evidence', layout: 'risk_matrix', title: 'Risk Assessment Matrix', features: [{ title: 'R1', body: 'Data security breach' }, { title: 'R2', body: 'Supply chain disruption' }, { title: 'R3', body: 'Regulatory changes' }] },
  { role: 'evidence', layout: 'bcg_matrix', title: 'BCG Matrix', quadrantMatrix: { quadrants: [{ label: 'Stars', items: ['Product A'] }, { label: 'Question Marks', items: ['Product B'] }, { label: 'Cash Cows', items: ['Product C'] }, { label: 'Dogs', items: ['Product D'] }] } },
  { role: 'evidence', layout: 'ansoff_matrix', title: 'Ansoff Growth Matrix', quadrantMatrix: { quadrants: [{ label: 'Market Penetration', items: ['Increase share'] }, { label: 'Product Development', items: ['New features'] }, { label: 'Market Development', items: ['New regions'] }, { label: 'Diversification', items: ['New ventures'] }] } },
  { role: 'evidence', layout: 'priority_matrix', title: 'Priority Matrix', quadrantMatrix: { quadrants: [{ label: 'Quick Wins', items: ['Task A', 'Task B'] }, { label: 'Major Projects', items: ['Initiative X'] }, { label: 'Fill-Ins', items: ['Task C'] }, { label: 'Time Sinks', items: ['Avoid D'] }] } },
  { role: 'mechanism', layout: 'onion_diagram', title: 'Onion Diagram', targetRings: [{ label: 'Core Values', description: 'Mission & Vision' }, { label: 'Strategy', description: 'Long-term direction' }, { label: 'Capabilities', description: 'Skills & resources' }, { label: 'Processes', description: 'How we work' }] },
  { role: 'team', layout: 'hierarchy_vertical', title: 'Vertical Hierarchy', orgChart: { root: { title: 'CEO', subtitle: 'Executive' }, level1: [{ title: 'VP Sales', subtitle: 'Revenue' }, { title: 'VP Engineering', subtitle: 'Product' }, { title: 'VP Marketing', subtitle: 'Growth' }] } },
  { role: 'team', layout: 'hierarchy_horizontal', title: 'Horizontal Hierarchy', orgChart: { root: { title: 'Parent Co', subtitle: 'Holding' }, level1: [{ title: 'Division A', subtitle: 'Products' }, { title: 'Division B', subtitle: 'Services' }] } },
  { role: 'features', layout: 'screenshot_annotated', title: 'Annotated Screenshot', features: [{ title: 'Navigation', body: 'Main menu access' }, { title: 'Dashboard', body: 'Key metrics view' }, { title: 'Actions', body: 'Quick action buttons' }, { title: 'Settings', body: 'Configuration options' }] },
  { role: 'features', layout: 'mockup_device', title: 'Device Mockup', features: [{ title: 'Intuitive UI', body: 'Clean, modern design', icon: '✨' }, { title: 'Fast', body: 'Optimized performance', icon: '⚡' }, { title: 'Secure', body: 'Enterprise-grade security', icon: '🔒' }, { title: 'Cross-platform', body: 'iOS and Android', icon: '📱' }] },
];

async function generateShowcase() {
  console.log('Generating template showcase with all 65 templates...\n');

  const plan: NarrativePlan = {
    metadata: {
      title: 'InfographAI Template Showcase - All 65 Templates',
      narrative_arc: ['title', 'features', 'evidence', 'closing'],
      palette: {
        primary: '1A365D',
        secondary: '2D3748',
        accent: '3182CE',
        background: 'FFFFFF',
        cardBg: 'F7FAFC',
        text: '1A202C',
        textMuted: '718096',
        success: '38A169',
        warning: 'ECC94B',
        danger: 'E53E3E',
      },
      fonts: {
        header: 'Calibri',
        body: 'Calibri',
      },
      brand_tokens: {
        border_radius: 'soft',
        shadow_style: 'subtle',
        density: 'comfortable',
        mood: 'corporate_light',
      },
    },
    slides: templateSlides,
  };

  const outputPath = path.join(process.cwd(), 'template-showcase-all-65.pptx');

  try {
    const result = await generateFromPlan(plan, outputPath);
    console.log(`✅ Showcase generated successfully!`);
    console.log(`📁 Output: ${result.outputPath}`);
    console.log(`📊 Total slides: ${result.slideCount}`);
    console.log(`📈 Quality score: ${result.qualityScore}`);
  } catch (error) {
    console.error('Error generating showcase:', error);
    process.exit(1);
  }
}

generateShowcase();
