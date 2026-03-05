// pptxgenjs uses UMD with namespace pattern - use createRequire for ES module compatibility
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
// eslint-disable-next-line @typescript-eslint/no-require-imports
const PptxGenJS = require('pptxgenjs') as typeof import('pptxgenjs').default;

import type {
  PresentationDefinition,
  SlideElement,
  PresentationMetadata,
  ShapeProps as ElementShapeProps,
  TextProps as ElementTextProps,
  ImageProps,
  CardProps,
  StatNumberProps,
  IconCircleProps,
  ConnectorProps,
  TagPillProps,
  NodeProps,
  EdgeProps,
  GroupBoxProps,
  ChartProps,
  ChartSeries,
  ScatterSeries,
} from '../types/index.js';
import type { LearnedShapeProps } from '../composer/templates/learned/learned-style-types.js';
import {
  scaleSvgPath,
  generateShapeSvg,
  svgToDataUrl,
} from '../composer/templates/learned/shape-selector.js';
import { getIcon } from './icon-library.js';
import { TYPE_SCALE } from '../design-system/typography.js';
import { BORDER_RADIUS, SHADOW_PRESETS, type ShadowPreset } from '../design-system/brand-tokens.js';

// Type aliases inferred from pptxgenjs
// Using 'any' for pptxgenjs-specific types due to UMD namespace complexity
type Slide = ReturnType<InstanceType<typeof PptxGenJS>['addSlide']>;

// pptxgenjs types - using any due to UMD namespace issues
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type ShapeProps = any;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type TextPropsOptions = any;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type PptxShapeType = any;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type ShadowProps = any;

// Dash type literals for pptxgenjs
type DashType = 'solid' | 'dash' | 'sysDot' | 'dashDot' | 'lgDash' | 'lgDashDot' | 'lgDashDotDot' | 'sysDash';

/**
 * Error thrown when rendering fails.
 */
export class RenderError extends Error {
  constructor(message: string, public readonly cause?: Error) {
    super(message);
    this.name = 'RenderError';
  }
}

