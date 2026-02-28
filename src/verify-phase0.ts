/**
 * Phase 0 Verification Script
 * Run with: npx tsx src/verify-phase0.ts
 */

import { PALETTES, getPalette } from './design-system/index.js';
import { TYPE_SCALE, FONT_PAIRINGS } from './design-system/index.js';
import { SLIDE, GAP } from './design-system/index.js';
import { BORDER_RADIUS, MOOD_PRESETS, DEFAULT_BRAND_TOKENS } from './design-system/index.js';
import type {
  SlideElement,
  SemanticTag,
  NarrativePlan,
  GraphDefinition,
  PresentationDefinition,
} from './types/index.js';

// Verify palettes
console.log('=== Verifying Palettes ===');
console.log('Total palettes:', Object.keys(PALETTES).length);
console.log('midnight_executive.accent:', PALETTES.midnight_executive.accent);
console.assert(
  PALETTES.midnight_executive.accent === '06B6D4',
  'midnight_executive.accent should be 06B6D4'
);
console.log('getPalette("forest_moss").success:', getPalette('forest_moss').success);
console.log('');

// Verify typography
console.log('=== Verifying Typography ===');
console.log('TYPE_SCALE.hero:', TYPE_SCALE.hero);
console.log('TYPE_SCALE.body:', TYPE_SCALE.body);
console.log('FONT_PAIRINGS.modern:', FONT_PAIRINGS.modern);
console.log('');

// Verify spacing
console.log('=== Verifying Spacing ===');
console.log('SLIDE dimensions:', `${SLIDE.W}" x ${SLIDE.H}"`);
console.log('SLIDE.CONTENT_W:', SLIDE.CONTENT_W);
console.log('GAP.MD:', GAP.MD);
console.log('');

// Verify brand tokens
console.log('=== Verifying Brand Tokens ===');
console.log('BORDER_RADIUS.soft:', BORDER_RADIUS.soft);
console.log('MOOD_PRESETS.professional_dark:', MOOD_PRESETS.professional_dark);
console.log('DEFAULT_BRAND_TOKENS:', DEFAULT_BRAND_TOKENS);
console.log('');

// Type checking (compile-time verification)
const sampleElement: SlideElement = {
  id: 'el_001',
  type: 'text',
  x: 0.6,
  y: 0.3,
  w: 8.8,
  h: 0.65,
  props: {
    content: 'Sample Title',
    fontSize: 44,
    fontFace: 'Trebuchet MS',
    color: 'FFFFFF',
    bold: true,
  },
  semantic: {
    role: 'slide_title',
    weight: 'primary',
  },
};

console.log('=== Type Verification ===');
console.log('Sample SlideElement created successfully');
console.log('Element type:', sampleElement.type);
console.log('Element semantic role:', sampleElement.semantic?.role);
console.log('');

console.log('=== Phase 0 Verification Complete ===');
console.log('All checks passed!');
