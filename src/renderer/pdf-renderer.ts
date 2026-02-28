/**
 * PDF Renderer for InfographAI
 *
 * Renders PresentationDefinition to PDF format using PDFKit.
 */

import PDFDocument from 'pdfkit';
import { createWriteStream } from 'fs';
import type { PresentationDefinition, SlideDefinition, SlideElement } from '../types/index.js';
import { getBackgroundColor } from '../types/slide.js';
import { SLIDE } from '../design-system/spacing.js';

// PDF dimensions (in points, 72 points = 1 inch)
// 16:9 aspect ratio at standard presentation size
const PDF_WIDTH = 720; // 10 inches
const PDF_HEIGHT = 405; // 5.625 inches

// Scale factor from slide units to PDF points
const SCALE_X = PDF_WIDTH / SLIDE.WIDTH;
const SCALE_Y = PDF_HEIGHT / SLIDE.HEIGHT;

interface RenderOptions {
  /** DPI for rasterization (default: 150) */
  dpi?: number;
  /** Include slide numbers */
  slideNumbers?: boolean;
  /** Quality setting */
  quality?: 'draft' | 'standard' | 'high';
}

/**
 * Render a presentation to PDF
 */
export async function renderPdf(
  presentation: PresentationDefinition,
  outputPath: string,
  options: RenderOptions = {}
): Promise<void> {
  return new Promise((resolve, reject) => {
    try {
      const doc = new PDFDocument({
        size: [PDF_WIDTH, PDF_HEIGHT],
        margin: 0,
        autoFirstPage: false,
        info: {
          Title: presentation.metadata.brand_tokens?.company_name || 'Presentation',
          Author: 'InfographAI',
          Creator: 'InfographAI PDF Renderer',
        },
      });

      const stream = createWriteStream(outputPath);
      doc.pipe(stream);

      // Render each slide
      for (let i = 0; i < presentation.slides.length; i++) {
        const slide = presentation.slides[i];
        renderSlide(doc, slide, presentation.metadata, i, options);
      }

      doc.end();

      stream.on('finish', () => resolve());
      stream.on('error', reject);
    } catch (error) {
      reject(error);
    }
  });
}

/**
 * Render a single slide
 */
function renderSlide(
  doc: PDFKit.PDFDocument,
  slide: SlideDefinition,
  metadata: PresentationDefinition['metadata'],
  slideIndex: number,
  options: RenderOptions
): void {
  // Add new page
  doc.addPage();

  // Draw background
  const bgColor = getBackgroundColor(slide.background) || metadata.palette.background;
  doc.rect(0, 0, PDF_WIDTH, PDF_HEIGHT).fill(`#${bgColor}`);

  // Render elements
  for (const element of slide.elements) {
    renderElement(doc, element, metadata);
  }

  // Add slide number if requested
  if (options.slideNumbers) {
    const textColor = isLightColor(bgColor) ? '#333333' : '#FFFFFF';
    doc
      .fontSize(10)
      .fillColor(textColor)
      .text(
        `${slideIndex + 1}`,
        PDF_WIDTH - 30,
        PDF_HEIGHT - 20,
        { width: 20, align: 'right' }
      );
  }
}

/**
 * Render a single element
 */
function renderElement(
  doc: PDFKit.PDFDocument,
  element: SlideElement,
  metadata: PresentationDefinition['metadata']
): void {
  const x = element.x * SCALE_X;
  const y = element.y * SCALE_Y;
  const w = element.w * SCALE_X;
  const h = element.h * SCALE_Y;

  switch (element.type) {
    case 'text':
      renderTextElement(doc, element, x, y, w, h, metadata);
      break;

    case 'shape':
      renderShapeElement(doc, element, x, y, w, h);
      break;

    case 'node':
      renderNodeElement(doc, element, x, y, w, h, metadata);
      break;

    case 'edge':
      renderEdgeElement(doc, element, metadata);
      break;

    case 'icon':
      renderIconElement(doc, element, x, y, w, h);
      break;

    case 'image':
      // Images require async loading, skip for now
      // Could be enhanced with pre-loaded image buffers
      doc.rect(x, y, w, h).fill('#CCCCCC');
      break;

    default:
      // Unknown element type, skip
      break;
  }
}

/**
 * Render text element
 */