// Shape name mapping to pptxgenjs shape types (179 shapes supported)
const SHAPE_MAP: Record<string, string> = {
  // Basic shapes
  RECTANGLE: 'rect',
  ROUNDED_RECTANGLE: 'roundRect',
  OVAL: 'ellipse',
  LINE: 'line',
  TRIANGLE: 'triangle',
  DIAMOND: 'diamond',
  ARC: 'arc',
  CHEVRON: 'chevron',

  // Flowchart shapes
  FLOWCHART_PROCESS: 'flowChartProcess',
  FLOWCHART_DECISION: 'flowChartDecision',
  FLOWCHART_TERMINATOR: 'flowChartTerminator',
  FLOWCHART_IO: 'flowChartInputOutput',
  FLOWCHART_DOCUMENT: 'flowChartDocument',
  FLOWCHART_MULTIDOC: 'flowChartMultidocument',
  FLOWCHART_CONNECTOR: 'flowChartConnector',
  FLOWCHART_DELAY: 'flowChartDelay',
  FLOWCHART_PREDEFINED: 'flowChartPredefinedProcess',
  FLOWCHART_MANUAL_INPUT: 'flowChartManualInput',
  FLOWCHART_PREPARATION: 'flowChartPreparation',
  FLOWCHART_DISPLAY: 'flowChartDisplay',
  FLOWCHART_SORT: 'flowChartSort',
  FLOWCHART_COLLATE: 'flowChartCollate',
  FLOWCHART_OFFPAGE: 'flowChartOffpageConnector',
  FLOWCHART_OR: 'flowChartOr',
  FLOWCHART_SUMMING: 'flowChartSummingJunction',

  // Callout / Annotation shapes
  CALLOUT_RECT: 'wedgeRectCallout',
  CALLOUT_ROUND_RECT: 'wedgeRoundRectCallout',
  CALLOUT_OVAL: 'wedgeEllipseCallout',
  CALLOUT_CLOUD: 'cloudCallout',
  CALLOUT_1: 'callout1',
  CALLOUT_2: 'callout2',
  CALLOUT_3: 'callout3',
  BORDER_CALLOUT_1: 'borderCallout1',

  // Arrows (directional/flow)
  ARROW_RIGHT: 'rightArrow',
  ARROW_LEFT: 'leftArrow',
  ARROW_UP: 'upArrow',
  ARROW_DOWN: 'downArrow',
  BENT_ARROW: 'bentArrow',
  BENT_UP_ARROW: 'bentUpArrow',
  U_TURN_ARROW: 'uturnArrow',
  SWOOSH_ARROW: 'swooshArrow',
  LEFT_RIGHT_ARROW: 'leftRightArrow',
  UP_DOWN_ARROW: 'upDownArrow',
  QUAD_ARROW: 'quadArrow',
  LEFT_UP_ARROW: 'leftUpArrow',
  LEFT_RIGHT_UP_ARROW: 'leftRightUpArrow',
  LEFT_CIRCULAR_ARROW: 'leftCircularArrow',
  LEFT_RIGHT_CIRCULAR: 'leftRightCircularArrow',
  CURVED_LEFT_ARROW: 'curvedLeftArrow',
  CURVED_UP_ARROW: 'curvedUpArrow',
  CURVED_RIGHT_ARROW: 'curvedRightArrow',
  CURVED_DOWN_ARROW: 'curvedDownArrow',
  NOTCHED_RIGHT_ARROW: 'notchedRightArrow',
  STRIPED_RIGHT_ARROW: 'stripedRightArrow',
  BLOCK_ARC: 'blockArc',
  CIRCULAR_ARROW: 'circularArrow',
  HOME_PLATE: 'homePlate',

  // Stars / Badges / Emphasis
  STAR_4: 'star4',
  STAR_5: 'star5',
  STAR_6: 'star6',
  STAR_8: 'star8',
  STAR_12: 'star12',
  STAR_16: 'star16',
  STAR_24: 'star24',
  STAR_32: 'star32',
  SEAL_1: 'irregularSeal1',
  SEAL_2: 'irregularSeal2',

  // Decorative / Visual polish
  CLOUD: 'cloud',
  HEART: 'heart',
  MOON: 'moon',
  SUN: 'sun',
  LIGHTNING: 'lightningBolt',
  TEARDROP: 'teardrop',
  FRAME: 'frame',
  FUNNEL: 'funnel',
  PIE: 'pie',
  PIE_WEDGE: 'pieWedge',
  WAVE: 'wave',
  DOUBLE_WAVE: 'doubleWave',
  SMILEY: 'smileyFace',
  NO_SMOKING: 'noSmoking',
  DONUT: 'donut',
  CAN: 'can',
  CUBE: 'cube',
  BEVEL: 'bevel',

  // Brackets / Braces (grouping/annotation)
  BRACE_PAIR: 'bracePair',
  BRACKET_PAIR: 'bracketPair',
  LEFT_BRACE: 'leftBrace',
  RIGHT_BRACE: 'rightBrace',
  LEFT_BRACKET: 'leftBracket',
  RIGHT_BRACKET: 'rightBracket',

  // Tabs / Connectors
  PLAQUE: 'plaque',
  PLAQUE_TABS: 'plaqueTabs',
  CORNER_TABS: 'cornerTabs',
  SQUARE_TABS: 'squareTabs',

  // Math symbols
  MATH_PLUS: 'mathPlus',
  MATH_MINUS: 'mathMinus',
  MATH_MULTIPLY: 'mathMultiply',
  MATH_DIVIDE: 'mathDivide',
  MATH_EQUAL: 'mathEqual',
  MATH_NOT_EQUAL: 'mathNotEqual',
  PLUS: 'plus',
  CROSS: 'cross',

  // Gears / Mechanical
  GEAR_6: 'gear6',
  GEAR_9: 'gear9',

  // Rounded rect variants
  ROUND_2_DIAG: 'round2DiagRect',
  ROUND_2_SAME: 'round2SameRect',
  SNIP_2_DIAG: 'snip2DiagRect',
  SNIP_2_SAME: 'snip2SameRect',
  SNIP_ROUND_RECT: 'snipRoundRect',

  // Polygons
  PENTAGON: 'pentagon',
  HEXAGON: 'hexagon',
  HEPTAGON: 'heptagon',
  OCTAGON: 'octagon',
  DECAGON: 'decagon',
  DODECAGON: 'dodecagon',
  RT_TRIANGLE: 'rtTriangle',
  PARALLELOGRAM: 'parallelogram',
  TRAPEZOID: 'trapezoid',
  NON_ISO_TRAPEZOID: 'nonIsoscelesTrapezoid',

  // Ribbons / Scrolls
  RIBBON: 'ribbon',
  RIBBON_2: 'ribbon2',
  ELLIPSE_RIBBON: 'ellipseRibbon',
  ELLIPSE_RIBBON_2: 'ellipseRibbon2',
  HORIZONTAL_SCROLL: 'horizontalScroll',
  VERTICAL_SCROLL: 'verticalScroll',

  // Misc
  CORNER: 'corner',
  HALF_FRAME: 'halfFrame',
  DIAG_STRIPE: 'diagStripe',
  CHORD: 'chord',
  FOLDER_CORNER: 'folderCorner',
  L_SHAPE: 'lShape',
  SNIP_1_RECT: 'snip1Rect',
  SNIP_2_RECT: 'snip2Rect',
  ROUND_1_RECT: 'round1Rect',
  ROUND_2_RECT: 'round2Rect',
};

// Dash type mapping
const DASH_MAP: Record<string, string> = {
  solid: 'solid',
  dashed: 'dash',
  dotted: 'sysDot',
};

/**
 * Build pptxgenjs shadow options from a ShadowPreset.
 * Returns undefined if no shadow should be applied.
 */
function buildShadowOptions(preset: ShadowPreset | null | undefined): ShadowProps | undefined {
  if (!preset) return undefined;

  return {
    type: 'outer',
    blur: preset.blur,
    offset: preset.offset,
    angle: 45, // Standard down-right shadow angle
    opacity: preset.opacity,
    color: '000000', // Black shadow
  };
}

/**
 * Render a presentation to a PPTX file.
 *
 * @param definition - Complete presentation definition
 * @param outputPath - Path for output file
 */
