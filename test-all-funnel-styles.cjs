/**
 * Test script to generate all 5 funnel styles
 * Each slide uses titles/data that trigger semantic style selection
 */

const pptxgenjs = require('pptxgenjs');
const path = require('path');

// Mock metadata matching the InfographAI palette
const META = {
  palette: {
    primary: '#1E3A8A',
    accent: '#3B82F6',
    text: '#1F2937',
    textMuted: '#6B7280',
    background: 'FFFFFF',
  },
  fonts: {
    header: 'Arial',
    body: 'Arial',
  },
};

// Color interpolation helper
function interpolateColor(startHex, endHex, t) {
  const start = {
    r: parseInt(startHex.slice(0, 2), 16),
    g: parseInt(startHex.slice(2, 4), 16),
    b: parseInt(startHex.slice(4, 6), 16),
  };
  const end = {
    r: parseInt(endHex.slice(0, 2), 16),
    g: parseInt(endHex.slice(2, 4), 16),
    b: parseInt(endHex.slice(4, 6), 16),
  };
  const r = Math.round(start.r + (end.r - start.r) * t);
  const g = Math.round(start.g + (end.g - start.g) * t);
  const b = Math.round(start.b + (end.b - start.b) * t);
  return ((r << 16) | (g << 8) | b).toString(16).padStart(6, '0').toUpperCase();
}

// Test data for each funnel style
const FUNNEL_TESTS = [
  {
    title: 'Sales Pipeline Revenue Breakdown',
    subtitle: 'Leads to Deals Conversion',
    style: 'horizontal',
    stages: [
      { label: 'Leads', value: '10,000' },
      { label: 'Prospects', value: '5,200' },
      { label: 'Opportunities', value: '2,800' },
      { label: 'Negotiations', value: '1,400' },
      { label: 'Closed Deals', value: '680' },
    ],
  },
  {
    title: 'Customer Conversion Journey',
    subtitle: 'User Drop-off Analysis',
    style: 'trapezoid',
    stages: [
      { label: 'Visitors', value: '100,000' },
      { label: 'Engaged Users', value: '45,000' },
      { label: 'Sign-ups', value: '12,000' },
      { label: 'Active Users', value: '6,500' },
      { label: 'Paying Customers', value: '2,100' },
    ],
  },
  {
    title: 'Workflow Process Steps',
    subtitle: 'Sequential Stage Analysis',
    style: 'numbered',
    stages: [
      { label: 'Initial Review', value: '95%' },
      { label: 'Documentation', value: '78%' },
      { label: 'Approval Phase', value: '62%' },
      { label: 'Final Processing', value: '45%' },
    ],
  },
  {
    title: 'Performance Rate Comparison',
    subtitle: 'KPI Benchmark Metrics',
    style: 'paired',
    stages: [
      { label: 'Awareness', value: '85%' },
      { label: 'Consideration', value: '62%' },
      { label: 'Preference', value: '41%' },
      { label: 'Purchase', value: '24%' },
    ],
  },
  {
    title: 'Total Volume Growth Metrics',
    subtitle: 'Quantity by Stage',
    style: 'split',
    stages: [
      { label: 'Raw Leads', value: '50,000' },
      { label: 'Qualified', value: '28,500' },
      { label: 'Proposals', value: '12,400' },
      { label: 'Closed Won', value: '4,200' },
    ],
  },
];

