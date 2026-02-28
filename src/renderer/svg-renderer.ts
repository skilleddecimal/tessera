/**
 * SVG Renderer for InfographAI
 *
 * Renders PresentationDefinition to SVG format.
 * Produces one SVG per slide, suitable for web display or further processing.
 */

import type { PresentationDefinition, SlideDefinition, SlideElement } from '../types/index.js';
import { getBackgroundColor } from '../types/slide.js';
import { SLIDE } from '../design-system/spacing.js';

// SVG dimensions (viewBox units matching slide inches * 100 for precision)
const SVG_SCALE = 100; // 1 inch = 100 units
const SVG_WIDTH = SLIDE.WIDTH * SVG_SCALE;
const SVG_HEIGHT = SLIDE.HEIGHT * SVG_SCALE;

export interface SvgRenderOptions {
  /** Include embedded styles */
  embedStyles?: boolean;
  /** Include slide numbers */
  slideNumbers?: boolean;
  /** Add responsive viewBox */
  responsive?: boolean;
  /** Custom CSS class prefix */
  classPrefix?: string;
  /** Include animation hints */
  animations?: boolean;
}

export interface SvgSlideOutput {
  index: number;
  svg: string;
  width: number;
  height: number;
}

export interface SvgPresentationOutput {
  slides: SvgSlideOutput[];
  stylesheet?: string;
}

/**
 * Render a presentation to SVG
 */
export function renderSvg(
  presentation: PresentationDefinition,
  options: SvgRenderOptions = {}
): SvgPresentationOutput {
  const slides: SvgSlideOutput[] = [];
  const classPrefix = options.classPrefix || 'ig';

  for (let i = 0; i < presentation.slides.length; i++) {
    const slide = presentation.slides[i];
    const svg = renderSlide(slide, presentation.metadata, i, options, classPrefix);

    slides.push({
      index: i,
      svg,
      width: SVG_WIDTH,
      height: SVG_HEIGHT,
    });
  }

  const stylesheet = options.embedStyles ? undefined : generateStylesheet(presentation.metadata, classPrefix);

  return { slides, stylesheet };
}

/**
 * Render a single slide to SVG
 */
export function renderSlideSvg(
  slide: SlideDefinition,
  metadata: PresentationDefinition['metadata'],
  options: SvgRenderOptions = {}
): string {
  return renderSlide(slide, metadata, slide.index, options, options.classPrefix || 'ig');
}

/**
 * Internal slide rendering
 */
function renderSlide(
  slide: SlideDefinition,
  metadata: PresentationDefinition['metadata'],
  slideIndex: number,
  options: SvgRenderOptions,
  classPrefix: string
): string {
  const bgColor = getBackgroundColor(slide.background) || metadata.palette.background;
  const responsive = options.responsive !== false;

  const parts: string[] = [];

  // SVG header
  parts.push(`<svg xmlns="http://www.w3.org/2000/svg"`);

  if (responsive) {
    parts.push(` viewBox="0 0 ${SVG_WIDTH} ${SVG_HEIGHT}"`);
    parts.push(` preserveAspectRatio="xMidYMid meet"`);
    parts.push(` class="${classPrefix}-slide"`);
  } else {
    parts.push(` width="${SVG_WIDTH}" height="${SVG_HEIGHT}"`);
  }

  parts.push(` role="img" aria-label="Slide ${slideIndex + 1}">`);

  // Embedded styles if requested
  if (options.embedStyles) {
    parts.push(generateEmbeddedStyles(metadata, classPrefix));
  }

  // Definitions for gradients, patterns, markers
  parts.push(generateDefs(metadata, classPrefix));

  // Background
  parts.push(`<rect x="0" y="0" width="${SVG_WIDTH}" height="${SVG_HEIGHT}" fill="${bgColor}" class="${classPrefix}-bg"/>`);

  // Render elements (sorted by z-order if available)
  const sortedElements = [...slide.elements].sort((a, b) => {
    const zIndexA = a.hierarchy?.depth ?? 0;
    const zIndexB = b.hierarchy?.depth ?? 0;
    return zIndexA - zIndexB;
  });

  for (const element of sortedElements) {
    const elementSvg = renderElement(element, metadata, classPrefix, options);
    if (elementSvg) {
      parts.push(elementSvg);
    }
  }

  // Slide number
  if (options.slideNumbers) {
    const textColor = isLightColor(bgColor) ? '#333333' : '#FFFFFF';
    parts.push(`<text x="${SVG_WIDTH - 30}" y="${SVG_HEIGHT - 15}" `);
    parts.push(`font-family="sans-serif" font-size="14" fill="${textColor}" text-anchor="end">`);
    parts.push(`${slideIndex + 1}</text>`);
  }

  parts.push('</svg>');

  return parts.join('\n');
}