function renderTextElement(
  doc: PDFKit.PDFDocument,
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  metadata: PresentationDefinition['metadata']
): void {
  if (element.type !== 'text') return;

  const content = element.content || '';
  const fontSize = (element.fontSize || 16) * Math.min(SCALE_X, SCALE_Y);
  const color = element.color || metadata.palette.textPrimary || '#000000';
  const align = element.align || 'left';
  const fontFamily = element.fontFamily || metadata.fonts.body;

  // Map font family to PDFKit built-in fonts
  const pdfFont = mapFontFamily(fontFamily, element.fontWeight === 'bold');

  doc
    .font(pdfFont)
    .fontSize(fontSize)
    .fillColor(color);

  // Handle alignment
  const alignMap: Record<string, 'left' | 'center' | 'right' | 'justify'> = {
    left: 'left',
    center: 'center',
    right: 'right',
    justify: 'justify',
  };

  doc.text(content, x, y, {
    width: w,
    height: h,
    align: alignMap[align] || 'left',
    lineGap: 2,
  });
}

/**
 * Render shape element
 */
function renderShapeElement(
  doc: PDFKit.PDFDocument,
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number
): void {
  if (element.type !== 'shape') return;

  const shapeType = element.shapeType || 'rectangle';
  const fillColor = element.fill || '#CCCCCC';
  const strokeColor = element.stroke;
  const strokeWidth = element.strokeWidth || 1;
  const cornerRadius = (element.cornerRadius || 0) * Math.min(SCALE_X, SCALE_Y);

  switch (shapeType) {
    case 'rectangle':
      if (cornerRadius > 0) {
        doc.roundedRect(x, y, w, h, cornerRadius);
      } else {
        doc.rect(x, y, w, h);
      }
      break;

    case 'ellipse':
    case 'circle':
      doc.ellipse(x + w / 2, y + h / 2, w / 2, h / 2);
      break;

    case 'triangle':
      doc
        .moveTo(x + w / 2, y)
        .lineTo(x + w, y + h)
        .lineTo(x, y + h)
        .closePath();
      break;

    case 'diamond':
      doc
        .moveTo(x + w / 2, y)
        .lineTo(x + w, y + h / 2)
        .lineTo(x + w / 2, y + h)
        .lineTo(x, y + h / 2)
        .closePath();
      break;

    case 'arrow':
      // Simple right-pointing arrow
      const arrowHead = w * 0.3;
      doc
        .moveTo(x, y + h * 0.3)
        .lineTo(x + w - arrowHead, y + h * 0.3)
        .lineTo(x + w - arrowHead, y)
        .lineTo(x + w, y + h / 2)
        .lineTo(x + w - arrowHead, y + h)
        .lineTo(x + w - arrowHead, y + h * 0.7)
        .lineTo(x, y + h * 0.7)
        .closePath();
      break;

    default:
      doc.rect(x, y, w, h);
  }

  // Fill and stroke
  if (fillColor && strokeColor) {
    doc.lineWidth(strokeWidth).fillAndStroke(fillColor, strokeColor);
  } else if (fillColor) {
    doc.fill(fillColor);
  } else if (strokeColor) {
    doc.lineWidth(strokeWidth).stroke(strokeColor);
  }
}

/**
 * Render node element (graph node)
 */
function renderNodeElement(
  doc: PDFKit.PDFDocument,
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number,
  metadata: PresentationDefinition['metadata']
): void {
  if (element.type !== 'node') return;

  const nodeStyle = element.nodeStyle || { shape: 'rectangle' };
  const fillColor = nodeStyle.fill || metadata.palette.primary;
  const strokeColor = nodeStyle.stroke || metadata.palette.secondary;
  const cornerRadius = (nodeStyle.cornerRadius || 4) * Math.min(SCALE_X, SCALE_Y);

  // Draw node shape
  switch (nodeStyle.shape) {
    case 'circle':
    case 'ellipse':
      doc.ellipse(x + w / 2, y + h / 2, w / 2, h / 2);
      break;

    case 'diamond':
      doc
        .moveTo(x + w / 2, y)
        .lineTo(x + w, y + h / 2)
        .lineTo(x + w / 2, y + h)
        .lineTo(x, y + h / 2)
        .closePath();
      break;

    default:
      if (cornerRadius > 0) {
        doc.roundedRect(x, y, w, h, cornerRadius);
      } else {
        doc.rect(x, y, w, h);
      }
  }

  doc.lineWidth(2).fillAndStroke(fillColor, strokeColor);

  // Draw node label
  if (element.label) {
    const textColor = isLightColor(fillColor) ? '#000000' : '#FFFFFF';
    const fontSize = Math.min(w, h) * 0.2;

    doc
      .font('Helvetica')
      .fontSize(fontSize)
      .fillColor(textColor)
      .text(element.label, x, y + h / 2 - fontSize / 2, {
        width: w,
        align: 'center',
      });
  }
}

