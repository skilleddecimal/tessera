/**
 * Subtheme Type Definitions
 *
 * 5 Moods × 4 Themes × 3 Personas = 60 Unique Visual Identities
 */

/**
 * The five mood archetypes
 */
export type Mood = 'executive' | 'corporate' | 'technical' | 'vibrant' | 'minimal';

/**
 * The three persona archetypes
 * A: Decision Makers (board, C-suite, investors)
 * B: Collaborators (teams, managers, peers)
 * C: External Audiences (prospects, media, public)
 */
export type Persona = 'A' | 'B' | 'C';

/**
 * Extended color palette for subthemes
 */
export interface SubthemePalette {
  primary: string;
  secondary: string;
  accent: string;
  accentAlt?: string;
  background: string;
  card: string;
  text: string;
  textDark: string;
  textMuted: string;
  success: string;
  warning?: string;
  danger: string;
}

/**
 * Card style configuration
 */
export type CardStyle = 'elevated' | 'solid' | 'outlined' | 'glass';

export interface CardConfig {
  style: CardStyle;
  fill: string;
  fillOpacity?: number; // For glass cards
  radius: number;
  border?: {
    color: string;
    width: number;
  };
  accentBar?: {
    position: 'left' | 'top' | 'bottom';
    width: number;
    color: string;
  };
}

/**
 * Shadow elevation levels
 */
export interface ShadowLevel {
  blur: number;
  offset: number;
  opacity: number;
  color?: string; // Default black, but can be warm/custom
}

export interface GlowEffect {
  color: string;
  blur: number;
  opacity: number;
}

export interface ShadowConfig {
  E1: ShadowLevel;
  E2?: ShadowLevel & { backing?: ShadowLevel };
  E3?: ShadowLevel & { glow?: GlowEffect };
}

/**
 * Line/connector style
 */
export type LineStyle = 'minimal' | 'standard' | 'glow';
export type ArrowStyle = 'stealth' | 'triangle' | 'none';
export type DashStyle = 'solid' | 'dash' | 'lgDash' | 'dot';

export interface LineConfig {
  style: LineStyle;
  weight: number;
  color?: string;
  arrow: ArrowStyle;
  arrowSize?: 'sm' | 'md' | 'lg';
  dash?: DashStyle;
  glow?: GlowEffect;
  dividerOpacity: number;
}

/**
 * Icon style configuration
 */
export type IconShape = 'circle' | 'squircle' | 'rounded_square';
export type IconFill = 'solid' | 'ghost' | 'gradient';

export interface IconConfig {
  shape: IconShape;
  fill: IconFill;
  size: number; // In inches
  colorCycling: string[];
  bgOpacity?: number; // For ghost icons
  gradientColors?: [string, string]; // For gradient icons
}

/**
 * Background configuration
 */
export type BackgroundPattern = 'none' | 'dot_grid' | 'radial_wash' | 'gradient_sweep';

export interface GradientConfig {
  type: 'vertical' | 'horizontal' | 'diagonal';
  from: string;
  to: string;
  slices?: number;
}

export interface MeshWash {
  color: string;
  opacity: number;
  position?: 'top-right' | 'bottom-left' | 'center';
}

export interface BackgroundConfig {
  title: {
    color: string;
    gradient?: GradientConfig;
    mesh?: MeshWash[];
  };
  content: string;
  closing?: string;
  pattern: BackgroundPattern;
  patternOpacity?: number;
  decorations?: DecorationConfig[];
}

/**
 * Decorative elements
 */
export interface DecorationConfig {
  type: 'circle' | 'line' | 'rectangle';
  x: number;
  y: number;
  w: number;
  h: number;
  color: string;
  opacity: number;
}

/**
 * Typography configuration
 */
export interface TypographyConfig {
  headerFont: string;
  bodyFont: string;
  charSpacingTitle: number;
  charSpacingStats?: number;
  charSpacingLabels?: number;
  lineSpacing: number;
  subtitleStyle: {
    italic?: boolean;
    bold?: boolean;
    color?: string; // 'accent' or specific hex
  };
}

/**
 * Gradient configurations for various elements
 */
export interface GradientTheme {
  hero?: GradientConfig;
  accentBar?: GradientConfig;
  cardFill?: boolean; // Whether cards use gradient fill on dark slides
  iconBg?: boolean; // Whether icons use gradient backgrounds
}

/**
 * Complete theme definition
 */
export interface Subtheme {
  id: string;
  name: string;
  mood: Mood;
  theme: string;
  persona: Persona;
  description: string;

  /** Keywords for auto-selection from prompt content */
  keywords?: string[];

  palette: SubthemePalette;
  typography: TypographyConfig;
  cards: CardConfig;
  shadows: ShadowConfig;
  lines: LineConfig;
  icons: IconConfig;
  backgrounds: BackgroundConfig;
  gradients: GradientTheme;

  // Layout density
  density: 'spacious' | 'comfortable' | 'compact';
  margin: number;
}

/**
 * Subtheme registry
 */
export interface SubthemeRegistry {
  [id: string]: Subtheme;
}

/**
 * Get subtheme ID from mood, theme, and persona
 */
export function getSubthemeId(mood: Mood, theme: string, persona: Persona): string {
  return `${theme}_${persona.toLowerCase()}`;
}

/**
 * Parse subtheme ID into components
 */
export function parseSubthemeId(id: string): { theme: string; persona: Persona } {
  const parts = id.split('_');
  const persona = parts.pop()?.toUpperCase() as Persona;
  const theme = parts.join('_');
  return { theme, persona };
}
