/**
 * Layout Selector Training Data Generator
 *
 * Generates labeled training data for the ML-based layout selector.
 * Creates (feature_vector, layout_label) pairs for XGBoost training.
 *
 * Usage:
 *   npx tsx scripts/generate-layout-training-data.ts --mode synthetic --count 1000
 *   npx tsx scripts/generate-layout-training-data.ts --mode api --count 100
 */

import * as fs from 'fs';
import * as path from 'path';
import Anthropic from '@anthropic-ai/sdk';
import type { NarrativeRole, LayoutArchetype, SlideNarrative } from '../src/types/index.js';

// ============================================
// Feature Vector Definition
// ============================================

/**
 * 16-feature vector for layout classification.
 */
export interface LayoutFeatureVector {
  // Categorical (will be one-hot encoded)
  narrative_role: NarrativeRole;
  emotional_tone: 'negative' | 'neutral' | 'positive' | 'urgent' | 'celebratory';

  // Numeric
  element_count: number;
  has_statistics: boolean;
  stat_count: number;
  has_process_steps: boolean;
  step_count: number;
  has_comparison: boolean;
  has_quote: boolean;
  has_graph: boolean;
  graph_node_count: number;
  text_length: number;
  is_title_slide: boolean;
  is_closing_slide: boolean;
  slide_position: number;  // 0-1 normalized
  has_cards: boolean;
  card_count: number;
  has_features: boolean;
  feature_count: number;
}

/**
 * Training sample with features and label.
 */
export interface TrainingSample {
  features: LayoutFeatureVector;
  label: LayoutArchetype;
}

// ============================================
// Domain Templates
// ============================================

const DOMAINS = [
  'cybersecurity',
  'finance',
  'marketing',
  'engineering',
  'hr',
  'legal',
  'education',
  'healthcare',
  'sales',
  'product',
];

const PROMPT_TEMPLATES: Record<string, string[]> = {
  cybersecurity: [
    'Create a presentation about {company} cybersecurity best practices with threat statistics',
    'Present our zero-trust security architecture with implementation steps',
    'Security awareness training deck covering phishing, passwords, and social engineering',
    'Incident response plan overview with team roles and procedures',
    'Cloud security compliance presentation for {framework} certification',
  ],
  finance: [
    'Q{quarter} financial results presentation for {company} stakeholders',
    'Investment portfolio analysis with performance metrics and recommendations',
    'Budget planning presentation for fiscal year {year}',
    'Cost reduction initiative proposal with ROI projections',
    'Financial risk assessment for {project} expansion',
  ],
  marketing: [
    'Product launch campaign presentation for {product}',
    'Brand awareness strategy with target demographics and channels',
    'Social media marketing results and engagement metrics',
    'Content marketing roadmap for {quarter}',
    'Customer journey mapping and touchpoint optimization',
  ],
  engineering: [
    'System architecture overview for {system} platform',
    'Technical debt assessment and remediation plan',
    'API design principles and best practices guide',
    'DevOps pipeline implementation with CI/CD workflow',
    'Performance optimization results for {application}',
  ],
  hr: [
    'Employee engagement survey results and action plan',
    'Talent acquisition strategy for {year}',
    'Diversity and inclusion initiative progress report',
    'Benefits package comparison and recommendations',
    'Onboarding process improvement proposal',
  ],
  legal: [
    'Contract management process overview',
    'Compliance training requirements for {regulation}',
    'Intellectual property protection guidelines',
    'Data privacy policy update presentation',
    'Legal risk assessment for {initiative}',
  ],
  education: [
    'Curriculum development plan for {subject}',
    'Student performance analytics dashboard overview',
    'Online learning platform implementation',
    'Teacher professional development program',
    'Education technology integration roadmap',
  ],
  healthcare: [
    'Patient care quality improvement initiative',
    'Electronic health records implementation plan',
    'Healthcare compliance training for {regulation}',
    'Telemedicine service expansion proposal',
    'Clinical workflow optimization results',
  ],
  sales: [
    'Sales pipeline review for {quarter}',
    'Product demo presentation for {product}',
    'Competitive analysis and positioning',
    'Sales enablement training materials',
    'Territory planning and quota allocation',
  ],
  product: [
    'Product roadmap presentation for {year}',
    'Feature prioritization framework overview',
    'User research findings and insights',
    'Product-market fit analysis',
    'Sprint retrospective and velocity metrics',
  ],
};

// ============================================
// Layout Rules (Ground Truth)
// ============================================

/**
 * Determine the correct layout based on slide content.
 * This implements the rule-based logic that will be learned by ML.
 */