/**
 * Render edge element (graph edge)
 */
function renderEdgeElement(
  doc: PDFKit.PDFDocument,
  element: SlideElement,
  metadata: PresentationDefinition['metadata']
): void {
  if (element.type !== 'edge') return;

  const edgeStyle = element.edgeStyle || {};
  const strokeColor = edgeStyle.stroke || metadata.palette.textMuted || '#666666';
  const strokeWidth = (edgeStyle.strokeWidth || 2) * Math.min(SCALE_X, SCALE_Y);
  const points = element.points || [];

  if (points.length < 2) return;

  doc.lineWidth(strokeWidth).strokeColor(strokeColor);

  // Handle dashed lines
  if (edgeStyle.dashArray) {
    const scaledDash = edgeStyle.dashArray.map(d => d * SCALE_X);
    doc.dash(scaledDash[0], { space: scaledDash[1] || scaledDash[0] });
  }

  // Draw path
  const scaledPoints = points.map(p => ({
    x: p.x * SCALE_X,
    y: p.y * SCALE_Y,
  }));

  doc.moveTo(scaledPoints[0].x, scaledPoints[0].y);

  for (let i = 1; i < scaledPoints.length; i++) {
    doc.lineTo(scaledPoints[i].x, scaledPoints[i].y);
  }

  doc.stroke();

  // Reset dash
  if (edgeStyle.dashArray) {
    doc.undash();
  }

  // Draw arrowhead if directed
  if (edgeStyle.arrowHead && scaledPoints.length >= 2) {
    const last = scaledPoints[scaledPoints.length - 1];
    const prev = scaledPoints[scaledPoints.length - 2];
    drawArrowHead(doc, prev, last, strokeColor, strokeWidth * 3);
  }
}

/**
 * Render icon element (placeholder)
 */
function renderIconElement(
  doc: PDFKit.PDFDocument,
  element: SlideElement,
  x: number,
  y: number,
  w: number,
  h: number
): void {
  if (element.type !== 'icon') return;

  // Draw a simple placeholder circle for icons
  const color = element.color || '#666666';
  const size = Math.min(w, h);

  doc
    .circle(x + w / 2, y + h / 2, size / 2)
    .fill(color);

  // Draw icon name initial
  if (element.iconName) {
    const initial = element.iconName.charAt(0).toUpperCase();
    doc
      .font('Helvetica-Bold')
      .fontSize(size * 0.5)
      .fillColor('#FFFFFF')
      .text(initial, x, y + h / 2 - size * 0.25, {
        width: w,
        align: 'center',
      });
  }
}

/**
 * Draw arrowhead at the end of a line
 */
function drawArrowHead(
  doc: PDFKit.PDFDocument,
  from: { x: number; y: number },
  to: { x: number; y: number },
  color: string,
  size: number
): void {
  const angle = Math.atan2(to.y - from.y, to.x - from.x);
  const arrowAngle = Math.PI / 6; // 30 degrees

  const x1 = to.x - size * Math.cos(angle - arrowAngle);
  const y1 = to.y - size * Math.sin(angle - arrowAngle);
  const x2 = to.x - size * Math.cos(angle + arrowAngle);
  const y2 = to.y - size * Math.sin(angle + arrowAngle);

  doc
    .moveTo(to.x, to.y)
    .lineTo(x1, y1)
    .lineTo(x2, y2)
    .closePath()
    .fill(color);
}

/**
 * Map font family to PDFKit built-in font
 */
function mapFontFamily(fontFamily: string, bold: boolean = false): string {
  const family = fontFamily.toLowerCase();

  if (family.includes('inter') || family.includes('sans')) {
    return bold ? 'Helvetica-Bold' : 'Helvetica';
  }

  if (family.includes('serif') || family.includes('merriweather')) {
    return bold ? 'Times-Bold' : 'Times-Roman';
  }

  if (family.includes('mono') || family.includes('code')) {
    return bold ? 'Courier-Bold' : 'Courier';
  }

  return bold ? 'Helvetica-Bold' : 'Helvetica';
}

/**
 * Check if a color is light (for contrast calculation)
 */
function isLightColor(color: string): boolean {
  // Parse hex color
  let hex = color.replace('#', '');
  if (hex.length === 3) {
    hex = hex.split('').map(c => c + c).join('');
  }

  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);

  // Calculate relative luminance
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;

  return luminance > 0.5;
}

export type { RenderOptions };
