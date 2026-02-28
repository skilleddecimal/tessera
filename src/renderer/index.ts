// Renderer module exports

export {
  renderPptx,
  RenderError,
} from './pptx-renderer.js';

export { renderPdf } from './pdf-renderer.js';
export type { RenderOptions as PdfRenderOptions } from './pdf-renderer.js';

export {
  renderSvg,
  renderSlideSvg,
  combineSvgSlides,
} from './svg-renderer.js';
export type {
  SvgRenderOptions,
  SvgSlideOutput,
  SvgPresentationOutput,
} from './svg-renderer.js';

export {
  getIcon,
  renderIcon,
  clearIconCache,
  getIconCacheSize,
  isIconSupported,
  getSupportedIcons,
  ICON_CATEGORIES,
} from './icon-library.js';
