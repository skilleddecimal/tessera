/**
 * Integration test for Phase 1 pipeline
 * Tests the rendering pipeline with a mock narrative plan
 */

import { describe, it, expect } from 'vitest';
import { generateFromPlan } from '../src/index.js';
import type { NarrativePlan } from '../src/types/index.js';
import * as fs from 'fs';

// Mock narrative plan for testing
const mockPlan: NarrativePlan = {
  metadata: {
    title: 'Cloud Computing Benefits',
    palette: {
      primary: '1a365d',
      secondary: '2c5282',
      accent: '3182ce',
      background: 'f7fafc',
      text: '1a202c',
      textMuted: '718096',
      success: '38a169',
      warning: 'dd6b20',
      danger: 'e53e3e',
      cardBg: 'ffffff',
    },
    fonts: {
      header: 'Calibri',
      body: 'Calibri',
    },
    brand_tokens: {
      border_radius: 'md',
      shadow_style: 'subtle',
    },
    density: 'comfortable',
    tone: 'professional',
  },
  slides: [
    {
      role: 'title',
      layout: 'title_slide',
      title: 'Cloud Computing Benefits',
      subtitle: 'Transform Your Business with the Cloud',
      tags: ['#cloud', '#innovation'],
    },
    {
      role: 'evidence',
      layout: 'stat_callout_triple',
      title: 'The Numbers Speak',
      metrics: [
        { value: '40%', label: 'Cost Reduction' },
        { value: '99.9%', label: 'Uptime SLA' },
        { value: '3x', label: 'Faster Deployment' },
      ],
    },
    {
      role: 'cta',
      layout: 'closing_slide',
      title: 'Ready to Transform?',
      cta: {
        label: 'Get Started Today',
        url: 'https://example.com',
      },
      contact: {
        name: 'Cloud Team',
        email: 'cloud@example.com',
      },
    },
  ],
};

describe('Phase 1 Pipeline Integration', () => {
  it('should generate PPTX from plan', async () => {
    const outputPath = 'test-output.pptx';

    // Clean up any existing test output
    if (fs.existsSync(outputPath)) {
      fs.unlinkSync(outputPath);
    }

    // Generate presentation
    const result = await generateFromPlan(mockPlan, outputPath);

    // Verify result
    expect(result.slideCount).toBe(3);
    expect(result.outputPath).toBe(outputPath);
    expect(result.plan).toEqual(mockPlan);

    // Verify file was created
    expect(fs.existsSync(outputPath)).toBe(true);

    // Check file size (should be a valid PPTX)
    const stats = fs.statSync(outputPath);
    expect(stats.size).toBeGreaterThan(10000); // PPTX files are typically > 10KB

    // Clean up
    fs.unlinkSync(outputPath);
  });

  it('should handle all layout types', async () => {
    const planWithAllLayouts: NarrativePlan = {
      ...mockPlan,
      slides: [
        {
          role: 'title',
          layout: 'title_slide',
          title: 'Title Slide',
          subtitle: 'Subtitle',
        },
        {
          role: 'content',
          layout: 'two_column',
          title: 'Two Column',
          leftContent: {
            heading: 'Left Side',
            bullets: ['Point 1', 'Point 2'],
          },
          rightContent: {
            type: 'icon',
            iconName: 'chart',
          },
        },
        {
          role: 'evidence',
          layout: 'stat_callout_triple',
          title: 'Statistics',
          metrics: [
            { value: '100%', label: 'First' },
            { value: '50%', label: 'Second' },
            { value: '25%', label: 'Third' },
          ],
        },
        {
          role: 'content',
          layout: 'icon_grid_2x3',
          title: 'Features',
          features: [
            { icon: 'cloud', label: 'Cloud' },
            { icon: 'shield', label: 'Security' },
            { icon: 'speed', label: 'Performance' },
            { icon: 'save', label: 'Storage' },
            { icon: 'sync', label: 'Sync' },
            { icon: 'analytics', label: 'Analytics' },
          ],
        },
        {
          role: 'content',
          layout: 'process_flow_horizontal',
          title: 'Process',
          steps: [
            { number: 1, label: 'Plan' },
            { number: 2, label: 'Build' },
            { number: 3, label: 'Deploy' },
          ],
        },
        {
          role: 'cta',
          layout: 'closing_slide',
          title: 'The End',
          cta: { label: 'Contact Us' },
        },
      ],
    };

    const outputPath = 'test-all-layouts.pptx';

    if (fs.existsSync(outputPath)) {
      fs.unlinkSync(outputPath);
    }

    const result = await generateFromPlan(planWithAllLayouts, outputPath);

    expect(result.slideCount).toBe(6);
    expect(fs.existsSync(outputPath)).toBe(true);

    fs.unlinkSync(outputPath);
  });
});