/**
 * Generate SVG defs section
 */
function generateDefs(
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  const parts: string[] = ['<defs>'];

  // Arrow marker for edges
  parts.push(`
    <marker id="${classPrefix}-arrow" markerWidth="10" markerHeight="10"
            refX="9" refY="3" orient="auto" markerUnits="strokeWidth">
      <path d="M0,0 L0,6 L9,3 z" fill="${metadata.palette.textMuted || '#666666'}"/>
    </marker>
  `);

  // Arrow marker for critical paths
  parts.push(`
    <marker id="${classPrefix}-arrow-critical" markerWidth="10" markerHeight="10"
            refX="9" refY="3" orient="auto" markerUnits="strokeWidth">
      <path d="M0,0 L0,6 L9,3 z" fill="${metadata.palette.accent || '#FF6B6B'}"/>
    </marker>
  `);

  // Drop shadow filter
  parts.push(`
    <filter id="${classPrefix}-shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="2" dy="2" stdDeviation="3" flood-opacity="0.15"/>
    </filter>
  `);

  // Glow effect filter
  parts.push(`
    <filter id="${classPrefix}-glow" x="-50%" y="-50%" width="200%" height="200%">
      <feGaussianBlur stdDeviation="4" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  `);

  parts.push('</defs>');

  return parts.join('\n');
}

/**
 * Generate embedded styles
 */
function generateEmbeddedStyles(
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  return `
<style type="text/css">
  .${classPrefix}-slide { font-family: ${metadata.fonts?.body || 'Inter, sans-serif'}; }
  .${classPrefix}-title { font-family: ${metadata.fonts?.heading || 'Inter, sans-serif'}; font-weight: 700; }
  .${classPrefix}-text { fill: ${metadata.palette.textPrimary || '#1A1A2E'}; }
  .${classPrefix}-text-muted { fill: ${metadata.palette.textMuted || '#6B7280'}; }
  .${classPrefix}-node { transition: transform 0.2s ease; }
  .${classPrefix}-node:hover { transform: scale(1.02); }
  .${classPrefix}-edge { stroke-linecap: round; stroke-linejoin: round; }
</style>`;
}

/**
 * Generate external stylesheet
 */
function generateStylesheet(
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  return `
.${classPrefix}-slide { font-family: ${metadata.fonts?.body || 'Inter, sans-serif'}; }
.${classPrefix}-title { font-family: ${metadata.fonts?.heading || 'Inter, sans-serif'}; font-weight: 700; }
.${classPrefix}-text { fill: ${metadata.palette.textPrimary || '#1A1A2E'}; }
.${classPrefix}-text-muted { fill: ${metadata.palette.textMuted || '#6B7280'}; }
.${classPrefix}-node { transition: transform 0.2s ease; cursor: pointer; }
.${classPrefix}-node:hover { transform: scale(1.02); filter: brightness(1.05); }
.${classPrefix}-edge { stroke-linecap: round; stroke-linejoin: round; }
.${classPrefix}-bg { pointer-events: none; }
`;
}

/**
 * Render a single element to SVG
 */
function renderElement(
  element: SlideElement,
  metadata: PresentationDefinition['metadata'],
  classPrefix: string,
  options: SvgRenderOptions
): string | null {
  const x = element.x * SVG_SCALE;
  const y = element.y * SVG_SCALE;
  const w = element.w * SVG_SCALE;
  const h = element.h * SVG_SCALE;

  switch (element.type) {
    case 'text':
      return renderTextElement(element, x, y, w, h, metadata, classPrefix);

    case 'shape':
      return renderShapeElement(element, x, y, w, h, classPrefix);

    case 'node':
      return renderNodeElement(element, x, y, w, h, metadata, classPrefix);

    case 'edge':
      return renderEdgeElement(element, metadata, classPrefix);

    case 'icon':
      return renderIconElement(element, x, y, w, h, classPrefix);

    case 'image':
      return renderImageElement(element, x, y, w, h);

    case 'card':
      return renderCardElement(element, x, y, w, h, metadata, classPrefix);

    default:
      return null;
  }
}