// Render functions for each style
function renderHorizontalFunnel(pres, slideData) {
  const slide = pres.addSlide();
  const { palette: P, fonts: F } = META;
  const stages = slideData.stages;
  const n = stages.length;

  const titleY = 0.2;
  const funnelStartY = 1.0;
  const funnelHeight = 4.2;
  const bandH = funnelHeight / n;
  const maxW = 5.5;
  const minW = 1.8;
  const barLeft = 0.6;

  const startColor = P.accent.replace('#', '');
  const endColor = P.primary.replace('#', '');

  // Title
  slide.addText(slideData.title, {
    x: 0.3, y: titleY, w: 9.4, h: 0.45,
    fontSize: 24, fontFace: F.header, color: P.text.replace('#', ''),
    bold: true, align: 'center', valign: 'middle',
  });

  // Subtitle
  slide.addText(slideData.subtitle, {
    x: 0.3, y: titleY + 0.45, w: 9.4, h: 0.3,
    fontSize: 12, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center', valign: 'middle',
  });

  // Style indicator
  slide.addText(`Style: ${slideData.style.toUpperCase()}`, {
    x: 0.3, y: 5.2, w: 9.4, h: 0.25,
    fontSize: 10, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center',
  });

  // Funnel bands
  for (let i = 0; i < n; i++) {
    const stage = stages[i];
    const t = n > 1 ? i / (n - 1) : 0;
    const bandW = maxW - (maxW - minW) * t;
    const bandY = funnelStartY + i * bandH;
    const actualH = bandH - 0.04;
    const bandColor = interpolateColor(startColor, endColor, t);

    // Bar
    slide.addShape('roundRect', {
      x: barLeft, y: bandY, w: bandW, h: actualH,
      fill: { color: bandColor }, rectRadius: 0.08,
    });

    // Label on bar
    slide.addText(stage.label, {
      x: barLeft + 0.2, y: bandY + (actualH - 0.35) / 2, w: bandW - 0.4, h: 0.35,
      fontSize: 11, fontFace: F.body, color: 'FFFFFF', bold: true,
      align: 'left', valign: 'middle',
    });

    // Value on right
    slide.addText(stage.value, {
      x: 6.5, y: bandY + (actualH - 0.5) / 2, w: 1.8, h: 0.5,
      fontSize: 20, fontFace: F.header, color: bandColor, bold: true,
      align: 'left', valign: 'middle',
    });

    // Secondary label
    slide.addText(stage.label, {
      x: 8.3, y: bandY + (actualH - 0.35) / 2, w: 1.4, h: 0.35,
      fontSize: 10, fontFace: F.body, color: P.textMuted.replace('#', ''),
      align: 'left', valign: 'middle',
    });
  }
}

function renderTrapezoidFunnel(pres, slideData) {
  const slide = pres.addSlide();
  const { palette: P, fonts: F } = META;
  const stages = slideData.stages;
  const n = stages.length;

  const titleY = 0.15;
  const funnelStartY = 0.85;
  const funnelEndY = 5.15;
  const funnelHeight = funnelEndY - funnelStartY;
  const bandHeight = funnelHeight / n;
  const maxWidth = 8.5;
  const minWidth = 3.0;
  const centerX = 5.0;

  const startColor = P.accent.replace('#', '');
  const endColor = P.primary.replace('#', '');

  // Title
  slide.addText(slideData.title, {
    x: 0.3, y: titleY, w: 9.4, h: 0.4,
    fontSize: 24, fontFace: F.header, color: P.text.replace('#', ''),
    bold: true, align: 'center', valign: 'middle',
  });

  // Subtitle
  slide.addText(slideData.subtitle, {
    x: 0.3, y: titleY + 0.4, w: 9.4, h: 0.25,
    fontSize: 12, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center', valign: 'middle',
  });

  // Style indicator
  slide.addText(`Style: ${slideData.style.toUpperCase()}`, {
    x: 0.3, y: 5.2, w: 9.4, h: 0.25,
    fontSize: 10, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center',
  });

  // Funnel bands
  for (let i = 0; i < n; i++) {
    const stage = stages[i];
    const t = n > 1 ? i / (n - 1) : 0;
    const bandWidth = maxWidth - (maxWidth - minWidth) * t;
    const bandY = funnelStartY + i * bandHeight;
    const actualBandH = bandHeight - 0.03;
    const bandColor = interpolateColor(startColor, endColor, t);
    const bandLeft = centerX - bandWidth / 2;

    // Band
    slide.addShape('roundRect', {
      x: bandLeft, y: bandY, w: bandWidth, h: actualBandH,
      fill: { color: bandColor }, rectRadius: 0.1,
    });

    // Label
    slide.addText(stage.label, {
      x: bandLeft + 0.25, y: bandY + (actualBandH - 0.32) / 2, w: bandWidth * 0.55 - 0.5, h: 0.32,
      fontSize: 13, fontFace: F.body, color: 'FFFFFF', bold: true,
      align: 'left', valign: 'middle',
    });

    // Value
    slide.addText(stage.value, {
      x: centerX + 0.25, y: bandY + (actualBandH - 0.32) / 2, w: bandWidth * 0.45 - 0.5, h: 0.32,
      fontSize: 16, fontFace: F.header, color: 'FFFFFF', bold: true,
      align: 'right', valign: 'middle',
    });
  }
}

