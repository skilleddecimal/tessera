/**
 * Generate a modern white-background presentation with proper contrast.
 * Full control over all colors to ensure visibility.
 */

import dotenv from 'dotenv';
dotenv.config();

import { generateFromPlan } from '../src/index.js';
import type { NarrativePlan } from '../src/types/index.js';

const plan: NarrativePlan = {
  metadata: {
    title: 'AI-Powered Business Analytics',
    narrative_arc: ['title', 'problem_statement', 'solution', 'evidence', 'features', 'cta'],
    palette: {
      // All colors optimized for WHITE backgrounds
      primary: '#1A202C',      // Dark slate - used for headings
      secondary: '#2D3748',    // Dark gray - used for body text
      accent: '#3182CE',       // Blue - used for highlights, buttons
      background: '#FFFFFF',   // White background
      cardBg: '#F7FAFC',       // Very light gray for cards
      text: '#1A202C',         // Dark text (primary)
      textMuted: '#4A5568',    // Medium gray for secondary text
      success: '#38A169',      // Green
      warning: '#DD6B20',      // Orange
      danger: '#E53E3E',       // Red
    },
    fonts: {
      header: 'Calibri',
      body: 'Calibri',
    },
    brand_tokens: {
      border_radius: 'soft',
      shadow_style: 'medium',
      density: 'comfortable',
      mood: 'corporate_light',
    },
  },
  slides: [
    // Slide 1: Title - white background with dark text
    {
      role: 'title',
      layout: 'title_slide',
      title: 'AI-Powered Business Analytics',
      subtitle: 'Transform Data into Actionable Insights',
    },

    // Slide 2: Problem Statement
    {
      role: 'problem_statement',
      layout: 'two_column',
      title: 'The Data Challenge',
      left: {
        bullets: [
          'Data volumes growing 40% annually',
          'Manual analysis takes weeks',
          'Insights arrive too late for action',
        ],
      },
      right: {
        bullets: [
          '73% of data goes unanalyzed',
          'Decision-makers lack real-time visibility',
          'Competitive disadvantage compounds',
        ],
      },
    },

    // Slide 3: Key Metrics
    {
      role: 'evidence',
      layout: 'stat_callout_triple',
      title: 'Proven Results',
      stats: [
        { value: '45%', label: 'Faster Insights' },
        { value: '3.2x', label: 'ROI Improvement' },
        { value: '99.9%', label: 'Platform Uptime' },
      ],
    },

    // Slide 4: Features
    {
      role: 'features',
      layout: 'icon_grid_2x3',
      title: 'Platform Capabilities',
      features: [
        { title: 'Real-Time Dashboards', body: 'Live data visualization', icon: 'chart-bar' },
        { title: 'Predictive Analytics', body: 'ML-powered forecasting', icon: 'trending-up' },
        { title: 'Natural Language', body: 'Ask questions in plain English', icon: 'message-circle' },
        { title: 'Custom Reports', body: 'Drag-and-drop builder', icon: 'file-text' },
        { title: 'Data Integration', body: 'Connect 200+ sources', icon: 'database' },
        { title: 'Collaboration', body: 'Share across teams', icon: 'users' },
      ],
    },

    // Slide 5: Process
    {
      role: 'mechanism',
      layout: 'process_flow_horizontal',
      title: 'How It Works',
      steps: [
        { title: 'Connect', body: 'Link your data sources' },
        { title: 'Analyze', body: 'AI processes your data' },
        { title: 'Visualize', body: 'Auto-generated dashboards' },
        { title: 'Act', body: 'Real-time alerts' },
      ],
    },

    // Slide 6: Closing - white background
    {
      role: 'cta',
      layout: 'closing_slide',
      title: 'Start Your Free Trial',
      subtitle: 'No credit card required',
      cta: 'Get Started Today',
      contact: 'demo@analyticsai.com',
    },
  ],
};

async function main() {
  console.log('Generating modern white presentation with proper contrast...');

  try {
    const result = await generateFromPlan(plan, 'modern-white-presentation.pptx');

    console.log('✓ Generated successfully!');
    console.log(`  Output: ${result.outputPath}`);
    console.log(`  Slides: ${result.slideCount}`);
    console.log(`  Quality: ${result.qualityScore.toFixed(1)}%`);
  } catch (error) {
    console.error('Generation failed:', error);
    process.exit(1);
  }
}

main();