/**
 * Render text element
 */
function renderTextElement(
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  if (element.type !== 'text') return '';

  const content = escapeXml(element.content || '');
  const fontSize = (element.fontSize || 16) * (SVG_SCALE / 72); // Convert points to SVG units
  const color = element.color || metadata.palette.textPrimary || '#000000';
  const align = element.align || 'left';
  const fontWeight = element.fontWeight === 'bold' ? 'bold' : 'normal';
  const fontFamily = element.fontFamily || metadata.fonts?.body || 'sans-serif';

  // Calculate text anchor based on alignment
  let textAnchor = 'start';
  let textX = x;
  if (align === 'center') {
    textAnchor = 'middle';
    textX = x + w / 2;
  } else if (align === 'right') {
    textAnchor = 'end';
    textX = x + w;
  }

  // Determine CSS class
  const role = element.semantic?.role;
  let cssClass = `${classPrefix}-text`;
  if (role === 'slide_title' || role === 'card_title') {
    cssClass = `${classPrefix}-title`;
  } else if (role === 'subtitle' || role === 'attribution') {
    cssClass = `${classPrefix}-text-muted`;
  }

  // Handle multi-line text
  const lines = content.split('\n');
  const lineHeight = fontSize * 1.3;

  if (lines.length === 1) {
    return `<text x="${textX}" y="${y + fontSize}" width="${w}" height="${h}"
      font-family="${fontFamily}" font-size="${fontSize}" font-weight="${fontWeight}"
      fill="${color}" text-anchor="${textAnchor}" class="${cssClass}"
      data-id="${element.id}">${content}</text>`;
  }

  // Multi-line text using tspan
  const parts: string[] = [];
  parts.push(`<text x="${textX}" y="${y + fontSize}" font-family="${fontFamily}" font-size="${fontSize}" font-weight="${fontWeight}" fill="${color}" text-anchor="${textAnchor}" class="${cssClass}" data-id="${element.id}">`);

  for (let i = 0; i < lines.length; i++) {
    if (i === 0) {
      parts.push(`<tspan>${escapeXml(lines[i])}</tspan>`);
    } else {
      parts.push(`<tspan x="${textX}" dy="${lineHeight}">${escapeXml(lines[i])}</tspan>`);
    }
  }

  parts.push('</text>');
  return parts.join('');
}

/**
 * Render shape element
 */
function renderShapeElement(
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  classPrefix: string
): string {
  if (element.type !== 'shape') return '';

  const shapeType = element.shapeType || 'rectangle';
  const fillColor = element.fill || '#CCCCCC';
  const strokeColor = element.stroke || 'none';
  const strokeWidth = (element.strokeWidth || 0) * SVG_SCALE;
  const cornerRadius = (element.cornerRadius || 0) * SVG_SCALE;
  const opacity = element.opacity ?? 1;

  const commonAttrs = `fill="${fillColor}" stroke="${strokeColor}" stroke-width="${strokeWidth}" opacity="${opacity}" data-id="${element.id}" class="${classPrefix}-shape"`;

  switch (shapeType) {
    case 'rectangle':
      if (cornerRadius > 0) {
        return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${cornerRadius}" ry="${cornerRadius}" ${commonAttrs}/>`;
      }
      return `<rect x="${x}" y="${y}" width="${w}" height="${h}" ${commonAttrs}/>`;

    case 'ellipse':
    case 'circle':
      return `<ellipse cx="${x + w / 2}" cy="${y + h / 2}" rx="${w / 2}" ry="${h / 2}" ${commonAttrs}/>`;

    case 'triangle':
      const triPoints = `${x + w / 2},${y} ${x + w},${y + h} ${x},${y + h}`;
      return `<polygon points="${triPoints}" ${commonAttrs}/>`;

    case 'diamond':
      const diaPoints = `${x + w / 2},${y} ${x + w},${y + h / 2} ${x + w / 2},${y + h} ${x},${y + h / 2}`;
      return `<polygon points="${diaPoints}" ${commonAttrs}/>`;

    case 'line':
      return `<line x1="${x}" y1="${y + h / 2}" x2="${x + w}" y2="${y + h / 2}" stroke="${strokeColor || fillColor}" stroke-width="${strokeWidth || 2}" data-id="${element.id}"/>`;

    default:
      return `<rect x="${x}" y="${y}" width="${w}" height="${h}" ${commonAttrs}/>`;
  }
}