function renderNumberedFunnel(pres, slideData) {
  const slide = pres.addSlide();
  const { palette: P, fonts: F } = META;
  const stages = slideData.stages;
  const n = stages.length;

  const titleY = 0.2;
  const funnelStartY = 1.0;
  const funnelHeight = 4.0;
  const bandH = funnelHeight / n;
  const maxW = 5.0;
  const minW = 2.0;

  const startColor = P.accent.replace('#', '');
  const endColor = P.primary.replace('#', '');

  // Title
  slide.addText(slideData.title, {
    x: 0.3, y: titleY, w: 9.4, h: 0.45,
    fontSize: 24, fontFace: F.header, color: P.text.replace('#', ''),
    bold: true, align: 'center', valign: 'middle',
  });

  // Subtitle
  slide.addText(slideData.subtitle, {
    x: 0.3, y: titleY + 0.45, w: 9.4, h: 0.3,
    fontSize: 12, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center', valign: 'middle',
  });

  // Style indicator
  slide.addText(`Style: ${slideData.style.toUpperCase()}`, {
    x: 0.3, y: 5.2, w: 9.4, h: 0.25,
    fontSize: 10, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center',
  });

  // Funnel bands
  for (let i = 0; i < n; i++) {
    const stage = stages[i];
    const t = n > 1 ? i / (n - 1) : 0;
    const bandW = maxW - (maxW - minW) * t;
    const bandY = funnelStartY + i * bandH;
    const actualH = bandH - 0.05;
    const barRight = 9.5;
    const barX = barRight - bandW;
    const bandColor = interpolateColor(startColor, endColor, t);

    // Step number
    slide.addText(`0${i + 1}`, {
      x: 0.5, y: bandY + (actualH - 0.5) / 2, w: 0.8, h: 0.5,
      fontSize: 28, fontFace: F.header, color: P.textMuted.replace('#', ''),
      bold: true, align: 'left', valign: 'middle',
    });

    // Step label
    slide.addText(stage.label, {
      x: 1.4, y: bandY + 0.05, w: 3.0, h: actualH * 0.5,
      fontSize: 13, fontFace: F.body, color: bandColor, bold: true,
      align: 'left', valign: 'middle',
    });

    // Bar
    slide.addShape('roundRect', {
      x: barX, y: bandY, w: bandW, h: actualH,
      fill: { color: bandColor }, rectRadius: 0.08,
    });

    // Value on bar
    slide.addText(stage.value, {
      x: barX + 0.2, y: bandY + (actualH - 0.35) / 2, w: bandW - 0.4, h: 0.35,
      fontSize: 14, fontFace: F.header, color: 'FFFFFF', bold: true,
      align: 'right', valign: 'middle',
    });
  }
}

