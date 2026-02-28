/**
 * Generate a presentation from prompt with custom styling.
 *
 * Usage: npx tsx scripts/generate-from-prompt.ts
 */

import dotenv from 'dotenv';
dotenv.config();

import { generate } from '../src/index.js';
import type { BrandCustomization } from '../src/api/types.js';

async function main() {
  // User's prompt - can be customized
  const prompt = `
    Create a 6-slide presentation about "AI-Powered Business Analytics"

    Style: Corporate professional with blue accent color.
    Use dark backgrounds for title and closing slides, white backgrounds for content slides.

    Include:
    - Title slide
    - Problem: businesses struggle with data overload (73% of data goes unanalyzed)
    - Key metrics: 45% faster insights, 3.2x ROI, 99.9% uptime
    - Features: real-time dashboards, predictive analytics, natural language queries, data integration
    - Process flow: Connect → Analyze → Visualize → Act
    - Call to action / closing with "Start Free Trial" button
  `;

  // Brand customization for professional corporate look
  const brandCustomization: BrandCustomization = {
    primaryColor: '#1A202C',      // Dark slate for title/closing backgrounds
    secondaryColor: '#4A5568',    // Medium gray
    accentColor: '#3182CE',       // Professional blue accent
    backgroundColor: '#FFFFFF',   // White background for content slides
    headingFont: 'Calibri',
    bodyFont: 'Calibri',
  };

  console.log('Generating presentation from prompt...');
  console.log('Style: Dark bookend slides, white content slides, professional corporate');
  console.log('');

  try {
    const result = await generate(prompt, {
      outputPath: 'corporate-final.pptx',
      brandCustomization,
    });

    console.log('✓ Generated successfully!');
    console.log(`  Output: ${result.outputPath}`);
    console.log(`  Slides: ${result.slideCount}`);
    console.log(`  Quality: ${result.qualityScore.toFixed(1)}%`);
    console.log(`  Fix iterations: ${result.fixIterations}`);

    if (result.unfixedDefects.length > 0) {
      console.log(`  Warnings: ${result.unfixedDefects.length} minor issues`);
    }
  } catch (error) {
    console.error('Generation failed:', error);
    process.exit(1);
  }
}

main();
