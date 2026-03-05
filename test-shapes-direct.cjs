/**
 * Direct test of new shapes using pptxgenjs
 */

const pptxgenjs = require('pptxgenjs');

async function main() {
  const pres = new pptxgenjs();
  pres.layout = 'LAYOUT_WIDE';
  pres.title = 'Shape Test';

  // Slide 1: Flowchart & Arrows
  const slide1 = pres.addSlide();
  slide1.addText('Flowchart & Arrow Shapes', { x: 0.5, y: 0.3, w: 9, h: 0.5, fontSize: 24, bold: true });

  // Flowchart shapes
  slide1.addShape('flowChartProcess', { x: 0.5, y: 1.0, w: 1.5, h: 0.8, fill: { color: '3B82F6' } });
  slide1.addText('PROCESS', { x: 0.5, y: 1.9, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('flowChartDecision', { x: 2.2, y: 0.9, w: 1.0, h: 1.0, fill: { color: 'EF4444' } });
  slide1.addText('DECISION', { x: 2.2, y: 1.9, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('flowChartTerminator', { x: 3.5, y: 1.0, w: 1.5, h: 0.8, fill: { color: '10B981' } });
  slide1.addText('TERMINATOR', { x: 3.5, y: 1.9, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('flowChartDocument', { x: 5.2, y: 1.0, w: 1.5, h: 0.8, fill: { color: 'F59E0B' } });
  slide1.addText('DOCUMENT', { x: 5.2, y: 1.9, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('flowChartInputOutput', { x: 6.9, y: 1.0, w: 1.5, h: 0.8, fill: { color: '8B5CF6' } });
  slide1.addText('IO', { x: 6.9, y: 1.9, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('flowChartConnector', { x: 8.6, y: 1.1, w: 0.6, h: 0.6, fill: { color: '64748B' } });
  slide1.addText('CONNECTOR', { x: 8.4, y: 1.9, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  // Arrow shapes
  slide1.addShape('rightArrow', { x: 0.5, y: 2.6, w: 1.5, h: 0.6, fill: { color: '3B82F6' } });
  slide1.addText('ARROW_RIGHT', { x: 0.5, y: 3.3, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('notchedRightArrow', { x: 2.2, y: 2.6, w: 1.5, h: 0.6, fill: { color: '10B981' } });
  slide1.addText('NOTCHED', { x: 2.2, y: 3.3, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('chevron', { x: 3.9, y: 2.6, w: 1.5, h: 0.6, fill: { color: 'F59E0B' } });
  slide1.addText('CHEVRON', { x: 3.9, y: 3.3, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('homePlate', { x: 5.6, y: 2.6, w: 1.5, h: 0.6, fill: { color: 'EF4444' } });
  slide1.addText('HOME_PLATE', { x: 5.6, y: 3.3, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('circularArrow', { x: 7.3, y: 2.4, w: 1.0, h: 1.0, fill: { color: '8B5CF6' } });
  slide1.addText('CIRCULAR', { x: 7.3, y: 3.5, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide1.addShape('bentArrow', { x: 8.5, y: 2.4, w: 1.0, h: 1.0, fill: { color: '64748B' } });
  slide1.addText('BENT', { x: 8.5, y: 3.5, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  // Slide 2: Stars & Decorative
  const slide2 = pres.addSlide();
  slide2.addText('Stars, Badges & Decorative Shapes', { x: 0.5, y: 0.3, w: 9, h: 0.5, fontSize: 24, bold: true });

  // Stars
  slide2.addShape('star4', { x: 0.5, y: 1.0, w: 1.0, h: 1.0, fill: { color: 'F59E0B' } });
  slide2.addText('STAR_4', { x: 0.5, y: 2.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('star5', { x: 1.7, y: 1.0, w: 1.0, h: 1.0, fill: { color: 'EF4444' } });
  slide2.addText('STAR_5', { x: 1.7, y: 2.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('star6', { x: 2.9, y: 1.0, w: 1.0, h: 1.0, fill: { color: '3B82F6' } });
  slide2.addText('STAR_6', { x: 2.9, y: 2.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('star8', { x: 4.1, y: 1.0, w: 1.0, h: 1.0, fill: { color: '10B981' } });
  slide2.addText('STAR_8', { x: 4.1, y: 2.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('irregularSeal1', { x: 5.3, y: 1.0, w: 1.0, h: 1.0, fill: { color: '8B5CF6' } });
  slide2.addText('SEAL_1', { x: 5.3, y: 2.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('irregularSeal2', { x: 6.5, y: 1.0, w: 1.0, h: 1.0, fill: { color: 'EC4899' } });
  slide2.addText('SEAL_2', { x: 6.5, y: 2.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  // Decorative
  slide2.addShape('heart', { x: 0.5, y: 2.8, w: 1.0, h: 1.0, fill: { color: 'EF4444' } });
  slide2.addText('HEART', { x: 0.5, y: 3.9, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('cloud', { x: 1.7, y: 2.8, w: 1.2, h: 0.9, fill: { color: '93C5FD' } });
  slide2.addText('CLOUD', { x: 1.7, y: 3.9, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('lightningBolt', { x: 3.1, y: 2.8, w: 0.8, h: 1.0, fill: { color: 'F59E0B' } });
  slide2.addText('LIGHTNING', { x: 2.9, y: 3.9, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('sun', { x: 4.3, y: 2.8, w: 1.0, h: 1.0, fill: { color: 'FBBF24' } });
  slide2.addText('SUN', { x: 4.3, y: 3.9, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('moon', { x: 5.5, y: 2.8, w: 1.0, h: 1.0, fill: { color: '6366F1' } });
  slide2.addText('MOON', { x: 5.5, y: 3.9, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('teardrop', { x: 6.7, y: 2.8, w: 0.8, h: 1.0, fill: { color: '3B82F6' } });
  slide2.addText('TEARDROP', { x: 6.5, y: 3.9, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide2.addShape('smileyFace', { x: 7.9, y: 2.8, w: 1.0, h: 1.0, fill: { color: 'FBBF24' } });
  slide2.addText('SMILEY', { x: 7.9, y: 3.9, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  // Slide 3: Polygons & Gears
  const slide3 = pres.addSlide();
  slide3.addText('Polygons, Gears & 3D Shapes', { x: 0.5, y: 0.3, w: 9, h: 0.5, fontSize: 24, bold: true });

  // Polygons
  slide3.addShape('pentagon', { x: 0.5, y: 1.0, w: 1.0, h: 1.0, fill: { color: '3B82F6' } });
  slide3.addText('PENTAGON', { x: 0.3, y: 2.1, w: 1.4, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('hexagon', { x: 1.7, y: 1.0, w: 1.0, h: 1.0, fill: { color: '10B981' } });
  slide3.addText('HEXAGON', { x: 1.5, y: 2.1, w: 1.4, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('heptagon', { x: 2.9, y: 1.0, w: 1.0, h: 1.0, fill: { color: 'F59E0B' } });
  slide3.addText('HEPTAGON', { x: 2.7, y: 2.1, w: 1.4, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('octagon', { x: 4.1, y: 1.0, w: 1.0, h: 1.0, fill: { color: 'EF4444' } });
  slide3.addText('OCTAGON', { x: 3.9, y: 2.1, w: 1.4, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('trapezoid', { x: 5.3, y: 1.1, w: 1.5, h: 0.8, fill: { color: '8B5CF6' } });
  slide3.addText('TRAPEZOID', { x: 5.3, y: 2.1, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('parallelogram', { x: 7.0, y: 1.1, w: 1.5, h: 0.8, fill: { color: '6366F1' } });
  slide3.addText('PARALLELOGRAM', { x: 6.8, y: 2.1, w: 1.9, h: 0.3, fontSize: 9, align: 'center' });

  // Gears & 3D
  slide3.addShape('gear6', { x: 0.5, y: 2.8, w: 1.2, h: 1.2, fill: { color: '64748B' } });
  slide3.addText('GEAR_6', { x: 0.5, y: 4.1, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('gear9', { x: 1.9, y: 2.8, w: 1.2, h: 1.2, fill: { color: '475569' } });
  slide3.addText('GEAR_9', { x: 1.9, y: 4.1, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('can', { x: 3.3, y: 2.7, w: 1.0, h: 1.3, fill: { color: '94A3B8' } });
  slide3.addText('CAN', { x: 3.3, y: 4.1, w: 1.0, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('cube', { x: 4.5, y: 2.8, w: 1.2, h: 1.2, fill: { color: '3B82F6' } });
  slide3.addText('CUBE', { x: 4.5, y: 4.1, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('funnel', { x: 5.9, y: 2.6, w: 1.5, h: 1.5, fill: { color: '10B981' } });
  slide3.addText('FUNNEL', { x: 5.9, y: 4.2, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide3.addShape('donut', { x: 7.6, y: 2.8, w: 1.2, h: 1.2, fill: { color: 'EC4899' } });
  slide3.addText('DONUT', { x: 7.6, y: 4.1, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  // Slide 4: Callouts & Brackets
  const slide4 = pres.addSlide();
  slide4.addText('Callouts, Brackets & Math Symbols', { x: 0.5, y: 0.3, w: 9, h: 0.5, fontSize: 24, bold: true });

  // Callouts
  slide4.addShape('wedgeRectCallout', { x: 0.5, y: 1.0, w: 2.0, h: 1.0, fill: { color: '3B82F6' } });
  slide4.addText('CALLOUT_RECT', { x: 0.5, y: 2.1, w: 2.0, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('wedgeRoundRectCallout', { x: 2.7, y: 1.0, w: 2.0, h: 1.0, fill: { color: '10B981' } });
  slide4.addText('CALLOUT_ROUND', { x: 2.7, y: 2.1, w: 2.0, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('cloudCallout', { x: 4.9, y: 1.0, w: 2.0, h: 1.0, fill: { color: 'F59E0B' } });
  slide4.addText('CALLOUT_CLOUD', { x: 4.9, y: 2.1, w: 2.0, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('wedgeEllipseCallout', { x: 7.1, y: 1.0, w: 2.0, h: 1.0, fill: { color: '8B5CF6' } });
  slide4.addText('CALLOUT_OVAL', { x: 7.1, y: 2.1, w: 2.0, h: 0.3, fontSize: 9, align: 'center' });

  // Brackets
  slide4.addShape('leftBrace', { x: 0.8, y: 2.8, w: 0.4, h: 1.2, fill: { color: '1E3A8A' } });
  slide4.addShape('rightBrace', { x: 1.4, y: 2.8, w: 0.4, h: 1.2, fill: { color: '1E3A8A' } });
  slide4.addText('BRACES', { x: 0.6, y: 4.1, w: 1.4, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('bracePair', { x: 2.2, y: 2.8, w: 1.5, h: 1.2, fill: { color: '3B82F6' } });
  slide4.addText('BRACE_PAIR', { x: 2.2, y: 4.1, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('leftBracket', { x: 4.0, y: 2.8, w: 0.3, h: 1.2, fill: { color: '10B981' } });
  slide4.addShape('rightBracket', { x: 4.5, y: 2.8, w: 0.3, h: 1.2, fill: { color: '10B981' } });
  slide4.addText('BRACKETS', { x: 3.9, y: 4.1, w: 1.2, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('bracketPair', { x: 5.3, y: 2.8, w: 1.5, h: 1.2, fill: { color: 'F59E0B' } });
  slide4.addText('BRACKET_PAIR', { x: 5.1, y: 4.1, w: 1.9, h: 0.3, fontSize: 9, align: 'center' });

  // Math
  slide4.addShape('mathPlus', { x: 7.2, y: 2.8, w: 0.8, h: 0.8, fill: { color: 'EF4444' } });
  slide4.addText('PLUS', { x: 7.2, y: 3.7, w: 0.8, h: 0.3, fontSize: 9, align: 'center' });

  slide4.addShape('mathEqual', { x: 8.2, y: 2.8, w: 0.8, h: 0.8, fill: { color: '8B5CF6' } });
  slide4.addText('EQUAL', { x: 8.2, y: 3.7, w: 0.8, h: 0.3, fontSize: 9, align: 'center' });

  // Slide 5: Ribbons & Rect Variants
  const slide5 = pres.addSlide();
  slide5.addText('Ribbons, Scrolls & Rectangle Variants', { x: 0.5, y: 0.3, w: 9, h: 0.5, fontSize: 24, bold: true });

  // Ribbons
  slide5.addShape('ribbon', { x: 0.5, y: 1.0, w: 2.5, h: 0.8, fill: { color: 'EF4444' } });
  slide5.addText('RIBBON', { x: 0.5, y: 1.9, w: 2.5, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('ribbon2', { x: 3.2, y: 1.0, w: 2.5, h: 0.8, fill: { color: '3B82F6' } });
  slide5.addText('RIBBON_2', { x: 3.2, y: 1.9, w: 2.5, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('verticalScroll', { x: 6.0, y: 0.9, w: 1.3, h: 1.2, fill: { color: 'F59E0B' } });
  slide5.addText('V_SCROLL', { x: 5.9, y: 2.2, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('horizontalScroll', { x: 7.7, y: 1.0, w: 1.8, h: 0.9, fill: { color: '10B981' } });
  slide5.addText('H_SCROLL', { x: 7.7, y: 2.0, w: 1.8, h: 0.3, fontSize: 9, align: 'center' });

  // Rect variants
  slide5.addShape('round2DiagRect', { x: 0.5, y: 2.8, w: 1.5, h: 1.0, fill: { color: '3B82F6' } });
  slide5.addText('ROUND_2_DIAG', { x: 0.3, y: 3.9, w: 1.9, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('round2SameRect', { x: 2.2, y: 2.8, w: 1.5, h: 1.0, fill: { color: '10B981' } });
  slide5.addText('ROUND_2_SAME', { x: 2.0, y: 3.9, w: 1.9, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('snip2DiagRect', { x: 3.9, y: 2.8, w: 1.5, h: 1.0, fill: { color: 'F59E0B' } });
  slide5.addText('SNIP_2_DIAG', { x: 3.7, y: 3.9, w: 1.9, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('snipRoundRect', { x: 5.6, y: 2.8, w: 1.5, h: 1.0, fill: { color: 'EF4444' } });
  slide5.addText('SNIP_ROUND', { x: 5.4, y: 3.9, w: 1.9, h: 0.3, fontSize: 9, align: 'center' });

  slide5.addShape('bevel', { x: 7.3, y: 2.8, w: 1.5, h: 1.0, fill: { color: '8B5CF6' } });
  slide5.addText('BEVEL', { x: 7.3, y: 3.9, w: 1.5, h: 0.3, fontSize: 9, align: 'center' });

  const outputPath = 'shape-test-direct.pptx';
  await pres.writeFile({ fileName: outputPath });
  console.log(`Generated: ${outputPath}`);
  console.log('Shapes tested: 60+');
}

main().catch(console.error);
