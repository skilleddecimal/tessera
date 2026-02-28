/**
 * Test Visual Polish Features
 *
 * Demonstrates the new visual polish algorithms:
 * - Gradient fills
 * - Multi-layer shadows
 * - Glassmorphism
 * - Line styles
 * - Z-layer depth
 * - Micro-polish elements
 * - Background patterns
 * - Typography refinements
 */

import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const PptxGenJS = require('pptxgenjs');

import {
  // Gradient fills
  buildSimpleGradient,
  buildGradientCard,
  buildTripleGradient,
  // Shadows
  buildShadowLayers,
  buildGlow,
  // Glassmorphism
  buildGlassCard,
  buildNeumorphCard,
  GLASS_PRESETS,
  // Lines
  buildHorizontalLine,
  buildAccentBar,
  buildGradientLine,
  LINE_PRESETS,
  // Z-layers
  Z_LAYER,
  buildWithDepth,
  // Micro-polish
  buildPillBadge,
  buildStatusDot,
  buildProgressBar,
  buildStepNumber,
  // Backgrounds
  buildDotGrid,
  buildCornerDecorations,
  buildGradientMesh,
  // Typography
  buildStyledText,
  buildOverline,
  buildPullQuote,
  buildUnderlinedText,
  TYPOGRAPHY_STYLES,
} from '../src/composer/algorithms/index.js';

import type { SlideElement } from '../src/types/index.js';
import { SLIDE } from '../src/design-system/spacing.js';

// Create presentation
const pres = new PptxGenJS();
pres.layout = 'LAYOUT_16x9';
pres.title = 'Visual Polish Test';
pres.author = 'InfographAI';

// Helper to add elements to slide
function addElements(slide: any, elements: SlideElement[]) {
  for (const el of elements) {
    if (el.type === 'shape') {
      const shapeType = el.shapeType === 'OVAL' ? 'ellipse' :
                        el.shapeType === 'ROUNDED_RECTANGLE' ? 'roundRect' :
                        el.shapeType === 'LINE' ? 'line' : 'rect';

      const opts: any = {
        x: el.x,
        y: el.y,
        w: el.w,
        h: el.h,
        fill: { color: el.fill || 'CCCCCC', transparency: el.opacity ? (1 - el.opacity) * 100 : 0 },
      };

      if (el.cornerRadius && el.cornerRadius > 0) {
        opts.rectRadius = el.cornerRadius;
      }

      if (el.stroke) {
        opts.line = { color: el.stroke, width: (el.strokeWidth || 0.01) * 72 };
      }

      slide.addShape(shapeType, opts);
    } else if (el.type === 'text') {
      slide.addText(el.content || '', {
        x: el.x,
        y: el.y,
        w: el.w,
        h: el.h,
        fontSize: el.fontSize || 14,
        fontFace: el.fontFamily || 'Arial',
        color: el.color || '000000',
        bold: el.fontWeight === 'bold',
        align: el.align || 'left',
        valign: 'middle',
      });
    }
  }
}

// Slide 1: Gradient Fills
console.log('Creating Slide 1: Gradient Fills...');
const slide1 = pres.addSlide();
slide1.background = { color: '1F2937' };

// Title
slide1.addText('Gradient Fill Simulation', {
  x: 0.5, y: 0.3, w: 9, h: 0.5,
  fontSize: 28, fontFace: 'Arial', color: 'FFFFFF', bold: true,
});

// Simple gradient
const simpleGradient = buildSimpleGradient(0.5, 1, 2.5, 1.5, '6366F1', '8B5CF6', 'horizontal', 'grad1');
addElements(slide1, simpleGradient);
slide1.addText('Horizontal', { x: 0.5, y: 2.6, w: 2.5, h: 0.3, fontSize: 12, color: 'FFFFFF', align: 'center' });