/**
 * Render node element (graph node)
 */
function renderNodeElement(
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  if (element.type !== 'node') return '';

  const nodeStyle = element.nodeStyle || { shape: 'rectangle' };
  const fillColor = nodeStyle.fill || metadata.palette.primary || '#4F46E5';
  const strokeColor = nodeStyle.stroke || metadata.palette.secondary || '#312E81';
  const strokeWidth = (nodeStyle.strokeWidth || 2) * (SVG_SCALE / 72);
  const cornerRadius = (nodeStyle.cornerRadius || 4) * SVG_SCALE;
  const shadow = nodeStyle.shadow !== false;

  const parts: string[] = [];

  // Group for node
  parts.push(`<g class="${classPrefix}-node" data-id="${element.id}" data-node-id="${element.nodeId || ''}">`);

  // Shape
  const filter = shadow ? `filter="url(#${classPrefix}-shadow)"` : '';

  switch (nodeStyle.shape) {
    case 'circle':
    case 'ellipse':
      parts.push(`<ellipse cx="${x + w / 2}" cy="${y + h / 2}" rx="${w / 2}" ry="${h / 2}" fill="${fillColor}" stroke="${strokeColor}" stroke-width="${strokeWidth}" ${filter}/>`);
      break;

    case 'diamond':
      const diaPoints = `${x + w / 2},${y} ${x + w},${y + h / 2} ${x + w / 2},${y + h} ${x},${y + h / 2}`;
      parts.push(`<polygon points="${diaPoints}" fill="${fillColor}" stroke="${strokeColor}" stroke-width="${strokeWidth}" ${filter}/>`);
      break;

    case 'cylinder':
      // Database/cylinder shape
      const ellipseH = h * 0.15;
      parts.push(`<path d="M${x},${y + ellipseH} L${x},${y + h - ellipseH} A${w / 2},${ellipseH} 0 0,0 ${x + w},${y + h - ellipseH} L${x + w},${y + ellipseH} A${w / 2},${ellipseH} 0 0,0 ${x},${y + ellipseH} A${w / 2},${ellipseH} 0 0,0 ${x + w},${y + ellipseH}" fill="${fillColor}" stroke="${strokeColor}" stroke-width="${strokeWidth}" ${filter}/>`);
      break;

    case 'hexagon':
      const hx = w * 0.25;
      const hexPoints = `${x + hx},${y} ${x + w - hx},${y} ${x + w},${y + h / 2} ${x + w - hx},${y + h} ${x + hx},${y + h} ${x},${y + h / 2}`;
      parts.push(`<polygon points="${hexPoints}" fill="${fillColor}" stroke="${strokeColor}" stroke-width="${strokeWidth}" ${filter}/>`);
      break;

    default:
      // Rectangle with rounded corners
      parts.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${cornerRadius}" ry="${cornerRadius}" fill="${fillColor}" stroke="${strokeColor}" stroke-width="${strokeWidth}" ${filter}/>`);
  }

  // Label
  if (element.label) {
    const textColor = isLightColor(fillColor) ? '#000000' : '#FFFFFF';
    const fontSize = Math.min(w * 0.12, h * 0.25, 16 * (SVG_SCALE / 72));

    parts.push(`<text x="${x + w / 2}" y="${y + h / 2}" font-family="sans-serif" font-size="${fontSize}" fill="${textColor}" text-anchor="middle" dominant-baseline="middle">${escapeXml(element.label)}</text>`);
  }

  // Sublabel
  if (element.sublabel) {
    const textColor = isLightColor(fillColor) ? '#333333' : '#CCCCCC';
    const fontSize = Math.min(w * 0.08, h * 0.15, 12 * (SVG_SCALE / 72));

    parts.push(`<text x="${x + w / 2}" y="${y + h * 0.7}" font-family="sans-serif" font-size="${fontSize}" fill="${textColor}" text-anchor="middle">${escapeXml(element.sublabel)}</text>`);
  }

  parts.push('</g>');

  return parts.join('\n');
}

/**
 * Render edge element (graph edge)
 */
