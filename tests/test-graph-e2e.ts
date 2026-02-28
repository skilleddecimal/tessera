/**
 * End-to-end test for graph engine rendering
 *
 * This test creates a presentation with diagram slides
 * to verify the dagre layout engine works correctly.
 */

import { composeSlide } from '../src/composer/index.js';
import { renderPptx } from '../src/renderer/pptx-renderer.js';
import type { SlideElement, SlideNarrative, PresentationMetadata, PresentationDefinition, SlideDefinition } from '../src/types/index.js';
import * as fs from 'fs';
import * as path from 'path';

// Test presentation with graph slides
const testSlides: SlideNarrative[] = [
    {
      role: 'title',
      layout: 'hero_statement',
      title: 'System Architecture Overview',
      subtitle: 'Graph Engine Test',
    },
    {
      role: 'mechanism',
      layout: 'diagram_full',
      title: 'Request Flow',
      graph: {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'client', label: 'Client', type: 'user', emphasis: true },
          { id: 'api', label: 'API Gateway', type: 'service' },
          { id: 'auth', label: 'Auth Service', type: 'security' },
          { id: 'cache', label: 'Redis Cache', type: 'datastore' },
          { id: 'db', label: 'Database', type: 'datastore' },
          { id: 'queue', label: 'Message Queue', type: 'queue' },
          { id: 'worker', label: 'Worker', type: 'process' },
        ],
        edges: [
          { from: 'client', to: 'api', arrow: 'end', label: 'HTTPS' },
          { from: 'api', to: 'auth', arrow: 'end', label: 'Verify' },
          { from: 'api', to: 'cache', arrow: 'end' },
          { from: 'cache', to: 'db', arrow: 'end', label: 'Miss' },
          { from: 'api', to: 'queue', arrow: 'end' },
          { from: 'queue', to: 'worker', arrow: 'end', critical_path: true },
          { from: 'worker', to: 'db', arrow: 'end' },
        ],
      },
    },
    {
      role: 'mechanism',
      layout: 'diagram_with_context',
      title: 'Decision Tree',
      subtitle: 'Processing Logic',
      body: 'This diagram shows the decision flow for processing incoming requests. Each node represents a decision point or action.',
      graph: {
        direction: 'top_to_bottom',
        nodes: [
          { id: 'start', label: 'Start', type: 'entry_point' },
          { id: 'valid', label: 'Valid Request?', type: 'decision' },
          { id: 'process', label: 'Process', type: 'process' },
          { id: 'error', label: 'Error Handler', type: 'process' },
          { id: 'end', label: 'End', type: 'exit_point' },
        ],
        edges: [
          { from: 'start', to: 'valid', arrow: 'end' },
          { from: 'valid', to: 'process', arrow: 'end', label: 'Yes' },
          { from: 'valid', to: 'error', arrow: 'end', label: 'No' },
          { from: 'process', to: 'end', arrow: 'end' },
          { from: 'error', to: 'end', arrow: 'end' },
        ],
      },
    },
    {
      role: 'mechanism',
      layout: 'diagram_full',
      title: 'Network Topology',
      graph: {
        direction: 'left_to_right',
        nodes: [
          { id: 'internet', label: 'Internet', type: 'external' },
          { id: 'lb', label: 'Load Balancer', type: 'service', emphasis: true },
          { id: 'web1', label: 'Web Server 1', type: 'service' },
          { id: 'web2', label: 'Web Server 2', type: 'service' },
          { id: 'app', label: 'App Server', type: 'process' },
        ],
        edges: [
          { from: 'internet', to: 'lb', arrow: 'end' },
          { from: 'lb', to: 'web1', arrow: 'end' },
          { from: 'lb', to: 'web2', arrow: 'end' },
          { from: 'web1', to: 'app', arrow: 'end' },
          { from: 'web2', to: 'app', arrow: 'end' },
        ],
        groups: [
          { id: 'dmz', label: 'DMZ', members: ['lb'], style: 'dashed_border' },
          { id: 'private', label: 'Private Network', members: ['web1', 'web2', 'app'], style: 'shaded' },
        ],
      },
    },
    {
      role: 'closing',
      layout: 'closing_slide',
      title: 'Questions?',
      subtitle: 'Graph Engine Test Complete',
      body: 'Contact Us',
    },
];

const testMeta: PresentationMetadata = {
  title: 'Graph Engine E2E Test',
  slide_count: 5,
  aspect_ratio: '16:9',
  palette: {
    primary: '1E3A8A',
    secondary: '3B82F6',
    accent: 'F59E0B',
    background: 'FFFFFF',
    cardBg: 'F3F4F6',
    text: '1F2937',
    textMuted: '6B7280',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'EF4444',
  },
  fonts: {
    header: 'Arial',
    body: 'Arial',
  },
  brand_tokens: {
    logo_placement: 'bottom_right',
    border_radius: 'medium',
    shadow_style: 'subtle',
  },
};