function renderPairedFunnel(pres, slideData) {
  const slide = pres.addSlide();
  const { palette: P, fonts: F } = META;
  const stages = slideData.stages;
  const n = stages.length;

  const titleY = 0.2;
  const funnelStartY = 1.0;
  const funnelHeight = 4.0;
  const bandH = funnelHeight / n;
  const maxLabelW = 3.2;
  const minLabelW = 1.6;
  const centerGap = 5.0;

  const startColor = P.accent.replace('#', '');
  const endColor = P.primary.replace('#', '');

  // Title
  slide.addText(slideData.title, {
    x: 0.3, y: titleY, w: 9.4, h: 0.45,
    fontSize: 24, fontFace: F.header, color: P.text.replace('#', ''),
    bold: true, align: 'center', valign: 'middle',
  });

  // Subtitle
  slide.addText(slideData.subtitle, {
    x: 0.3, y: titleY + 0.45, w: 9.4, h: 0.3,
    fontSize: 12, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center', valign: 'middle',
  });

  // Style indicator
  slide.addText(`Style: ${slideData.style.toUpperCase()}`, {
    x: 0.3, y: 5.2, w: 9.4, h: 0.25,
    fontSize: 10, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center',
  });

  // Funnel bands
  for (let i = 0; i < n; i++) {
    const stage = stages[i];
    const t = n > 1 ? i / (n - 1) : 0;
    const labelW = maxLabelW - (maxLabelW - minLabelW) * t;
    const valueW = labelW * 0.8;
    const bandY = funnelStartY + i * bandH;
    const actualH = bandH - 0.06;
    const bandColor = interpolateColor(startColor, endColor, t);
    const labelX = centerGap - labelW - 0.3;
    const valueX = centerGap + 0.3;

    // Left bar (label)
    slide.addShape('roundRect', {
      x: labelX, y: bandY, w: labelW, h: actualH,
      fill: { color: bandColor }, rectRadius: 0.08,
    });

    // Label text
    slide.addText(stage.label, {
      x: labelX + 0.15, y: bandY + (actualH - 0.35) / 2, w: labelW - 0.3, h: 0.35,
      fontSize: 11, fontFace: F.body, color: 'FFFFFF', bold: true,
      align: 'center', valign: 'middle',
    });

    // Center circle
    slide.addShape('ellipse', {
      x: centerGap - 0.22, y: bandY + (actualH - 0.44) / 2, w: 0.44, h: 0.44,
      fill: { color: bandColor },
    });

    // Circle number
    slide.addText(String(i + 1), {
      x: centerGap - 0.22, y: bandY + (actualH - 0.44) / 2, w: 0.44, h: 0.44,
      fontSize: 14, fontFace: F.header, color: 'FFFFFF', bold: true,
      align: 'center', valign: 'middle',
    });

    // Right bar (value)
    slide.addShape('roundRect', {
      x: valueX, y: bandY, w: valueW, h: actualH,
      fill: { color: bandColor }, rectRadius: 0.08,
    });

    // Value text
    slide.addText(stage.value, {
      x: valueX + 0.1, y: bandY + (actualH - 0.35) / 2, w: valueW - 0.2, h: 0.35,
      fontSize: 14, fontFace: F.header, color: 'FFFFFF', bold: true,
      align: 'center', valign: 'middle',
    });
  }
}