function renderEdgeElement(
  element: SlideElement,
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  if (element.type !== 'edge') return '';

  const edgeStyle = element.edgeStyle || {};
  const strokeColor = edgeStyle.stroke || metadata.palette.textMuted || '#666666';
  const strokeWidth = (edgeStyle.strokeWidth || 2) * (SVG_SCALE / 72);
  const points = element.points || [];
  const isCritical = edgeStyle.critical;

  if (points.length < 2) return '';

  const scaledPoints = points.map(p => ({
    x: p.x * SVG_SCALE,
    y: p.y * SVG_SCALE,
  }));

  // Build path
  let path = `M ${scaledPoints[0].x} ${scaledPoints[0].y}`;
  for (let i = 1; i < scaledPoints.length; i++) {
    path += ` L ${scaledPoints[i].x} ${scaledPoints[i].y}`;
  }

  // Dash pattern
  let dashArray = '';
  if (edgeStyle.dashArray) {
    dashArray = `stroke-dasharray="${edgeStyle.dashArray.map(d => d * SVG_SCALE).join(' ')}"`;
  } else if (edgeStyle.style === 'dashed') {
    dashArray = `stroke-dasharray="${6 * (SVG_SCALE / 72)} ${4 * (SVG_SCALE / 72)}"`;
  } else if (edgeStyle.style === 'dotted') {
    dashArray = `stroke-dasharray="${2 * (SVG_SCALE / 72)} ${3 * (SVG_SCALE / 72)}"`;
  }

  // Arrow marker
  const marker = edgeStyle.arrowHead ? `marker-end="url(#${classPrefix}-arrow${isCritical ? '-critical' : ''})"` : '';
  const color = isCritical ? (metadata.palette.accent || '#FF6B6B') : strokeColor;

  const parts: string[] = [];
  parts.push(`<path d="${path}" fill="none" stroke="${color}" stroke-width="${strokeWidth}" ${dashArray} ${marker} class="${classPrefix}-edge" data-id="${element.id}"/>`);

  // Edge label
  if (element.edgeLabel) {
    const midIndex = Math.floor(scaledPoints.length / 2);
    const midPoint = scaledPoints[midIndex];
    const fontSize = 10 * (SVG_SCALE / 72);

    parts.push(`<text x="${midPoint.x}" y="${midPoint.y - 5}" font-family="sans-serif" font-size="${fontSize}" fill="${strokeColor}" text-anchor="middle">${escapeXml(element.edgeLabel)}</text>`);
  }

  return parts.join('\n');
}

/**
 * Render icon element
 */
function renderIconElement(
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  classPrefix: string
): string {
  if (element.type !== 'icon') return '';

  const color = element.color || '#666666';
  const bgColor = element.bgColor;
  const size = Math.min(w, h);

  const parts: string[] = [];
  parts.push(`<g class="${classPrefix}-icon" data-id="${element.id}">`);

  // Background circle if specified
  if (bgColor) {
    parts.push(`<circle cx="${x + w / 2}" cy="${y + h / 2}" r="${size / 2}" fill="${bgColor}"/>`);
  }

  // Placeholder for icon (SVG icons would need to be embedded or referenced)
  // Using a simple circle with initial as fallback
  const iconName = element.iconName || '?';
  const initial = iconName.replace(/^(Fa|Md|Ai|Bi|Fi|Gi|Go|Gr|Hi|Im|Io|Ri|Si|Ti|Vs|Wi|Cg|Bs|Di|Fc|Lu|Tb)/, '').charAt(0).toUpperCase();

  parts.push(`<circle cx="${x + w / 2}" cy="${y + h / 2}" r="${size * 0.35}" fill="${bgColor ? 'none' : color}"/>`);
  parts.push(`<text x="${x + w / 2}" y="${y + h / 2}" font-family="sans-serif" font-size="${size * 0.4}" font-weight="bold" fill="${bgColor ? color : '#FFFFFF'}" text-anchor="middle" dominant-baseline="middle">${initial}</text>`);

  parts.push('</g>');

  return parts.join('\n');
}

/**
 * Render image element
 */
