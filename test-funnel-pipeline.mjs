/**
 * Test all 5 funnel styles through the full InfographAI pipeline
 * Uses generateFromPlan to test composer → beautifier → scorer → renderer
 */

import { generateFromPlan } from './dist/index.js';

// Create a narrative plan with 5 funnel slides
// Each title triggers the semantic selection for that specific style
const plan = {
  metadata: {
    title: 'Funnel Styles Pipeline Test',
    theme: 'corporate',
    palette: {
      primary: '#1E3A8A',
      accent: '#3B82F6',
      text: '#1F2937',
      textMuted: '#6B7280',
      background: '#FFFFFF',
    },
    fonts: {
      header: 'Arial',
      body: 'Arial',
    },
    brand_tokens: {
      mood: 'professional',
      density: 'comfortable',
    },
  },
  slides: [
    // Slide 1: HORIZONTAL style (keywords: sales, pipeline, revenue, leads)
    {
      id: 'slide_001',
      role: 'content',
      layout: 'funnel',
      title: 'Sales Pipeline Revenue Breakdown',
      subtitle: 'Leads to Deals Conversion',
      stages: [
        { label: 'Leads', value: '10,000' },
        { label: 'Prospects', value: '5,200' },
        { label: 'Opportunities', value: '2,800' },
        { label: 'Negotiations', value: '1,400' },
        { label: 'Closed Deals', value: '680' },
      ],
    },
    // Slide 2: TRAPEZOID style (keywords: conversion, journey, drop-off, customer)
    {
      id: 'slide_002',
      role: 'content',
      layout: 'funnel',
      title: 'Customer Conversion Journey',
      subtitle: 'User Drop-off Analysis',
      stages: [
        { label: 'Visitors', value: '100,000' },
        { label: 'Engaged Users', value: '45,000' },
        { label: 'Sign-ups', value: '12,000' },
        { label: 'Active Users', value: '6,500' },
        { label: 'Paying Customers', value: '2,100' },
      ],
    },
    // Slide 3: NUMBERED style (keywords: step, process, stage, workflow)
    {
      id: 'slide_003',
      role: 'content',
      layout: 'funnel',
      title: 'Workflow Process Steps',
      subtitle: 'Sequential Stage Analysis',
      stages: [
        { label: 'Initial Review', value: '95%' },
        { label: 'Documentation', value: '78%' },
        { label: 'Approval Phase', value: '62%' },
        { label: 'Final Processing', value: '45%' },
      ],
    },
    // Slide 4: PAIRED style (keywords: comparison, rate, percentage, metric, kpi)
    {
      id: 'slide_004',
      role: 'content',
      layout: 'funnel',
      title: 'Performance Rate Comparison',
      subtitle: 'KPI Benchmark Metrics',
      stages: [
        { label: 'Awareness', value: '85%' },
        { label: 'Consideration', value: '62%' },
        { label: 'Preference', value: '41%' },
        { label: 'Purchase', value: '24%' },
      ],
    },
    // Slide 5: SPLIT style (keywords: total, count, volume, growth, amount)
    {
      id: 'slide_005',
      role: 'content',
      layout: 'funnel',
      title: 'Total Volume Growth Metrics',
      subtitle: 'Quantity by Stage',
      stages: [
        { label: 'Raw Leads', value: '50,000' },
        { label: 'Qualified', value: '28,500' },
        { label: 'Proposals', value: '12,400' },
        { label: 'Closed Won', value: '4,200' },
      ],
    },
  ],
};

async function main() {
  console.log('Testing 5 funnel styles through the InfographAI pipeline...\n');

  console.log('Slides:');
  const styles = ['HORIZONTAL', 'TRAPEZOID', 'NUMBERED', 'PAIRED', 'SPLIT'];
  plan.slides.forEach((slide, i) => {
    console.log(`  ${i + 1}. ${styles[i]} - "${slide.title}"`);
  });
  console.log('');

  console.log('Running pipeline: composer → beautifier → scorer → renderer...\n');

  try {
    const result = await generateFromPlan(plan, 'funnel-pipeline-test.pptx');

    console.log('Pipeline completed successfully!\n');
    console.log('Results:');
    console.log(`  Output: ${result.outputPath}`);
    console.log(`  Slides: ${result.slideCount}`);
    console.log(`  Quality Score: ${result.qualityScore}/100`);
    console.log(`  Quality Pass: ${result.qualityPass}`);
    console.log(`  Fix Iterations: ${result.fixIterations}`);

    if (result.unfixedDefects.length > 0) {
      console.log(`  Unfixed Defects: ${result.unfixedDefects.length}`);
      result.unfixedDefects.forEach(d => {
        console.log(`    - ${d.code}: ${d.message}`);
      });
    }

    console.log('\nOpen funnel-pipeline-test.pptx to visually inspect all 5 funnel styles.');
  } catch (error) {
    console.error('Pipeline failed:', error);
    process.exit(1);
  }
}

main();