function determineLayout(slide: Partial<SlideNarrative>): LayoutArchetype {
  // 1. Title/closing slides
  if (slide.role === 'title') return 'title_slide';
  if (slide.role === 'closing' || slide.role === 'cta') return 'closing_slide';

  // 2. Graph content
  if (slide.graph && slide.graph.nodes && slide.graph.nodes.length > 0) {
    return slide.body ? 'diagram_with_context' : 'diagram_full';
  }

  // 3. Quote
  if (slide.quote) return 'quote_slide';

  // 4. Comparison
  if (slide.comparison) return 'comparison_split';

  // 5. Process steps
  if (slide.steps && slide.steps.length > 0) {
    return slide.steps.length <= 5 ? 'process_flow_horizontal' : 'process_flow_vertical';
  }

  // 6. Stats
  if (slide.stats && slide.stats.length > 0) {
    if (slide.stats.length === 1) return 'stat_callout_single';
    if (slide.stats.length === 3) return 'stat_callout_triple';
    if (slide.stats.length >= 4) return 'stat_callout_quad';
    return 'two_column';
  }

  // 7. Features/icons
  if (slide.features && slide.features.length > 0) {
    if (slide.features.length <= 4) return 'icon_grid_2x2';
    if (slide.features.length <= 6) return 'icon_grid_2x3';
    return 'card_row';
  }

  // 8. Cards
  if (slide.cards && slide.cards.length > 0) {
    return slide.cards.length <= 3 ? 'card_stack' : 'card_row';
  }

  // 9. Timeline
  if (slide.role === 'timeline' || slide.role === 'roadmap') return 'timeline';

  // 10. Default
  return 'two_column';
}

/**
 * Extract feature vector from slide narrative.
 */
function extractFeatures(
  slide: Partial<SlideNarrative>,
  slideIndex: number,
  totalSlides: number
): LayoutFeatureVector {
  const textLength =
    (slide.title?.length || 0) +
    (slide.subtitle?.length || 0) +
    (slide.body?.length || 0);

  return {
    narrative_role: slide.role || 'solution',
    emotional_tone: 'neutral',
    element_count: countElements(slide),
    has_statistics: !!(slide.stats && slide.stats.length > 0),
    stat_count: slide.stats?.length || 0,
    has_process_steps: !!(slide.steps && slide.steps.length > 0),
    step_count: slide.steps?.length || 0,
    has_comparison: !!slide.comparison,
    has_quote: !!slide.quote,
    has_graph: !!(slide.graph && slide.graph.nodes && slide.graph.nodes.length > 0),
    graph_node_count: slide.graph?.nodes?.length || 0,
    text_length: textLength,
    is_title_slide: slide.role === 'title',
    is_closing_slide: slide.role === 'closing' || slide.role === 'cta',
    slide_position: totalSlides > 1 ? slideIndex / (totalSlides - 1) : 0,
    has_cards: !!(slide.cards && slide.cards.length > 0),
    card_count: slide.cards?.length || 0,
    has_features: !!(slide.features && slide.features.length > 0),
    feature_count: slide.features?.length || 0,
  };
}

function countElements(slide: Partial<SlideNarrative>): number {
  let count = 0;
  if (slide.title) count++;
  if (slide.subtitle) count++;
  if (slide.body) count++;
  count += slide.stats?.length || 0;
  count += slide.steps?.length || 0;
  count += slide.features?.length || 0;
  count += slide.cards?.length || 0;
  if (slide.quote) count++;
  if (slide.comparison) count += 2;
  count += slide.graph?.nodes?.length || 0;
  return count;
}

// ============================================
// Synthetic Data Generation
// ============================================

const NARRATIVE_ROLES: NarrativeRole[] = [
  'title', 'problem_statement', 'solution', 'evidence',
  'mechanism', 'comparison', 'timeline', 'architecture',
  'cta', 'closing', 'features', 'team', 'pricing', 'roadmap',
];

const EMOTIONAL_TONES = ['negative', 'neutral', 'positive', 'urgent', 'celebratory'] as const;

/**
 * Generate a random slide with synthetic content.
 */
