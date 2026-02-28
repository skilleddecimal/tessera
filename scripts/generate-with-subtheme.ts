/**
 * Generate a presentation using the new subtheme system.
 */

import dotenv from 'dotenv';
dotenv.config();

import { generateFromPlan } from '../src/index.js';
import { getSubtheme, subthemeToPalette, subthemeToFonts, subthemeToBrandTokens } from '../src/design-system/subthemes/index.js';
import type { NarrativePlan } from '../src/types/index.js';

// Get the subtheme - using midnight_command_a (Decision Makers)
const subthemeId = process.argv[2] || 'midnight_command_a';
const subtheme = getSubtheme(subthemeId);

if (!subtheme) {
  console.error(`Subtheme not found: ${subthemeId}`);
  process.exit(1);
}

console.log(`Using subtheme: ${subtheme.name}`);
console.log(`  Mood: ${subtheme.mood}`);
console.log(`  Persona: ${subtheme.persona}`);
console.log(`  ${subtheme.description}`);
console.log('');

// Convert subtheme to legacy format for now
const palette = subthemeToPalette(subtheme);
const fonts = subthemeToFonts(subtheme);
const brandTokens = subthemeToBrandTokens(subtheme);

// Extract hero gradient if available
const heroGradient = subtheme.gradients?.hero ? {
  type: subtheme.gradients.hero.type,
  from: subtheme.gradients.hero.from,
  to: subtheme.gradients.hero.to,
} : undefined;

if (heroGradient) {
  console.log(`  Gradient: ${heroGradient.type} ${heroGradient.from} → ${heroGradient.to}`);
}

const plan: NarrativePlan = {
  metadata: {
    title: 'Q4 Business Analytics Review',
    narrative_arc: ['title', 'problem_statement', 'evidence', 'features', 'mechanism', 'cta'],
    palette: {
      primary: palette.primary,
      secondary: palette.secondary,
      accent: palette.accent,
      background: palette.background,
      cardBg: palette.cardBg,
      text: palette.text,
      textMuted: palette.textMuted,
      success: palette.success,
      warning: palette.warning,
      danger: palette.danger,
    },
    fonts: {
      header: fonts.header,
      body: fonts.body,
    },
    brand_tokens: {
      border_radius: brandTokens.border_radius as 'sharp' | 'soft' | 'rounded',
      shadow_style: brandTokens.shadow_style as 'none' | 'subtle' | 'medium' | 'heavy',
      density: brandTokens.density,
      mood: brandTokens.mood as 'professional_dark' | 'corporate_light' | 'vibrant' | 'minimal',
      subtheme: subthemeId, // Pass subtheme ID for visual polish
    },
    // Add hero gradient for title/closing slides
    ...(heroGradient && { hero_gradient: heroGradient as { type: 'vertical' | 'horizontal' | 'diagonal'; from: string; to: string } }),
  },
  slides: [
    {
      role: 'title',
      layout: 'title_slide',
      title: 'Q4 Business Analytics',
      subtitle: 'Board Strategy Review — December 2026',
    },
    {
      role: 'problem_statement',
      layout: 'stat_callout_single',
      title: 'The Data Challenge',
      stats: [
        { value: '73%', label: 'of enterprise data goes unanalyzed' },
      ],
      body: 'Organizations are drowning in data but starving for insights.',
    },
    {
      role: 'evidence',
      layout: 'stat_callout_triple',
      title: 'Platform Impact',
      stats: [
        { value: '45%', label: 'Faster Insights' },
        { value: '3.2x', label: 'ROI Improvement' },
        { value: '99.9%', label: 'Platform Uptime' },
      ],
    },
    {
      role: 'features',
      layout: 'icon_grid_2x3',
      title: 'Platform Capabilities',
      features: [
        { title: 'Real-Time Analytics', body: 'Live dashboards with auto-refresh', icon: 'chart-line' },
        { title: 'Predictive Models', body: 'ML-powered forecasting', icon: 'brain' },
        { title: 'Natural Language', body: 'Query data in plain English', icon: 'message' },
        { title: 'Data Integration', body: 'Connect 200+ sources', icon: 'plug' },
        { title: 'Custom Reports', body: 'Drag-and-drop builder', icon: 'file-text' },
        { title: 'Team Collaboration', body: 'Share insights across org', icon: 'users' },
      ],
    },
    {
      role: 'mechanism',
      layout: 'process_flow_horizontal',
      title: 'Implementation Roadmap',
      steps: [
        { title: 'Discovery', body: 'Assess data landscape' },
        { title: 'Integration', body: 'Connect data sources' },
        { title: 'Training', body: 'Team enablement' },
        { title: 'Optimization', body: 'Continuous improvement' },
      ],
    },
    {
      role: 'cta',
      layout: 'closing_slide',
      title: 'Next Steps',
      subtitle: 'Ready to transform your data strategy?',
      cta: 'Schedule Review',
      contact: 'analytics@company.com',
    },
  ],
};

async function main() {
  const timestamp = Date.now();
  const outputPath = `${subthemeId}-${timestamp}.pptx`;

  try {
    const result = await generateFromPlan(plan, outputPath);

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