function renderImageElement(
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number
): string {
  if (element.type !== 'image') return '';

  const src = element.src || '';
  const cornerRadius = (element.cornerRadius || 0) * SVG_SCALE;

  // If src is a URL or base64, embed it
  if (src.startsWith('http') || src.startsWith('data:')) {
    if (cornerRadius > 0) {
      const clipId = `clip-${element.id}`;
      return `
        <defs>
          <clipPath id="${clipId}">
            <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${cornerRadius}" ry="${cornerRadius}"/>
          </clipPath>
        </defs>
        <image href="${src}" x="${x}" y="${y}" width="${w}" height="${h}" clip-path="url(#${clipId})" preserveAspectRatio="xMidYMid slice" data-id="${element.id}"/>
      `;
    }
    return `<image href="${src}" x="${x}" y="${y}" width="${w}" height="${h}" preserveAspectRatio="xMidYMid slice" data-id="${element.id}"/>`;
  }

  // Placeholder for local images
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#E5E7EB" rx="${cornerRadius}" ry="${cornerRadius}" data-id="${element.id}"/>
    <text x="${x + w / 2}" y="${y + h / 2}" font-family="sans-serif" font-size="14" fill="#9CA3AF" text-anchor="middle" dominant-baseline="middle">Image</text>`;
}

/**
 * Render card element
 */
function renderCardElement(
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  metadata: PresentationDefinition['metadata'],
  classPrefix: string
): string {
  if (element.type !== 'card') return '';

  const fillColor = element.fill || metadata.palette.cardBackground || '#FFFFFF';
  const accentColor = element.accentColor || metadata.palette.accent;
  const cornerRadius = (element.cornerRadius || 8) * (SVG_SCALE / 72);
  const shadow = element.shadow !== false;

  const parts: string[] = [];
  parts.push(`<g class="${classPrefix}-card" data-id="${element.id}">`);

  // Card background
  const filter = shadow ? `filter="url(#${classPrefix}-shadow)"` : '';
  parts.push(`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${cornerRadius}" ry="${cornerRadius}" fill="${fillColor}" ${filter}/>`);

  // Accent bar
  if (accentColor) {
    const barWidth = 4 * (SVG_SCALE / 72);
    parts.push(`<rect x="${x}" y="${y}" width="${barWidth}" height="${h}" rx="${cornerRadius}" ry="0" fill="${accentColor}"/>`);
  }

  // Title
  if (element.title) {
    const titleColor = element.titleColor || metadata.palette.textPrimary || '#1A1A2E';
    const fontSize = 14 * (SVG_SCALE / 72);
    const textX = x + (accentColor ? 20 : 12) * (SVG_SCALE / 72);
    parts.push(`<text x="${textX}" y="${y + 24 * (SVG_SCALE / 72)}" font-family="sans-serif" font-size="${fontSize}" font-weight="600" fill="${titleColor}">${escapeXml(element.title)}</text>`);
  }

  // Body
  if (element.body) {
    const bodyColor = element.bodyColor || metadata.palette.textMuted || '#6B7280';
    const fontSize = 12 * (SVG_SCALE / 72);
    const textX = x + (accentColor ? 20 : 12) * (SVG_SCALE / 72);
    parts.push(`<text x="${textX}" y="${y + 44 * (SVG_SCALE / 72)}" font-family="sans-serif" font-size="${fontSize}" fill="${bodyColor}">${escapeXml(element.body)}</text>`);
  }

  parts.push('</g>');

  return parts.join('\n');
}

/**
 * Escape XML special characters
 */
function escapeXml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * Check if a color is light
 */
function isLightColor(color: string): boolean {
  let hex = color.replace('#', '');
  if (hex.length === 3) {
    hex = hex.split('').map(c => c + c).join('');
  }

  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);

  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.5;
}

/**
 * Combine multiple SVG slides into a single SVG document
 */
export function combineSvgSlides(
  slides: SvgSlideOutput[],
  options: { vertical?: boolean; gap?: number } = {}
): string {
  const vertical = options.vertical !== false;
  const gap = (options.gap ?? 20) * SVG_SCALE;

  const totalWidth = vertical ? SVG_WIDTH : SVG_WIDTH * slides.length + gap * (slides.length - 1);
  const totalHeight = vertical ? SVG_HEIGHT * slides.length + gap * (slides.length - 1) : SVG_HEIGHT;

  const parts: string[] = [];
  parts.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalWidth} ${totalHeight}">`);

  for (let i = 0; i < slides.length; i++) {
    const offsetX = vertical ? 0 : i * (SVG_WIDTH + gap);
    const offsetY = vertical ? i * (SVG_HEIGHT + gap) : 0;

    // Extract inner content from slide SVG (remove outer svg tags)
    const innerContent = slides[i].svg
      .replace(/<svg[^>]*>/, `<g transform="translate(${offsetX}, ${offsetY})">`)
      .replace(/<\/svg>/, '</g>');

    parts.push(innerContent);
  }

  parts.push('</svg>');

  return parts.join('\n');
}