// Vertical gradient
const vertGradient = buildSimpleGradient(3.5, 1, 2.5, 1.5, '10B981', '3B82F6', 'vertical', 'grad2');
addElements(slide1, vertGradient);
slide1.addText('Vertical', { x: 3.5, y: 2.6, w: 2.5, h: 0.3, fontSize: 12, color: 'FFFFFF', align: 'center' });

// Diagonal gradient
const diagGradient = buildSimpleGradient(6.5, 1, 2.5, 1.5, 'F59E0B', 'EF4444', 'diagonal-down', 'grad3');
addElements(slide1, diagGradient);
slide1.addText('Diagonal', { x: 6.5, y: 2.6, w: 2.5, h: 0.3, fontSize: 12, color: 'FFFFFF', align: 'center' });

// Gradient card
const gradCard = buildGradientCard(0.5, 3.2, 4, 1.8, '4F46E5', '7C3AED', 'diagonal-down', 0.12, 'gcard');
addElements(slide1, gradCard);
slide1.addText('Gradient Card', { x: 0.5, y: 5.1, w: 4, h: 0.3, fontSize: 12, color: 'FFFFFF', align: 'center' });

// Triple gradient
const tripleGrad = buildTripleGradient(5, 3.2, 4, 1.8, 'EC4899', '8B5CF6', '3B82F6', 'horizontal', 'tri');
addElements(slide1, tripleGrad);
slide1.addText('Triple Gradient', { x: 5, y: 5.1, w: 4, h: 0.3, fontSize: 12, color: 'FFFFFF', align: 'center' });

// Slide 2: Shadows & Glassmorphism
console.log('Creating Slide 2: Shadows & Glassmorphism...');
const slide2 = pres.addSlide();
slide2.background = { color: '374151' };

slide2.addText('Shadows & Glassmorphism', {
  x: 0.5, y: 0.3, w: 9, h: 0.5,
  fontSize: 28, fontFace: 'Arial', color: 'FFFFFF', bold: true,
});