function generateSyntheticSlide(
  slideIndex: number,
  totalSlides: number
): { slide: Partial<SlideNarrative>; label: LayoutArchetype } {
  const role = NARRATIVE_ROLES[Math.floor(Math.random() * NARRATIVE_ROLES.length)];

  const slide: Partial<SlideNarrative> = {
    role,
    title: `Sample Title ${Math.floor(Math.random() * 1000)}`,
  };

  // Add content based on random selection
  const contentType = Math.random();

  if (role === 'title') {
    slide.subtitle = 'Subtitle for the presentation';
  } else if (role === 'closing' || role === 'cta') {
    slide.body = 'Call to action text';
  } else if (contentType < 0.15) {
    // Stats
    const statCount = Math.floor(Math.random() * 4) + 1;
    slide.stats = Array.from({ length: statCount }, (_, i) => ({
      value: `${Math.floor(Math.random() * 100)}%`,
      label: `Metric ${i + 1}`,
    }));
  } else if (contentType < 0.30) {
    // Process steps
    const stepCount = Math.floor(Math.random() * 8) + 2;
    slide.steps = Array.from({ length: stepCount }, (_, i) => ({
      label: `Step ${i + 1}`,
      description: `Description for step ${i + 1}`,
    }));
  } else if (contentType < 0.45) {
    // Features
    const featureCount = Math.floor(Math.random() * 6) + 2;
    slide.features = Array.from({ length: featureCount }, (_, i) => ({
      title: `Feature ${i + 1}`,
      body: `Description of feature ${i + 1}`,
      icon: 'FaStar',
    }));
  } else if (contentType < 0.55) {
    // Cards
    const cardCount = Math.floor(Math.random() * 4) + 2;
    slide.cards = Array.from({ length: cardCount }, (_, i) => ({
      title: `Card ${i + 1}`,
      body: `Card content ${i + 1}`,
    }));
  } else if (contentType < 0.65) {
    // Quote
    slide.quote = {
      text: 'This is an inspiring quote about the topic.',
      attribution: 'Famous Person',
    };
  } else if (contentType < 0.75) {
    // Comparison
    slide.comparison = {
      left: { title: 'Before', items: ['Item 1', 'Item 2'] },
      right: { title: 'After', items: ['Item 1', 'Item 2'] },
    };
  } else if (contentType < 0.85) {
    // Graph
    const nodeCount = Math.floor(Math.random() * 6) + 3;
    slide.graph = {
      direction: 'top_to_bottom',
      nodes: Array.from({ length: nodeCount }, (_, i) => ({
        id: `node_${i}`,
        label: `Node ${i}`,
        type: 'process',
      })),
      edges: Array.from({ length: nodeCount - 1 }, (_, i) => ({
        from: `node_${i}`,
        to: `node_${i + 1}`,
      })),
    };
    // 50% chance to add body text for diagram_with_context
    if (Math.random() > 0.5) {
      slide.body = 'Explanatory text for the diagram.';
    }
  } else {
    // Two column (default)
    slide.body = 'Body text content for this slide.';
    slide.subtitle = 'Additional context';
  }

  const label = determineLayout(slide);
  return { slide, label };
}

/**
 * Generate synthetic training data without API calls.
 */
function generateSyntheticData(count: number): TrainingSample[] {
  const samples: TrainingSample[] = [];
  const slidesPerDeck = 8;

  for (let i = 0; i < count; i++) {
    const slideIndex = i % slidesPerDeck;
    const totalSlides = slidesPerDeck;

    const { slide, label } = generateSyntheticSlide(slideIndex, totalSlides);
    const features = extractFeatures(slide, slideIndex, totalSlides);

    samples.push({ features, label });
  }

  return samples;
}

// ============================================
// API-Based Data Generation
// ============================================

/**
 * Generate training data using Claude API.
 * This creates more realistic and diverse samples.
 */
async function generateApiData(
  count: number,
  apiKey: string
): Promise<TrainingSample[]> {
  const client = new Anthropic({ apiKey });
  const samples: TrainingSample[] = [];

  const promptsPerDomain = Math.ceil(count / DOMAINS.length / 5);

  for (const domain of DOMAINS) {
    const templates = PROMPT_TEMPLATES[domain];

    for (const template of templates) {
      if (samples.length >= count) break;

      // Generate variants
      for (let v = 0; v < promptsPerDomain && samples.length < count; v++) {
        const prompt = template
          .replace('{company}', `Company${v}`)
          .replace('{product}', `Product${v}`)
          .replace('{quarter}', `Q${(v % 4) + 1}`)
          .replace('{year}', `${2024 + (v % 3)}`)
          .replace('{framework}', ['SOC2', 'ISO27001', 'HIPAA'][v % 3])
          .replace('{system}', `System${v}`)
          .replace('{application}', `App${v}`)
          .replace('{project}', `Project${v}`)
          .replace('{initiative}', `Initiative${v}`)
          .replace('{regulation}', ['GDPR', 'CCPA', 'HIPAA'][v % 3])
          .replace('{subject}', ['Math', 'Science', 'History'][v % 3]);

        try {
          console.log(`Generating: ${domain} - variant ${v + 1}...`);

          const response = await client.messages.create({
            model: 'claude-3-haiku-20240307',
            max_tokens: 2000,
            system: `You are a presentation content planner. Given a topic, generate a JSON array of 6-10 slide definitions. Each slide should have:
- role: one of (title, problem_statement, solution, evidence, mechanism, comparison, timeline, architecture, cta, closing, features)
- title: slide title
- Optional: subtitle, body, stats (array of {value, label}), features (array of {title, body}), steps (array of {label, description}), cards, quote, comparison, graph

Output ONLY valid JSON array, no markdown or explanation.`,
            messages: [
              {
                role: 'user',
                content: `Create a presentation about: ${prompt}`,
              },
            ],
          });

          const content = response.content[0];
          if (content.type === 'text') {
            try {
              const slides = JSON.parse(content.text) as Partial<SlideNarrative>[];

              for (let i = 0; i < slides.length; i++) {
                const slide = slides[i];
                const label = determineLayout(slide);
                const features = extractFeatures(slide, i, slides.length);
                samples.push({ features, label });
              }
            } catch (parseError) {
              console.warn('Failed to parse response, skipping...');
            }
          }

          // Rate limiting
          await new Promise(resolve => setTimeout(resolve, 500));
        } catch (error) {
          console.warn(`API error for ${domain}: ${error}`);
        }
      }
    }
  }

  return samples;
}