async function runTest() {
  console.log('Starting Graph Engine E2E Test...\n');

  // Step 1: Compose elements
  console.log('1. Composing presentation elements...');
  const elements: SlideElement[][] = testSlides.map(slide => composeSlide(slide, testMeta));
  console.log(`   Generated ${elements.length} slides with elements:`);

  for (let i = 0; i < elements.length; i++) {
    const slideElements = elements[i];
    const nodeCount = slideElements.filter(e => e.semantic?.role === 'diagram_node').length;
    const edgeCount = slideElements.filter(e => e.semantic?.role === 'diagram_edge').length;
    const groupCount = slideElements.filter(e => e.semantic?.role === 'graph_group').length;

    console.log(`   Slide ${i + 1}: ${slideElements.length} elements`);
    if (nodeCount > 0 || edgeCount > 0) {
      console.log(`           (${nodeCount} nodes, ${edgeCount} edges, ${groupCount} groups)`);
    }
  }

  // Step 2: Build presentation definition
  console.log('\n2. Building presentation definition...');
  const slideDefinitions: SlideDefinition[] = elements.map((slideElements, index) => ({
    index,
    background: testMeta.palette.background,
    elements: slideElements,
  }));

  const presentationDef: PresentationDefinition = {
    metadata: testMeta,
    slides: slideDefinitions,
  };
  console.log(`   Built ${presentationDef.slides.length} slide definitions`);

  // Step 3: Render to PPTX
  console.log('\n3. Rendering to PPTX...');
  const outputPath = path.join(process.cwd(), 'output', `graph-engine-test-${Date.now()}.pptx`);
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  await renderPptx(presentationDef, outputPath);
  console.log(`   Saved to: ${outputPath}`);

  // Step 4: Verify graph elements
  console.log('\n4. Verifying graph elements...');

  // Check slide 2 (diagram_full) - 7 graph nodes generate 14 elements (shape + label each)
  const slide2 = elements[1];
  const slide2Nodes = slide2.filter(e => e.semantic?.role === 'diagram_node');
  const slide2Edges = slide2.filter(e => e.semantic?.role === 'diagram_edge');

  // 7 nodes * 2 (shape + label) = 14 node elements
  if (slide2Nodes.length < 14) {
    throw new Error(`Expected at least 14 node elements in slide 2, got ${slide2Nodes.length}`);
  }
  // 7 edges + some have labels = 10 edge elements
  if (slide2Edges.length < 7) {
    throw new Error(`Expected at least 7 edge elements in slide 2, got ${slide2Edges.length}`);
  }
  console.log(`   ✓ Slide 2 (diagram_full): ${slide2Nodes.length} node elements, ${slide2Edges.length} edge elements`);

  // Check slide 3 (diagram_with_context) - 5 graph nodes
  const slide3 = elements[2];
  const slide3Nodes = slide3.filter(e => e.semantic?.role === 'diagram_node');
  const slide3Edges = slide3.filter(e => e.semantic?.role === 'diagram_edge');

  // 5 nodes * 2 = 10 node elements
  if (slide3Nodes.length < 10) {
    throw new Error(`Expected at least 10 node elements in slide 3, got ${slide3Nodes.length}`);
  }
  // 5 edges + labels
  if (slide3Edges.length < 5) {
    throw new Error(`Expected at least 5 edge elements in slide 3, got ${slide3Edges.length}`);
  }
  console.log(`   ✓ Slide 3 (diagram_with_context): ${slide3Nodes.length} node elements, ${slide3Edges.length} edge elements`);

  // Check slide 4 with groups
  const slide4 = elements[3];
  const slide4Groups = slide4.filter(e => e.semantic?.role === 'graph_group');

  if (slide4Groups.length !== 2) {
    throw new Error(`Expected 2 groups in slide 4, got ${slide4Groups.length}`);
  }
  console.log('   ✓ Slide 4 (with groups): 2 groups');

  // Verify node positions are valid
  console.log('\n5. Verifying node positions...');
  for (let i = 1; i <= 3; i++) {
    const slideElements = elements[i];
    const shapes = slideElements.filter(e => e.type === 'shape' && e.semantic?.role === 'diagram_node');

    for (const shape of shapes) {
      if (shape.x < 0 || shape.y < 0) {
        throw new Error(`Invalid node position: x=${shape.x}, y=${shape.y}`);
      }
      if (shape.w <= 0 || shape.h <= 0) {
        throw new Error(`Invalid node dimensions: w=${shape.w}, h=${shape.h}`);
      }
    }
  }
  console.log('   ✓ All node positions are valid');

  console.log('\n========================================');
  console.log('Graph Engine E2E Test PASSED!');
  console.log('========================================');
}

runTest().catch(err => {
  console.error('\nTest FAILED:', err);
  process.exit(1);
});