// E1 Shadow
const shadow1 = buildShadowLayers(0.5, 1, 2, 1.2, 'E1', 0.1, 'sh1');
addElements(slide2, shadow1);
slide2.addShape('roundRect', { x: 0.5, y: 1, w: 2, h: 1.2, fill: { color: 'FFFFFF' }, rectRadius: 0.1 });
slide2.addText('E1 Shadow', { x: 0.5, y: 2.3, w: 2, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

// E2 Shadow
const shadow2 = buildShadowLayers(3, 1, 2, 1.2, 'E2', 0.1, 'sh2');
addElements(slide2, shadow2);
slide2.addShape('roundRect', { x: 3, y: 1, w: 2, h: 1.2, fill: { color: 'FFFFFF' }, rectRadius: 0.1 });
slide2.addText('E2 Shadow', { x: 3, y: 2.3, w: 2, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

// E3 Shadow
const shadow3 = buildShadowLayers(5.5, 1, 2, 1.2, 'E3', 0.1, 'sh3');
addElements(slide2, shadow3);
slide2.addShape('roundRect', { x: 5.5, y: 1, w: 2, h: 1.2, fill: { color: 'FFFFFF' }, rectRadius: 0.1 });
slide2.addText('E3 Shadow', { x: 5.5, y: 2.3, w: 2, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

// Glow
const glow = buildGlow(8, 1, 1.5, 1.2, '6366F1', 1.5, 0.1, 'glow1');
addElements(slide2, glow);
slide2.addShape('roundRect', { x: 8, y: 1, w: 1.5, h: 1.2, fill: { color: '6366F1' }, rectRadius: 0.1 });
slide2.addText('Glow', { x: 8, y: 2.3, w: 1.5, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

// Glass cards
const glass1 = buildGlassCard(0.5, 3, 2.5, 1.5, 'light', 'gl1');
addElements(slide2, glass1);
slide2.addText('Light Glass', { x: 0.5, y: 4.6, w: 2.5, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

const glass2 = buildGlassCard(3.5, 3, 2.5, 1.5, 'dark', 'gl2');
addElements(slide2, glass2);
slide2.addText('Dark Glass', { x: 3.5, y: 4.6, w: 2.5, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

const neumorph = buildNeumorphCard(6.5, 3, 2.5, 1.5, 'E5E7EB', 0.12, 'nm1');
addElements(slide2, neumorph);
slide2.addText('Neumorphism', { x: 6.5, y: 4.6, w: 2.5, h: 0.3, fontSize: 11, color: 'FFFFFF', align: 'center' });

// Slide 3: Micro-Polish Elements
console.log('Creating Slide 3: Micro-Polish Elements...');
const slide3 = pres.addSlide();
slide3.background = { color: 'F9FAFB' };

slide3.addText('Micro-Polish Elements', {
  x: 0.5, y: 0.3, w: 9, h: 0.5,
  fontSize: 28, fontFace: 'Arial', color: '1F2937', bold: true,
});

// Pill badges
const badge1 = buildPillBadge(0.5, 1, 'NEW', { bgColor: '6366F1' }, 'b1');
addElements(slide3, badge1);
const badge2 = buildPillBadge(1.5, 1, 'BETA', { bgColor: '10B981' }, 'b2');
addElements(slide3, badge2);
const badge3 = buildPillBadge(2.5, 1, 'PRO', { bgColor: 'F59E0B', textColor: '1F2937' }, 'b3');
addElements(slide3, badge3);

// Status dots
const status1 = buildStatusDot(0.5, 1.6, 'success', 0.1, { ring: true }, 'st1');
addElements(slide3, status1);
slide3.addText('Success', { x: 0.7, y: 1.55, w: 1, h: 0.2, fontSize: 10, color: '374151' });

const status2 = buildStatusDot(1.8, 1.6, 'warning', 0.1, { ring: true }, 'st2');
addElements(slide3, status2);
slide3.addText('Warning', { x: 2, y: 1.55, w: 1, h: 0.2, fontSize: 10, color: '374151' });

const status3 = buildStatusDot(3.1, 1.6, 'error', 0.1, { ring: true }, 'st3');
addElements(slide3, status3);
slide3.addText('Error', { x: 3.3, y: 1.55, w: 1, h: 0.2, fontSize: 10, color: '374151' });

// Progress bars
const progress1 = buildProgressBar(0.5, 2.2, 3, 0.75, { showPercentage: true }, 'pr1');
addElements(slide3, progress1);

const progress2 = buildProgressBar(0.5, 2.6, 3, 0.45, { fillColor: '10B981', showPercentage: true }, 'pr2');
addElements(slide3, progress2);

const progress3 = buildProgressBar(0.5, 3.0, 3, 0.30, { fillColor: 'F59E0B', showPercentage: true }, 'pr3');
addElements(slide3, progress3);

// Step numbers
const step1 = buildStepNumber(5, 1, 1, { active: true }, 'sn1');
addElements(slide3, step1);
const step2 = buildStepNumber(5.5, 1, 2, { active: true }, 'sn2');
addElements(slide3, step2);
const step3 = buildStepNumber(6, 1, 3, { active: false }, 'sn3');
addElements(slide3, step3);

// Lines and accent bars
const accentBar = buildAccentBar(0.5, 3.8, 3, 0.04, '6366F1', 'horizontal', 0.02, 'ab1');
addElements(slide3, [accentBar]);

const gradLine = buildGradientLine(0.5, 4.1, 3, '6366F1', '8B5CF6', 3, 'horizontal', 'gl1');
addElements(slide3, gradLine);

// Slide 4: Typography
console.log('Creating Slide 4: Typography...');
const slide4 = pres.addSlide();
slide4.background = { color: 'FFFFFF' };

slide4.addText('Typography Polish', {
  x: 0.5, y: 0.3, w: 9, h: 0.5,
  fontSize: 28, fontFace: 'Arial', color: '1F2937', bold: true,
});

// Overline
const overline = buildOverline(0.5, 1, 3, 'FEATURED', { color: '6366F1' }, 'ol1');
addElements(slide4, [overline]);

// Styled text examples
const heroText = buildStyledText(0.5, 1.3, 6, 'Hero Display Text', 'hero', { color: '1F2937' }, 'ht1');
addElements(slide4, [heroText]);

const bodyText = buildStyledText(0.5, 2.2, 6, 'Body text with optimized line height and letter spacing for maximum readability across different screen sizes.', 'body', { color: '4B5563' }, 'bt1');
addElements(slide4, [bodyText]);

// Pull quote
const pullQuote = buildPullQuote(0.5, 3.2, 6, 'Great design is about making complex things simple, not simple things complex.', {
  textColor: '374151',
  markColor: '6366F1',
  attribution: 'Design Expert',
}, 'pq1');
addElements(slide4, pullQuote);

// Underlined text
const underlined = buildUnderlinedText(6.5, 1, 3, 'Section Title', {
  underlineColor: '6366F1',
  fontSize: 20,
}, 'ul1');
addElements(slide4, underlined);

// Slide 5: Background Patterns
console.log('Creating Slide 5: Background Patterns...');
const slide5 = pres.addSlide();
slide5.background = { color: '1F2937' };

slide5.addText('Background Patterns', {
  x: 0.5, y: 0.3, w: 9, h: 0.5,
  fontSize: 28, fontFace: 'Arial', color: 'FFFFFF', bold: true,
});

// Dot grid (limited for performance)
const dotGrid = buildDotGrid({ spacing: 0.4, dotSize: 0.02, opacity: 0.2 }, 'dg1');
// Only add first 50 dots for demo
addElements(slide5, dotGrid.slice(0, 50));

// Corner decorations
const corners = buildCornerDecorations({
  color: '6366F1',
  opacity: 0.3,
  size: 1.5,
  corners: ['top-right', 'bottom-left'],
  style: 'arc',
}, 'cd1');
addElements(slide5, corners);

// Gradient mesh (small demo area)
const mesh = buildGradientMesh(['6366F1', '8B5CF6', '3B82F6', '10B981'], { segments: 4, opacity: 0.2 }, 'mesh1');
// Position it in a specific area by adjusting
const meshInArea = mesh.slice(0, 16).map((el, i) => ({
  ...el,
  x: 5 + (el.x / SLIDE.WIDTH) * 4,
  y: 1 + (el.y / SLIDE.HEIGHT) * 2.5,
  w: 4 / 4 + 0.01,
  h: 2.5 / 4 + 0.01,
}));
addElements(slide5, meshInArea);
slide5.addText('Gradient Mesh', { x: 5, y: 3.6, w: 4, h: 0.3, fontSize: 12, color: 'FFFFFF', align: 'center' });

// Info text
slide5.addText('Dot Grid Pattern', { x: 0.5, y: 5, w: 4, h: 0.3, fontSize: 12, color: 'FFFFFF' });
slide5.addText('Corner Decorations', { x: 5, y: 5, w: 4, h: 0.3, fontSize: 12, color: 'FFFFFF' });

// Save the presentation
const outputPath = './test-visual-polish.pptx';
console.log(`\nSaving presentation to ${outputPath}...`);

pres.writeFile({ fileName: outputPath })
  .then(() => {
    console.log('✓ Visual Polish Test presentation created successfully!');
    console.log('\nFeatures demonstrated:');
    console.log('  • Gradient fills (horizontal, vertical, diagonal, cards)');
    console.log('  • Multi-layer shadows (E1, E2, E3, glow)');
    console.log('  • Glassmorphism (light, dark, neumorphism)');
    console.log('  • Micro-polish (badges, status dots, progress bars, step numbers)');
    console.log('  • Typography (hero, body, pull quotes, underlined headings)');
    console.log('  • Background patterns (dot grid, corner decorations, gradient mesh)');
  })
  .catch((err: Error) => {
    console.error('Error creating presentation:', err);
    process.exit(1);
  });