// ============================================
// Data Augmentation
// ============================================

/**
 * Augment training data by varying numeric features.
 */
function augmentData(samples: TrainingSample[], targetCount: number): TrainingSample[] {
  const augmented = [...samples];

  while (augmented.length < targetCount) {
    const base = samples[Math.floor(Math.random() * samples.length)];

    // Create variation
    const varied: TrainingSample = {
      features: {
        ...base.features,
        text_length: base.features.text_length + Math.floor(Math.random() * 200) - 100,
        element_count: Math.max(1, base.features.element_count + Math.floor(Math.random() * 3) - 1),
        slide_position: Math.random(),
      },
      label: base.label,
    };

    // Adjust counts slightly
    if (varied.features.has_statistics) {
      varied.features.stat_count = Math.max(1, varied.features.stat_count + Math.floor(Math.random() * 2) - 1);
    }
    if (varied.features.has_process_steps) {
      varied.features.step_count = Math.max(2, varied.features.step_count + Math.floor(Math.random() * 2) - 1);
    }
    if (varied.features.has_features) {
      varied.features.feature_count = Math.max(2, varied.features.feature_count + Math.floor(Math.random() * 2) - 1);
    }

    augmented.push(varied);
  }

  return augmented;
}

// ============================================
// Main Script
// ============================================

async function main() {
  const args = process.argv.slice(2);
  const modeIndex = args.indexOf('--mode');
  const countIndex = args.indexOf('--count');
  const outputIndex = args.indexOf('--output');

  const mode = modeIndex >= 0 ? args[modeIndex + 1] : 'synthetic';
  const count = countIndex >= 0 ? parseInt(args[countIndex + 1], 10) : 1000;
  const outputFile = outputIndex >= 0 ? args[outputIndex + 1] : 'models/layout-selector/training-data.jsonl';

  console.log(`\n=== Layout Selector Training Data Generator ===`);
  console.log(`Mode: ${mode}`);
  console.log(`Target count: ${count}`);
  console.log(`Output file: ${outputFile}\n`);

  let samples: TrainingSample[] = [];

  if (mode === 'api') {
    // Load API key from .env
    const envPath = path.join(process.cwd(), '..', '.env');
    let apiKey = process.env.ANTHROPIC_API_KEY;

    if (!apiKey && fs.existsSync(envPath)) {
      const envContent = fs.readFileSync(envPath, 'utf-8');
      const match = envContent.match(/ANTHROPIC_API_KEY=(.+)/);
      if (match) apiKey = match[1].trim();
    }

    if (!apiKey) {
      console.error('Error: ANTHROPIC_API_KEY not found in environment or .env file');
      process.exit(1);
    }

    // Generate base samples from API
    const apiSamples = Math.min(count, 500); // Limit API calls
    samples = await generateApiData(apiSamples, apiKey);
    console.log(`Generated ${samples.length} samples from API`);

    // Augment to target count
    if (samples.length < count) {
      samples = augmentData(samples, count);
      console.log(`Augmented to ${samples.length} samples`);
    }
  } else {
    // Generate synthetic data
    samples = generateSyntheticData(count);
    console.log(`Generated ${samples.length} synthetic samples`);
  }

  // Ensure output directory exists
  const outputDir = path.dirname(outputFile);
  fs.mkdirSync(outputDir, { recursive: true });

  // Write JSONL
  const jsonlContent = samples.map(s => JSON.stringify(s)).join('\n');
  fs.writeFileSync(outputFile, jsonlContent);

  console.log(`\nSaved ${samples.length} samples to ${outputFile}`);

  // Print label distribution
  const distribution: Record<string, number> = {};
  for (const sample of samples) {
    distribution[sample.label] = (distribution[sample.label] || 0) + 1;
  }

  console.log('\nLabel distribution:');
  for (const [label, count] of Object.entries(distribution).sort((a, b) => b[1] - a[1])) {
    const pct = ((count / samples.length) * 100).toFixed(1);
    console.log(`  ${label}: ${count} (${pct}%)`);
  }
}

main().catch(console.error);