export async function renderPptx(
  definition: PresentationDefinition,
  outputPath: string
): Promise<void> {
  const pres = new PptxGenJS();

  // Set presentation properties
  pres.layout = 'LAYOUT_16x9';
  pres.title = definition.metadata.title;
  pres.author = 'InfographAI';
  pres.company = 'Generated by InfographAI';

  // Render each slide
  for (const slideDef of definition.slides) {
    const slide = pres.addSlide();

    // Set background - supports solid color or gradient
    if (typeof slideDef.background === 'string') {
      // Simple color string
      slide.background = { color: slideDef.background };
    } else if (slideDef.background.type === 'gradient' && slideDef.background.gradient) {
      // Gradient background using SVG data URL (pptxgenjs doesn't support native gradients)
      const g = slideDef.background.gradient;

      // Calculate gradient direction for SVG
      let x1 = '0%', y1 = '0%', x2 = '100%', y2 = '100%';
      const dir = g.direction || 'diagonal';
      switch (dir) {
        case 'down':
          x1 = '0%'; y1 = '0%'; x2 = '0%'; y2 = '100%';
          break;
        case 'up':
          x1 = '0%'; y1 = '100%'; x2 = '0%'; y2 = '0%';
          break;
        case 'right':
          x1 = '0%'; y1 = '0%'; x2 = '100%'; y2 = '0%';
          break;
        case 'left':
          x1 = '100%'; y1 = '0%'; x2 = '0%'; y2 = '0%';
          break;
        case 'diagonal':
        default:
          x1 = '0%'; y1 = '0%'; x2 = '100%'; y2 = '100%';
          break;
      }

      // Build gradient stops
      const stops = g.stops.map(s =>
        `<stop offset="${s.position}%" stop-color="#${s.color}"/>`
      ).join('');

      // Create SVG with gradient - 1920x1080 for 16:9
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
        <defs>
          <linearGradient id="bg" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}">
            ${stops}
          </linearGradient>
        </defs>
        <rect width="1920" height="1080" fill="url(#bg)"/>
      </svg>`;

      // Convert to base64 data URL
      const base64 = Buffer.from(svg).toString('base64');
      const dataUrl = `data:image/svg+xml;base64,${base64}`;

      // Set gradient as background image
      slide.background = { data: dataUrl };
    } else {
      // Fallback to solid color
      slide.background = { color: slideDef.background.color || '000000' };
    }

    // Render all elements
    for (const element of slideDef.elements) {
      try {
        await renderElement(slide, element, definition.metadata);
      } catch (error) {
        console.warn(`Failed to render element ${element.id}:`, error);
        // Continue with other elements
      }
    }
  }

  // Write file
  try {
    await pres.writeFile({ fileName: outputPath });
  } catch (error) {
    throw new RenderError(
      `Failed to write PPTX file: ${outputPath}`,
      error instanceof Error ? error : undefined
    );
  }
}

/**
 * Render a single element to the slide.
 */
async function renderElement(
  slide: Slide,
  el: SlideElement,
  meta: PresentationMetadata
): Promise<void> {
  switch (el.type) {
    case 'shape':
      renderShape(slide, el, el.props as ElementShapeProps);
      break;
    case 'text':
      renderText(slide, el, el.props as ElementTextProps);
      break;
    case 'card':
      renderCard(slide, el, el.props as CardProps, meta);
      break;
    case 'stat_number':
      renderStatNumber(slide, el, el.props as StatNumberProps, meta);
      break;
    case 'icon_circle':
      await renderIconCircle(slide, el, el.props as IconCircleProps);
      break;
    case 'connector':
      renderConnector(slide, el, el.props as ConnectorProps);
      break;
    case 'tag_pill':
      renderTagPill(slide, el, el.props as TagPillProps, meta);
      break;
    case 'node':
      await renderNode(slide, el, el.props as NodeProps, meta);
      break;
    case 'edge':
      renderEdge(slide, el, el.props as EdgeProps, meta);
      break;
    case 'group_box':
      renderGroupBox(slide, el, el.props as GroupBoxProps);
      break;
    case 'image':
      await renderImage(slide, el, el.props as ImageProps);
      break;
    case 'chart':
      renderChart(slide, el, el.props as ChartProps);
      break;
    case 'learned_shape':
      await renderLearnedShape(slide, el, el.props as LearnedShapeProps);
      break;
    default:
      console.warn(`Unknown element type: ${el.type}`);
  }
}

/**
 * Render a shape element.
 */
function renderShape(
  slide: Slide,
  el: SlideElement,
  props: ElementShapeProps
): void {
  // Skip fully transparent elements (used by visual polish to hide replaced elements)
  if (props.opacity === 0 || el.opacity === 0) {
    return;
  }

  const shapeType = SHAPE_MAP[props.shape] || 'rect';

  // Build options object
  const options: ShapeProps = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
  };

  // Fill color with optional transparency
  if (props.fill || (props.opacity !== undefined && props.opacity < 1)) {
    const fillColor = props.fill || 'FFFFFF';
    const transparency = (props.opacity !== undefined && props.opacity < 1)
      ? Math.round((1 - props.opacity) * 100)
      : undefined;

    // Check if this element has gradient data (from subtheme gradient config)
    const gradientData = (props as any).gradient;
    if (gradientData && gradientData.stops) {
      // Use native pptxgenjs gradient fill instead of rectangle stacking
      options.fill = {
        type: 'gradient',
        stops: gradientData.stops.map((s: any) => ({
          position: s.position,
          color: s.color,
        })),
        direction: gradientData.direction || 'down',
      };
    } else {
      options.fill = {
        color: fillColor,
        ...(transparency !== undefined && { transparency }),
      };
    }
  }

  // Border radius for rounded rectangles
  if (props.rectRadius && shapeType === 'roundRect') {
    // pptxgenjs uses points for rectRadius
    options.rectRadius = props.rectRadius * 72; // inches to points
  }

  // Line/border
  if (props.line) {
    options.line = {
      color: props.line.color,
      width: props.line.width,
      dashType: props.line.dashType ? (DASH_MAP[props.line.dashType] as DashType) : undefined,
    };
  }

  // Rotation
  if (props.rotation) {
    options.rotate = props.rotation;
  }

  // Native shadow (applied by visual-polish or subtheme system)
  if (props.shadow) {
    options.shadow = {
      type: props.shadow.type || 'outer',
      blur: props.shadow.blur || 4,
      offset: props.shadow.offset || 2,
      angle: props.shadow.angle || 270,
      opacity: props.shadow.opacity || 0.1,
      color: props.shadow.color || '000000',
    };
  }

  slide.addShape(shapeType as PptxShapeType, options);
}

/**
 * Render a learned shape element.
 *
 * Learned shapes can be rendered as:
 * 1. Built-in shapes (via SHAPE_MAP)
 * 2. SVG paths (rendered as images)
 * 3. Composite shapes (multiple shapes combined)
 */
async function renderLearnedShape(
  slide: Slide,
  el: SlideElement,
  props: LearnedShapeProps
): Promise<void> {
  const { component, style, fillColor } = props;

  // Method 1: Built-in shape via autoShapeType
  if (component.autoShapeType && SHAPE_MAP[component.autoShapeType]) {
    const shapeType = SHAPE_MAP[component.autoShapeType];

    const options: ShapeProps = {
      x: el.x,
      y: el.y,
      w: el.w,
      h: el.h,
    };

    // Apply fill color
    if (fillColor) {
      options.fill = { color: fillColor.replace('#', '') };
    } else if (component.fillColor) {
      options.fill = { color: component.fillColor.replace('#', '') };
    }

    // Apply gradient if defined
    if (component.gradientStops && component.gradientStops.length > 1) {
      const stops = component.gradientStops;
      options.fill = {
        type: 'solid',
        color: stops[0].color.replace('#', ''),
      };
      // Note: pptxgenjs gradient support is limited, using first color
    }

    // Apply stroke if defined
    if (component.strokeColor) {
      options.line = {
        color: component.strokeColor.replace('#', ''),
        width: component.strokeWidth || 1,
      };
    }

    // Apply opacity
    if (component.opacity !== undefined && component.opacity < 1) {
      options.fill = {
        ...options.fill,
        transparency: Math.round((1 - component.opacity) * 100),
      };
    }

    slide.addShape(shapeType as PptxShapeType, options);
    return;
  }

  // Method 2: SVG path rendering (as image)
  if (component.svgPath || (el.props as any).svgPath) {
    const svgPath = component.svgPath || (el.props as any).svgPath;
    const fill = fillColor || component.fillColor || 'CCCCCC';
    const stroke = component.strokeColor;
    const strokeWidth = component.strokeWidth;

    // Generate SVG element
    const svgString = generateShapeSvg(
      svgPath,
      el.w,
      el.h,
      fill.replace('#', ''),
      stroke?.replace('#', ''),
      strokeWidth
    );

    // Convert to data URL
    const dataUrl = svgToDataUrl(svgString);

    // Add as image
    slide.addImage({
      data: dataUrl,
      x: el.x,
      y: el.y,
      w: el.w,
      h: el.h,
    });
    return;
  }

  // Method 3: Fallback to rounded rectangle
  const fallbackOptions: ShapeProps = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fill: { color: (fillColor || component.fillColor || 'CCCCCC').replace('#', '') },
    rectRadius: 0.06 * 72, // Convert to points
  };

  if (component.strokeColor) {
    fallbackOptions.line = {
      color: component.strokeColor.replace('#', ''),
      width: component.strokeWidth || 1,
    };
  }

  slide.addShape(SHAPE_MAP['ROUNDED_RECTANGLE'] as PptxShapeType, fallbackOptions);
}

/**
 * Render a text element.
 */
function renderText(
  slide: Slide,
  el: SlideElement,
  props: ElementTextProps
): void {
  // Skip rendering if content is empty/undefined (prevents repair errors)
  const content = props.content ?? '';
  if (!content.trim()) {
    return;
  }

  // Validate dimensions are positive
  if (el.w <= 0 || el.h <= 0) {
    console.warn(`Skipping text element ${el.id}: invalid dimensions (${el.w}x${el.h})`);
    return;
  }

  const options: TextPropsOptions = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fontSize: props.fontSize || 12,
    fontFace: props.fontFace || 'Calibri',
    color: props.color || '000000',
    bold: props.bold,
    italic: props.italic,
    align: props.align || 'left',
    valign: props.valign || 'top',
    margin: 0, // We handle positioning via x/y
  };

  if (props.lineSpacingMultiple) {
    options.lineSpacingMultiple = props.lineSpacingMultiple;
  }

  if (props.charSpacing) {
    options.charSpacing = props.charSpacing;
  }

  slide.addText(content, options);
}

/**
 * Render an image element.
 */
async function renderImage(
  slide: Slide,
  el: SlideElement,
  props: ImageProps
): Promise<void> {
  // Validate source
  if (!props.src) {
    console.warn(`Skipping image element ${el.id}: no source provided`);
    return;
  }

  // Validate dimensions
  if (el.w <= 0 || el.h <= 0) {
    console.warn(`Skipping image element ${el.id}: invalid dimensions (${el.w}x${el.h})`);
    return;
  }

  // Determine if source is URL, file path, or base64
  const isBase64 = props.src.startsWith('data:');
  const isUrl = props.src.startsWith('http://') || props.src.startsWith('https://');

  // Build image options
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const imageOptions: any = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
  };

  // Set the appropriate source property
  if (isBase64) {
    imageOptions.data = props.src;
  } else if (isUrl) {
    // For URLs, pptxgenjs requires fetching the image
    // We'll use the path option which works for both local files and URLs
    imageOptions.path = props.src;
  } else {
    // Local file path
    imageOptions.path = props.src;
  }

  // Sizing mode
  if (props.sizing) {
    // pptxgenjs uses 'contain', 'cover', or 'crop' via sizing property
    imageOptions.sizing = {
      type: props.sizing,
      w: el.w,
      h: el.h,
    };
  }

  // Border radius (rounding)
  if (props.rounding && props.rounding > 0) {
    imageOptions.rounding = true;
  }

  // Alt text for accessibility
  if (props.altText) {
    imageOptions.altText = props.altText;
  }

  try {
    slide.addImage(imageOptions);
  } catch (error) {
    console.warn(`Failed to render image element ${el.id}:`, error);
  }
}

/**
 * Render a card element (compound).
 */
function renderCard(
  slide: Slide,
  el: SlideElement,
  props: CardProps,
  meta: PresentationMetadata
): void {
  // Skip fully transparent elements (used by visual polish to hide replaced elements)
  if (el.opacity === 0) {
    return;
  }

  // Prefer subtheme card radius, then element-level, then legacy brand token fallback
  const subthemeId = meta.brand_tokens?.subtheme;
  let subthemeRef: import('../design-system/subthemes/types.js').Subtheme | undefined;
  if (subthemeId) {
    try {
      const { getSubtheme } = require('../design-system/subthemes/index.js');
      subthemeRef = getSubtheme(subthemeId);
    } catch { /* fallback to legacy */ }
  }

  const radius = props.rectRadius
    || (subthemeRef?.cards.radius)
    || BORDER_RADIUS[meta.brand_tokens?.border_radius || 'soft'];

  // Prefer subtheme shadow config over legacy brand-token presets
  let shadow: ShadowProps | undefined;
  if (subthemeRef?.shadows.E2) {
    const s = subthemeRef.shadows.E2;
    shadow = {
      type: 'outer',
      blur: s.blur,
      offset: s.offset,
      angle: 270,
      opacity: s.opacity,
      color: s.color || '000000',
    };
  } else {
    const shadowStyle = meta.brand_tokens?.shadow_style || 'subtle';
    const shadowPreset = SHADOW_PRESETS[shadowStyle];
    shadow = buildShadowOptions(shadowPreset);
  }

  // Background shape with shadow
  slide.addShape('roundRect', {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fill: { color: props.fill || 'FFFFFF' },
    rectRadius: radius * 72,
    shadow,
  });

  // Accent bar (left side)
  if (props.accentColor) {
    slide.addShape('rect', {
      x: el.x,
      y: el.y,
      w: 0.05,
      h: el.h,
      fill: { color: props.accentColor },
    });
  }

  // Title text - validate before rendering
  const titleY = el.y + 0.15;
  const titleH = 0.35;
  const title = props.title ?? '';
  const titleW = Math.max(0.1, el.w - 0.25);

  if (title.trim()) {
    slide.addText(title, {
      x: el.x + 0.15,
      y: titleY,
      w: titleW,
      h: titleH,
      fontSize: TYPE_SCALE.body,
      fontFace: meta.fonts.body,
      color: props.titleColor || meta.palette.text || '333333',
      bold: true,
      align: 'left',
      valign: 'top',
      margin: 0,
    });
  }

  // Body text - validate dimensions and content
  const body = props.body ?? '';
  const bodyH = Math.max(0.1, el.h - titleH - 0.25);

  if (body.trim() && bodyH > 0) {
    slide.addText(body, {
      x: el.x + 0.15,
      y: titleY + titleH,
      w: titleW,
      h: bodyH,
      fontSize: TYPE_SCALE.body_small,
      fontFace: meta.fonts.body,
      color: props.bodyColor || meta.palette.textMuted || '666666',
      align: 'left',
      valign: 'top',
      margin: 0,
    });
  }
}

/**
 * Render a stat number element (compound).
 */
function renderStatNumber(
  slide: Slide,
  el: SlideElement,
  props: StatNumberProps,
  meta: PresentationMetadata
): void {
  const valueSize = props.valueSize || TYPE_SCALE.stat_large;
  const labelSize = props.labelSize || TYPE_SCALE.label;
  const valueH = el.h * 0.6;
  const labelH = el.h * 0.4;

  // Validate content
  const value = props.value ?? '';
  const label = props.label ?? '';

  // Large value
  if (value.trim()) {
    slide.addText(value, {
      x: el.x,
      y: el.y,
      w: el.w,
      h: valueH,
      fontSize: valueSize,
      fontFace: meta.fonts.header,
      color: props.valueColor || '333333',
      bold: true,
      align: 'center',
      valign: 'bottom',
      margin: 0,
    });
  }

  // Label below
  if (label.trim()) {
    slide.addText(label, {
      x: el.x,
      y: el.y + valueH,
      w: el.w,
      h: labelH,
      fontSize: labelSize,
      fontFace: meta.fonts.body,
      color: props.labelColor || '666666',
      align: 'center',
      valign: 'top',
      margin: 0,
    });
  }
}

/**
 * Render an icon circle element (compound).
 */
async function renderIconCircle(
  slide: Slide,
  el: SlideElement,
  props: IconCircleProps
): Promise<void> {
  // Try to get icon first - only render if we have valid content
  const iconSize = el.w * 0.6;
  const iconOffset = (el.w - iconSize) / 2;
  let iconData: string | null = null;

  try {
    iconData = await getIcon(props.icon, props.iconColor, 128);
  } catch (error) {
    console.warn(`Failed to render icon ${props.icon}:`, error);
  }

  // Background circle
  slide.addShape('ellipse', {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fill: { color: props.bgColor || 'CCCCCC' },
  });

  if (iconData) {
    // Icon image (centered, 60% of circle size)
    slide.addImage({
      data: iconData,
      x: el.x + iconOffset,
      y: el.y + iconOffset,
      w: iconSize,
      h: iconSize,
    });
  } else {
    // Fallback: render a simple "?" character as placeholder
    slide.addText('?', {
      x: el.x,
      y: el.y,
      w: el.w,
      h: el.h,
      fontSize: Math.round(el.w * 72 * 0.5), // 50% of circle diameter in points
      fontFace: 'Arial',
      color: props.iconColor || 'FFFFFF',
      align: 'center',
      valign: 'middle',
    });
  }
}

/**
 * Render a connector element.
 */
function renderConnector(
  slide: Slide,
  el: SlideElement,
  props: ConnectorProps
): void {
  const lineOptions: ShapeProps = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    line: {
      color: props.color,
      width: props.weight,
      dashType: (DASH_MAP[props.style] || 'solid') as DashType,
      endArrowType: props.arrowEnd ? 'triangle' : undefined,
      beginArrowType: props.arrowStart ? 'triangle' : undefined,
    },
    flipH: props.flipH,
    flipV: props.flipV,
  };

  slide.addShape('line', lineOptions);
}

/**
 * Render a tag pill element (compound).
 */
function renderTagPill(
  slide: Slide,
  el: SlideElement,
  props: TagPillProps,
  meta: PresentationMetadata
): void {
  // Skip if no text content
  const text = props.text ?? '';
  if (!text.trim()) {
    return;
  }

  // Pill background - use transparent fill if not specified
  const shapeOptions: ShapeProps = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    line: {
      color: props.borderColor || '888888',
      width: 1,
    },
    rectRadius: (el.h / 2) * 72, // Make it fully rounded
  };

  // Only add fill if specified (otherwise shape is transparent)
  if (props.fill) {
    shapeOptions.fill = { color: props.fill };
  }

  slide.addShape('roundRect', shapeOptions);

  // Pill text
  slide.addText(text, {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fontSize: TYPE_SCALE.label,
    fontFace: meta.fonts.body,
    color: props.textColor || '333333',
    align: 'center',
    valign: 'middle',
    margin: 0,
  });
}

/**
 * Render a graph node element (compound).
 */
async function renderNode(
  slide: Slide,
  el: SlideElement,
  props: NodeProps,
  meta: PresentationMetadata
): Promise<void> {
  // Determine shape based on node type
  let shapeType: string = 'roundRect';
  let fillColor = meta.palette.cardBg;
  let borderColor = meta.palette.accent;

  switch (props.nodeType) {
    case 'decision':
      shapeType = 'diamond';
      fillColor = meta.palette.warning;
      break;
    case 'datastore':
      fillColor = meta.palette.success;
      break;
    case 'entry_point':
    case 'exit_point':
      fillColor = meta.palette.accent;
      break;
    case 'external':
      borderColor = meta.palette.textMuted;
      break;
    case 'security':
      fillColor = meta.palette.danger;
      break;
  }

  // Get shadow - prefer subtheme config, fallback to legacy
  let shadow: ShadowProps | undefined;
  if (props.emphasis) {
    const subthemeId = meta.brand_tokens?.subtheme;
    let subthemeRef: any;
    if (subthemeId) {
      try {
        const { getSubtheme } = require('../design-system/subthemes/index.js');
        subthemeRef = getSubtheme(subthemeId);
      } catch { /* fallback */ }
    }
    if (subthemeRef?.shadows.E3) {
      const s = subthemeRef.shadows.E3;
      shadow = {
        type: 'outer',
        blur: s.blur,
        offset: s.offset,
        angle: 270,
        opacity: s.opacity,
        color: s.color || '000000',
      };
    } else {
      const shadowStyle = meta.brand_tokens?.shadow_style || 'subtle';
      const shadowPreset = SHADOW_PRESETS[shadowStyle];
      shadow = buildShadowOptions(shadowPreset);
    }
  }

  // Node background with optional shadow
  slide.addShape(shapeType as PptxShapeType, {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fill: { color: fillColor },
    line: {
      color: borderColor,
      width: props.emphasis ? 2 : 1,
      dashType: props.nodeType === 'external' ? 'dash' : 'solid',
    },
    rectRadius: shapeType === 'roundRect' ? 5 : undefined,
    shadow,
  });

  // Icon (if present)
  if (props.icon) {
    const iconSize = Math.min(el.w, el.h) * 0.3;
    try {
      const iconData = await getIcon(props.icon, 'FFFFFF', 64);
      slide.addImage({
        data: iconData,
        x: el.x + (el.w - iconSize) / 2,
        y: el.y + 0.1,
        w: iconSize,
        h: iconSize,
      });
    } catch (error) {
      console.warn(`Failed to render node icon ${props.icon}:`, error);
    }
  }

  // Label
  const labelY = props.icon ? el.y + el.h * 0.5 : el.y + el.h * 0.3;
  slide.addText(props.label, {
    x: el.x,
    y: labelY,
    w: el.w,
    h: el.h * 0.3,
    fontSize: TYPE_SCALE.body_small,
    fontFace: meta.fonts.body,
    color: meta.palette.text,
    bold: true,
    align: 'center',
    valign: 'middle',
    margin: 0,
  });

  // Sublabel
  if (props.sublabel) {
    slide.addText(props.sublabel, {
      x: el.x,
      y: labelY + el.h * 0.25,
      w: el.w,
      h: el.h * 0.2,
      fontSize: TYPE_SCALE.caption,
      fontFace: meta.fonts.body,
      color: meta.palette.textMuted,
      align: 'center',
      valign: 'top',
      margin: 0,
    });
  }
}

/**
 * Render a graph edge element.
 * Uses waypoints from dagre for accurate line routing.
 */
function renderEdge(
  slide: Slide,
  el: SlideElement,
  props: EdgeProps,
  meta: PresentationMetadata
): void {
  const color = props.critical_path ? meta.palette.accent : meta.palette.textMuted;
  const lineWidth = props.critical_path ? 2 : 1;
  const dashType = (DASH_MAP[props.style] || 'solid') as DashType;

  // Get waypoints - these are the actual path points from dagre
  const waypoints = props.waypoints || [];

  if (waypoints.length >= 2) {
    // Draw line segments through all waypoints
    for (let i = 0; i < waypoints.length - 1; i++) {
      const start = waypoints[i];
      const end = waypoints[i + 1];

      // Calculate line dimensions
      const lineX = Math.min(start.x, end.x);
      const lineY = Math.min(start.y, end.y);
      const lineW = Math.abs(end.x - start.x) || 0.01;
      const lineH = Math.abs(end.y - start.y) || 0.01;

      // Determine if we need to flip the line direction
      const flipH = end.x < start.x;
      const flipV = end.y < start.y;

      // Only add arrow on the last segment
      const isLastSegment = i === waypoints.length - 2;
      const isFirstSegment = i === 0;

      slide.addShape('line', {
        x: lineX,
        y: lineY,
        w: lineW,
        h: lineH,
        flipH,
        flipV,
        line: {
          color,
          width: lineWidth,
          dashType,
          endArrowType: isLastSegment && (props.arrow === 'end' || props.arrow === 'both') ? 'triangle' : undefined,
          beginArrowType: isFirstSegment && (props.arrow === 'start' || props.arrow === 'both') ? 'triangle' : undefined,
        },
      });
    }
  } else {
    // Fallback: draw line using bounding box (legacy behavior)
    slide.addShape('line', {
      x: el.x,
      y: el.y,
      w: el.w || 0.01,
      h: el.h || 0.01,
      line: {
        color,
        width: lineWidth,
        dashType,
        endArrowType: props.arrow === 'end' || props.arrow === 'both' ? 'triangle' : undefined,
        beginArrowType: props.arrow === 'start' || props.arrow === 'both' ? 'triangle' : undefined,
      },
    });
  }

  // Edge label is now rendered by graph-composer as a separate text element
  // No need to duplicate here
}

/**
 * Render a group box element (compound).
 */
function renderGroupBox(
  slide: Slide,
  el: SlideElement,
  props: GroupBoxProps
): void {
  const borderStyle = props.borderStyle === 'dashed' ? 'dash' : 'solid';

  // Group border
  slide.addShape('roundRect', {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
    fill: props.fill ? { color: props.fill, transparency: 80 } : undefined,
    line: {
      color: props.borderColor || '888888',
      width: 1,
      dashType: borderStyle as DashType,
    },
    rectRadius: 5,
  });

  // Group label
  const labelY = props.labelPosition === 'bottom' ? el.y + el.h - 0.25 : el.y - 0.05;
  slide.addText(props.label, {
    x: el.x + 0.1,
    y: labelY,
    w: el.w - 0.2,
    h: 0.3,
    fontSize: TYPE_SCALE.caption,
    fontFace: 'Calibri',
    color: '888888',
    align: 'left',
    valign: 'middle',
    margin: 0,
  });
}

/**
 * Render a native chart element using PptxGenJS addChart().
 * Supports bar, line, pie, doughnut, area, and scatter charts.
 */
function renderChart(
  slide: Slide,
  el: SlideElement,
  props: ChartProps
): void {
  // Map our chart type to pptxgenjs chart type
  const chartTypeMap: Record<string, string> = {
    bar: 'bar',
    bar3D: 'bar3D',
    line: 'line',
    area: 'area',
    pie: 'pie',
    doughnut: 'doughnut',
    scatter: 'scatter',
  };

  const pptxChartType = chartTypeMap[props.chartType] || 'bar';

  // Build chart options
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const chartOptions: any = {
    x: el.x,
    y: el.y,
    w: el.w,
    h: el.h,
  };

  // Colors
  if (props.chartColors && props.chartColors.length > 0) {
    chartOptions.chartColors = props.chartColors;
  }

  // Legend
  if (props.showLegend !== undefined) {
    chartOptions.showLegend = props.showLegend;
  }
  if (props.legendPos) {
    // Map position to pptxgenjs format
    const legendPosMap: Record<string, string> = {
      top: 't',
      bottom: 'b',
      left: 'l',
      right: 'r',
      topRight: 'tr',
    };
    chartOptions.legendPos = legendPosMap[props.legendPos] || 'b';
  }

  // Data labels
  if (props.showValue !== undefined) {
    chartOptions.showValue = props.showValue;
  }
  if (props.dataLabelPosition) {
    chartOptions.dataLabelPosition = props.dataLabelPosition;
  }
  if (props.dataLabelFontSize) {
    chartOptions.dataLabelFontSize = props.dataLabelFontSize;
  }
  if (props.dataLabelColor) {
    chartOptions.dataLabelColor = props.dataLabelColor;
  }
  if (props.dataLabelFontBold !== undefined) {
    chartOptions.dataLabelFontBold = props.dataLabelFontBold;
  }

  // Chart title
  if (props.showTitle !== undefined) {
    chartOptions.showTitle = props.showTitle;
  }
  if (props.chartTitle) {
    chartOptions.title = props.chartTitle;
  }

  // Axis configuration
  if (props.catAxis) {
    if (props.catAxis.title) {
      chartOptions.catAxisTitle = props.catAxis.title;
      chartOptions.showCatAxisTitle = props.catAxis.showTitle ?? true;
    }
    if (props.catAxis.gridLine) {
      chartOptions.catGridLine = {
        color: props.catAxis.gridLine.color,
        style: props.catAxis.gridLine.style,
      };
    }
  }

  if (props.valAxis) {
    if (props.valAxis.title) {
      chartOptions.valAxisTitle = props.valAxis.title;
      chartOptions.showValAxisTitle = props.valAxis.showTitle ?? true;
    }
    if (props.valAxis.gridLine) {
      chartOptions.valGridLine = {
        color: props.valAxis.gridLine.color,
        style: props.valAxis.gridLine.style,
      };
    }
    if (props.valAxis.min !== undefined) {
      chartOptions.valAxisMinVal = props.valAxis.min;
    }
    if (props.valAxis.max !== undefined) {
      chartOptions.valAxisMaxVal = props.valAxis.max;
    }
  }

  // Bar chart specific options
  if (props.chartType === 'bar' || props.chartType === 'bar3D') {
    if (props.barGrouping) {
      chartOptions.barGrouping = props.barGrouping;
    }
    if (props.barDir) {
      chartOptions.barDir = props.barDir;
    }
    if (props.barGapWidthPct !== undefined) {
      chartOptions.barGapWidthPct = props.barGapWidthPct;
    }
  }

  // Line chart specific options
  if (props.chartType === 'line') {
    if (props.lineSmooth !== undefined) {
      chartOptions.lineSmooth = props.lineSmooth;
    }
    if (props.lineDataSymbol) {
      chartOptions.lineDataSymbol = props.lineDataSymbol;
    }
    if (props.lineDataSymbolSize !== undefined) {
      chartOptions.lineDataSymbolSize = props.lineDataSymbolSize;
    }
    if (props.lineSize !== undefined) {
      chartOptions.lineSize = props.lineSize;
    }
  }

  // Pie/Doughnut specific options
  if (props.chartType === 'pie' || props.chartType === 'doughnut') {
    if (props.showPercent !== undefined) {
      chartOptions.showPercent = props.showPercent;
    }
    if (props.showLeaderLines !== undefined) {
      chartOptions.showLeaderLines = props.showLeaderLines;
    }
    if (props.chartType === 'doughnut' && props.holeSize !== undefined) {
      chartOptions.holeSize = props.holeSize;
    }
  }

  // Scatter chart specific options
  if (props.chartType === 'scatter') {
    if (props.lineSize !== undefined) {
      chartOptions.lineSize = props.lineSize;
    }
    if (props.lineDataSymbol) {
      chartOptions.lineDataSymbol = props.lineDataSymbol;
    }
    if (props.lineDataSymbolSize !== undefined) {
      chartOptions.lineDataSymbolSize = props.lineDataSymbolSize;
    }
  }

  try {
    // Cast to any to bypass strict type checking - pptxgenjs accepts these string values
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    slide.addChart(pptxChartType as any, props.data as any, chartOptions);
  } catch (error) {
    console.warn(`Failed to render chart element ${el.id}:`, error);
  }
}
