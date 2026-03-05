/**
 * Test new shapes through the pipeline
 */

import { generateFromPlan } from './dist/index.js';

const plan = {
  metadata: {
    title: 'Shape Test',
    theme: 'corporate',
    palette: {
      primary: '#1E3A8A',
      accent: '#3B82F6',
      text: '#1F2937',
      textMuted: '#6B7280',
      background: '#FFFFFF',
    },
    fonts: { header: 'Arial', body: 'Arial' },
  },
  slides: [
    {
      id: 'slide_001',
      role: 'content',
      layout: 'diagram_full',
      title: 'New Shape Test - Flowchart & Arrows',
      elements: [
        // Flowchart shapes
        { type: 'shape', x: 0.5, y: 1.2, w: 1.5, h: 0.8, shapeType: 'FLOWCHART_PROCESS', fill: '3B82F6' },
        { type: 'shape', x: 2.2, y: 1.2, w: 1.0, h: 1.0, shapeType: 'FLOWCHART_DECISION', fill: 'EF4444' },
        { type: 'shape', x: 3.5, y: 1.2, w: 1.5, h: 0.8, shapeType: 'FLOWCHART_TERMINATOR', fill: '10B981' },
        { type: 'shape', x: 5.2, y: 1.2, w: 1.5, h: 0.8, shapeType: 'FLOWCHART_DOCUMENT', fill: 'F59E0B' },
        { type: 'shape', x: 6.9, y: 1.2, w: 1.5, h: 0.8, shapeType: 'FLOWCHART_IO', fill: '8B5CF6' },

        // Arrow shapes
        { type: 'shape', x: 0.5, y: 2.5, w: 1.5, h: 0.6, shapeType: 'ARROW_RIGHT', fill: '3B82F6' },
        { type: 'shape', x: 2.2, y: 2.5, w: 1.5, h: 0.6, shapeType: 'NOTCHED_RIGHT_ARROW', fill: '10B981' },
        { type: 'shape', x: 3.9, y: 2.5, w: 1.5, h: 0.6, shapeType: 'CHEVRON', fill: 'F59E0B' },
        { type: 'shape', x: 5.6, y: 2.5, w: 1.5, h: 0.6, shapeType: 'HOME_PLATE', fill: 'EF4444' },
        { type: 'shape', x: 7.3, y: 2.3, w: 1.0, h: 1.0, shapeType: 'CIRCULAR_ARROW', fill: '8B5CF6' },
      ],
    },
    {
      id: 'slide_002',
      role: 'content',
      layout: 'diagram_full',
      title: 'New Shape Test - Stars, Badges & Decorative',
      elements: [
        // Stars
        { type: 'shape', x: 0.5, y: 1.2, w: 1.0, h: 1.0, shapeType: 'STAR_5', fill: 'F59E0B' },
        { type: 'shape', x: 1.7, y: 1.2, w: 1.0, h: 1.0, shapeType: 'STAR_6', fill: 'EF4444' },
        { type: 'shape', x: 2.9, y: 1.2, w: 1.0, h: 1.0, shapeType: 'STAR_8', fill: '3B82F6' },
        { type: 'shape', x: 4.1, y: 1.2, w: 1.0, h: 1.0, shapeType: 'SEAL_1', fill: '10B981' },
        { type: 'shape', x: 5.3, y: 1.2, w: 1.0, h: 1.0, shapeType: 'SEAL_2', fill: '8B5CF6' },

        // Decorative
        { type: 'shape', x: 0.5, y: 2.5, w: 1.0, h: 1.0, shapeType: 'HEART', fill: 'EF4444' },
        { type: 'shape', x: 1.7, y: 2.5, w: 1.0, h: 1.0, shapeType: 'CLOUD', fill: '93C5FD' },
        { type: 'shape', x: 2.9, y: 2.5, w: 1.0, h: 1.0, shapeType: 'LIGHTNING', fill: 'F59E0B' },
        { type: 'shape', x: 4.1, y: 2.5, w: 1.0, h: 1.0, shapeType: 'SUN', fill: 'FBBF24' },
        { type: 'shape', x: 5.3, y: 2.5, w: 1.0, h: 1.0, shapeType: 'MOON', fill: '6366F1' },
        { type: 'shape', x: 6.5, y: 2.5, w: 1.0, h: 1.0, shapeType: 'TEARDROP', fill: '3B82F6' },
        { type: 'shape', x: 7.7, y: 2.5, w: 1.0, h: 1.0, shapeType: 'SMILEY', fill: 'FBBF24' },
      ],
    },
    {
      id: 'slide_003',
      role: 'content',
      layout: 'diagram_full',
      title: 'New Shape Test - Polygons & Gears',
      elements: [
        // Polygons
        { type: 'shape', x: 0.5, y: 1.2, w: 1.0, h: 1.0, shapeType: 'PENTAGON', fill: '3B82F6' },
        { type: 'shape', x: 1.7, y: 1.2, w: 1.0, h: 1.0, shapeType: 'HEXAGON', fill: '10B981' },
        { type: 'shape', x: 2.9, y: 1.2, w: 1.0, h: 1.0, shapeType: 'HEPTAGON', fill: 'F59E0B' },
        { type: 'shape', x: 4.1, y: 1.2, w: 1.0, h: 1.0, shapeType: 'OCTAGON', fill: 'EF4444' },
        { type: 'shape', x: 5.3, y: 1.2, w: 1.5, h: 0.8, shapeType: 'TRAPEZOID', fill: '8B5CF6' },
        { type: 'shape', x: 7.0, y: 1.2, w: 1.5, h: 0.8, shapeType: 'PARALLELOGRAM', fill: '6366F1' },

        // Gears & Mechanical
        { type: 'shape', x: 0.5, y: 2.5, w: 1.2, h: 1.2, shapeType: 'GEAR_6', fill: '64748B' },
        { type: 'shape', x: 1.9, y: 2.5, w: 1.2, h: 1.2, shapeType: 'GEAR_9', fill: '475569' },
        { type: 'shape', x: 3.3, y: 2.5, w: 1.0, h: 1.2, shapeType: 'CAN', fill: '94A3B8' },
        { type: 'shape', x: 4.5, y: 2.5, w: 1.2, h: 1.2, shapeType: 'CUBE', fill: '3B82F6' },

        // Native funnel shape
        { type: 'shape', x: 6.0, y: 2.3, w: 1.5, h: 1.5, shapeType: 'FUNNEL', fill: '10B981' },
      ],
    },
    {
      id: 'slide_004',
      role: 'content',
      layout: 'diagram_full',
      title: 'New Shape Test - Callouts & Brackets',
      elements: [
        // Callouts
        { type: 'shape', x: 0.5, y: 1.2, w: 2.0, h: 1.2, shapeType: 'CALLOUT_RECT', fill: '3B82F6' },
        { type: 'shape', x: 2.7, y: 1.2, w: 2.0, h: 1.2, shapeType: 'CALLOUT_ROUND_RECT', fill: '10B981' },
        { type: 'shape', x: 4.9, y: 1.2, w: 2.0, h: 1.2, shapeType: 'CALLOUT_CLOUD', fill: 'F59E0B' },

        // Brackets & Braces
        { type: 'shape', x: 0.5, y: 2.8, w: 0.4, h: 1.5, shapeType: 'LEFT_BRACE', fill: '1E3A8A' },
        { type: 'shape', x: 1.1, y: 2.8, w: 0.4, h: 1.5, shapeType: 'RIGHT_BRACE', fill: '1E3A8A' },
        { type: 'shape', x: 2.0, y: 2.8, w: 1.5, h: 1.5, shapeType: 'BRACE_PAIR', fill: '3B82F6' },
        { type: 'shape', x: 3.7, y: 2.8, w: 0.3, h: 1.5, shapeType: 'LEFT_BRACKET', fill: '10B981' },
        { type: 'shape', x: 4.2, y: 2.8, w: 0.3, h: 1.5, shapeType: 'RIGHT_BRACKET', fill: '10B981' },
        { type: 'shape', x: 4.8, y: 2.8, w: 1.5, h: 1.5, shapeType: 'BRACKET_PAIR', fill: 'F59E0B' },

        // Math symbols
        { type: 'shape', x: 6.5, y: 2.8, w: 0.8, h: 0.8, shapeType: 'MATH_PLUS', fill: 'EF4444' },
        { type: 'shape', x: 7.5, y: 2.8, w: 0.8, h: 0.8, shapeType: 'MATH_EQUAL', fill: '8B5CF6' },
        { type: 'shape', x: 8.5, y: 2.8, w: 0.8, h: 0.8, shapeType: 'CROSS', fill: '3B82F6' },
      ],
    },
    {
      id: 'slide_005',
      role: 'content',
      layout: 'diagram_full',
      title: 'New Shape Test - Ribbons & Rect Variants',
      elements: [
        // Ribbons
        { type: 'shape', x: 0.5, y: 1.2, w: 2.5, h: 0.8, shapeType: 'RIBBON', fill: 'EF4444' },
        { type: 'shape', x: 3.2, y: 1.2, w: 2.5, h: 0.8, shapeType: 'RIBBON_2', fill: '3B82F6' },
        { type: 'shape', x: 6.0, y: 1.0, w: 1.5, h: 1.2, shapeType: 'VERTICAL_SCROLL', fill: 'F59E0B' },
        { type: 'shape', x: 7.7, y: 1.2, w: 2.0, h: 0.8, shapeType: 'HORIZONTAL_SCROLL', fill: '10B981' },

        // Rounded rect variants
        { type: 'shape', x: 0.5, y: 2.5, w: 1.5, h: 1.0, shapeType: 'ROUND_2_DIAG', fill: '3B82F6' },
        { type: 'shape', x: 2.2, y: 2.5, w: 1.5, h: 1.0, shapeType: 'ROUND_2_SAME', fill: '10B981' },
        { type: 'shape', x: 3.9, y: 2.5, w: 1.5, h: 1.0, shapeType: 'SNIP_2_DIAG', fill: 'F59E0B' },
        { type: 'shape', x: 5.6, y: 2.5, w: 1.5, h: 1.0, shapeType: 'SNIP_ROUND_RECT', fill: 'EF4444' },
        { type: 'shape', x: 7.3, y: 2.5, w: 1.5, h: 1.0, shapeType: 'BEVEL', fill: '8B5CF6' },
      ],
    },
  ],
};

// Convert elements to proper SlideElement format
plan.slides = plan.slides.map(slide => ({
  ...slide,
  elements: slide.elements?.map((el, i) => ({
    id: `shape_${String(i + 1).padStart(3, '0')}`,
    type: el.type,
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    props: {
      shape: el.shapeType,
      fill: el.fill,
    },
    semantic: { role: 'diagram_shape', weight: 'primary' },
  })),
}));

async function main() {
  console.log('Testing new shapes through the pipeline...\n');
  console.log('Slides:');
  plan.slides.forEach((slide, i) => {
    console.log(`  ${i + 1}. ${slide.title}`);
  });
  console.log('');

  try {
    const result = await generateFromPlan(plan, 'shape-test.pptx');
    console.log('Generated successfully!');
    console.log(`  Output: ${result.outputPath}`);
    console.log(`  Quality: ${result.qualityScore}/100`);
  } catch (error) {
    console.error('Failed:', error);
    process.exit(1);
  }
}

main();
