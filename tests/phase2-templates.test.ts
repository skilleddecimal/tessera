/**
 * Phase 2 Template Integration Tests
 * Tests all 13 new templates added in Phase 2
 */

import { describe, it, expect } from 'vitest';
import { generateFromPlan } from '../src/index.js';
import type { NarrativePlan } from '../src/types/index.js';
import * as fs from 'fs';

// Base metadata for all tests
const baseMetadata = {
  title: 'Phase 2 Template Test',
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
    border_radius: 'md' as const,
    shadow_style: 'subtle' as const,
  },
};

describe('Phase 2 Templates', () => {
  it('should render stat_callout_single', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'evidence',
        layout: 'stat_callout_single',
        title: 'Key Metric',
        stats: [{ value: '99.9%', label: 'Uptime Guarantee' }],
      }],
    };

    const result = await generateFromPlan(plan, 'test-stat-single.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-stat-single.pptx')).toBe(true);
    fs.unlinkSync('test-stat-single.pptx');
  });

  it('should render stat_callout_quad', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'evidence',
        layout: 'stat_callout_quad',
        title: 'Q4 Results',
        stats: [
          { value: '$12M', label: 'Revenue' },
          { value: '45%', label: 'Growth' },
          { value: '1.2M', label: 'Users' },
          { value: '98%', label: 'Retention' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-stat-quad.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-stat-quad.pptx')).toBe(true);
    fs.unlinkSync('test-stat-quad.pptx');
  });

  it('should render icon_grid_2x2', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'features',
        layout: 'icon_grid_2x2',
        title: 'Core Features',
        features: [
          { title: 'Security', body: 'Enterprise-grade protection', icon: 'FaShieldAlt' },
          { title: 'Speed', body: 'Lightning fast performance', icon: 'FaBolt' },
          { title: 'Scale', body: 'Grows with your needs', icon: 'FaChartLine' },
          { title: 'Support', body: '24/7 expert assistance', icon: 'FaHeadset' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-icon-2x2.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-icon-2x2.pptx')).toBe(true);
    fs.unlinkSync('test-icon-2x2.pptx');
  });

  it('should render card_stack', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'features',
        layout: 'card_stack',
        title: 'Service Tiers',
        cards: [
          { title: 'Basic', body: 'Essential features for small teams' },
          { title: 'Professional', body: 'Advanced tools for growing businesses' },
          { title: 'Enterprise', body: 'Full suite with dedicated support' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-card-stack.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-card-stack.pptx')).toBe(true);
    fs.unlinkSync('test-card-stack.pptx');
  });

  it('should render process_flow_vertical', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'mechanism',
        layout: 'process_flow_vertical',
        title: 'Implementation Steps',
        steps: [
          { label: 'Discovery', description: 'Understand requirements' },
          { label: 'Design', description: 'Create architecture' },
          { label: 'Development', description: 'Build solution' },
          { label: 'Deployment', description: 'Launch to production' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-flow-vertical.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-flow-vertical.pptx')).toBe(true);
    fs.unlinkSync('test-flow-vertical.pptx');
  });

  it('should render comparison_split', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'comparison',
        layout: 'comparison_split',
        title: 'Before vs After',
        comparison: {
          left: {
            header: 'Traditional Approach',
            items: ['Manual processes', 'Slow deployment', 'High costs'],
          },
          right: {
            header: 'Our Solution',
            items: ['Full automation', 'Instant deployment', 'Cost effective'],
          },
        },
      }],
    };

    const result = await generateFromPlan(plan, 'test-comparison.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-comparison.pptx')).toBe(true);
    fs.unlinkSync('test-comparison.pptx');
  });

  it('should render quote_slide', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'evidence',
        layout: 'quote_slide',
        quote: {
          text: 'This product transformed our business operations completely.',
          attribution: 'Jane Doe, CEO of TechCorp',
        },
      }],
    };

    const result = await generateFromPlan(plan, 'test-quote.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-quote.pptx')).toBe(true);
    fs.unlinkSync('test-quote.pptx');
  });

  it('should render timeline', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'timeline',
        layout: 'timeline',
        title: 'Project Roadmap',
        steps: [
          { label: 'Q1 2024', description: 'Research phase' },
          { label: 'Q2 2024', description: 'Development' },
          { label: 'Q3 2024', description: 'Beta launch' },
          { label: 'Q4 2024', description: 'Public release' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-timeline.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-timeline.pptx')).toBe(true);
    fs.unlinkSync('test-timeline.pptx');
  });

  it('should render hub_and_spoke', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'architecture',
        layout: 'hub_and_spoke',
        title: 'Platform Architecture',
        subtitle: 'Core Platform',
        features: [
          { title: 'API', body: 'REST endpoints', icon: 'FaCode' },
          { title: 'Auth', body: 'OAuth 2.0', icon: 'FaLock' },
          { title: 'DB', body: 'PostgreSQL', icon: 'FaDatabase' },
          { title: 'Cache', body: 'Redis', icon: 'FaMemory' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-hub-spoke.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-hub-spoke.pptx')).toBe(true);
    fs.unlinkSync('test-hub-spoke.pptx');
  });

  it('should render pyramid', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'mechanism',
        layout: 'pyramid',
        title: 'Value Hierarchy',
        steps: [
          { label: 'Strategic Vision', description: 'Long-term goals' },
          { label: 'Tactical Planning', description: 'Quarterly objectives' },
          { label: 'Operational Tasks', description: 'Daily activities' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-pyramid.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-pyramid.pptx')).toBe(true);
    fs.unlinkSync('test-pyramid.pptx');
  });

  it('should render data_table', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'evidence',
        layout: 'data_table',
        title: 'Feature Comparison',
        features: [
          { title: 'Storage', body: '100GB included' },
          { title: 'Users', body: 'Unlimited' },
          { title: 'Support', body: '24/7 availability' },
          { title: 'API Access', body: 'Full REST API' },
        ],
      }],
    };

    const result = await generateFromPlan(plan, 'test-data-table.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-data-table.pptx')).toBe(true);
    fs.unlinkSync('test-data-table.pptx');
  });

  it('should render diagram_full (placeholder)', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'architecture',
        layout: 'diagram_full',
        title: 'System Architecture',
      }],
    };

    const result = await generateFromPlan(plan, 'test-diagram-full.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-diagram-full.pptx')).toBe(true);
    fs.unlinkSync('test-diagram-full.pptx');
  });

  it('should render diagram_with_context (placeholder)', async () => {
    const plan: NarrativePlan = {
      metadata: baseMetadata,
      slides: [{
        role: 'architecture',
        layout: 'diagram_with_context',
        title: 'Data Flow',
        subtitle: 'System Overview',
        body: 'The diagram shows how data flows through our platform from ingestion to storage and analysis.',
      }],
    };

    const result = await generateFromPlan(plan, 'test-diagram-context.pptx');
    expect(result.slideCount).toBe(1);
    expect(fs.existsSync('test-diagram-context.pptx')).toBe(true);
    fs.unlinkSync('test-diagram-context.pptx');
  });
});