function renderSplitFunnel(pres, slideData) {
  const slide = pres.addSlide();
  const { palette: P, fonts: F } = META;
  const stages = slideData.stages;
  const n = stages.length;

  const titleY = 0.2;
  const funnelStartY = 1.0;
  const funnelHeight = 4.0;
  const bandH = funnelHeight / n;
  const maxW = 7.5;
  const minW = 3.5;
  const centerX = 5.0;

  const startColor = P.accent.replace('#', '');
  const endColor = P.primary.replace('#', '');

  // Title
  slide.addText(slideData.title, {
    x: 0.3, y: titleY, w: 9.4, h: 0.45,
    fontSize: 24, fontFace: F.header, color: P.text.replace('#', ''),
    bold: true, align: 'center', valign: 'middle',
  });

  // Subtitle
  slide.addText(slideData.subtitle, {
    x: 0.3, y: titleY + 0.45, w: 9.4, h: 0.3,
    fontSize: 12, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center', valign: 'middle',
  });

  // Style indicator
  slide.addText(`Style: ${slideData.style.toUpperCase()}`, {
    x: 0.3, y: 5.2, w: 9.4, h: 0.25,
    fontSize: 10, fontFace: F.body, color: P.textMuted.replace('#', ''),
    align: 'center',
  });

  // Funnel bands
  for (let i = 0; i < n; i++) {
    const stage = stages[i];
    const t = n > 1 ? i / (n - 1) : 0;
    const totalW = maxW - (maxW - minW) * t;
    const bandY = funnelStartY + i * bandH;
    const actualH = bandH - 0.06;
    const barX = centerX - totalW / 2;
    const bandColor = interpolateColor(startColor, endColor, t);
    const leftW = totalW * 0.4;
    const rightW = totalW * 0.6;
    const rightX = barX + leftW + 0.05;

    // Left portion (white with value)
    slide.addShape('roundRect', {
      x: barX, y: bandY, w: leftW, h: actualH,
      fill: { color: 'FFFFFF' }, rectRadius: 0.08,
      line: { color: bandColor, width: 1 },
    });

    // Value on left
    slide.addText(stage.value, {
      x: barX + 0.15, y: bandY + (actualH - 0.4) / 2, w: leftW - 0.3, h: 0.4,
      fontSize: 16, fontFace: F.header, color: bandColor, bold: true,
      align: 'center', valign: 'middle',
    });

    // Right portion (colored with label)
    slide.addShape('roundRect', {
      x: rightX, y: bandY, w: rightW, h: actualH,
      fill: { color: bandColor }, rectRadius: 0.08,
    });

    // Label on right
    slide.addText(stage.label, {
      x: rightX + 0.15, y: bandY + (actualH - 0.35) / 2, w: rightW - 0.3, h: 0.35,
      fontSize: 12, fontFace: F.body, color: 'FFFFFF', bold: true,
      align: 'center', valign: 'middle',
    });
  }
}

// Main function
async function main() {
  const pres = new pptxgenjs();
  pres.layout = 'LAYOUT_WIDE';
  pres.title = 'All 5 Funnel Styles';

  console.log('Generating 5 funnel styles...\n');

  // Render each style
  const renderers = {
    horizontal: renderHorizontalFunnel,
    trapezoid: renderTrapezoidFunnel,
    numbered: renderNumberedFunnel,
    paired: renderPairedFunnel,
    split: renderSplitFunnel,
  };

  for (const testData of FUNNEL_TESTS) {
    console.log(`Slide ${FUNNEL_TESTS.indexOf(testData) + 1}: ${testData.style.toUpperCase()}`);
    console.log(`  Title: "${testData.title}"`);
    console.log(`  Keywords that trigger this style:`);

    const keywords = {
      horizontal: ['sales', 'pipeline', 'revenue', 'leads', 'prospects', 'deals'],
      trapezoid: ['conversion', 'journey', 'drop-off', 'customer', 'user', 'visitor'],
      numbered: ['step', 'process', 'stage', 'workflow', 'phase', 'procedure'],
      paired: ['comparison', 'rate', 'percentage', 'metric', 'kpi', 'performance'],
      split: ['total', 'count', 'volume', 'growth', 'amount', 'quantity'],
    };
    console.log(`    ${keywords[testData.style].join(', ')}\n`);

    renderers[testData.style](pres, testData);
  }

  const outputPath = path.join(__dirname, 'all-funnel-styles.pptx');
  await pres.writeFile({ fileName: outputPath });
  console.log(`\nGenerated: ${outputPath}`);
  console.log('\nOpen this file to visually inspect all 5 funnel styles.');
}

main().catch(console.error);
