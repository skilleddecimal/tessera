/**
 * Minimal Mood Subthemes (12 total)
 *
 * Maximum whitespace. Typography-driven hierarchy. Zero decoration.
 * The absence of visual elements IS the design. For research, editorial,
 * thought leadership, and investor letters.
 *
 * Themes: paper_white, warm_ink, mist, charcoal_clean
 * Personas: A (Decision Makers), B (Collaborators), C (External Audiences)
 */

import type { Subtheme, SubthemeRegistry } from './types.js';

// ============================================================================
// PAPER WHITE - Apple-style purity
// ============================================================================

const paper_white_a: Subtheme = {
  id: 'paper_white_a',
  name: 'Paper White - Decision Makers',
  mood: 'minimal',
  theme: 'paper_white',
  persona: 'A',
  description: 'Pure black on white. Apple-style keynote. Zero color, zero distraction.',

  palette: {
    primary: '000000',
    secondary: '000000',
    accent: '000000',
    background: 'FFFFFF',
    card: 'FFFFFF',
    text: '000000',
    textDark: '000000',
    textMuted: '9CA3AF',
    success: '000000',
    danger: '000000',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Arial',
    charSpacingTitle: 0,
    lineSpacing: 1.4,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0,
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    color: 'E5E7EB',
    arrow: 'none',
    dividerOpacity: 0.3,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.35,
    colorCycling: ['000000'],
  },

  backgrounds: {
    title: { color: 'FFFFFF' },
    content: 'FFFFFF',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.6,
};

const paper_white_b: Subtheme = {
  id: 'paper_white_b',
  name: 'Paper White - Collaborators',
  mood: 'minimal',
  theme: 'paper_white',
  persona: 'B',
  description: 'Black + light grey. Clean internal memos, project briefs.',

  palette: {
    primary: '111827',
    secondary: '111827',
    accent: '111827',
    background: 'FFFFFF',
    card: 'F9FAFB',
    text: '111827',
    textDark: '111827',
    textMuted: '9CA3AF',
    success: '111827',
    danger: '111827',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Arial',
    charSpacingTitle: 0,
    lineSpacing: 1.3,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: 'F9FAFB',
    radius: 0,
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    color: 'E5E7EB',
    arrow: 'none',
    dividerOpacity: 0.25,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.35,
    colorCycling: ['111827'],
  },

  backgrounds: {
    title: { color: 'FFFFFF' },
    content: 'FFFFFF',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.5,
};

const paper_white_c: Subtheme = {
  id: 'paper_white_c',
  name: 'Paper White - External Audiences',
  mood: 'minimal',
  theme: 'paper_white',
  persona: 'C',
  description: 'Black + single red accent. TED-style simplicity. One idea per slide.',

  palette: {
    primary: '000000',
    secondary: '000000',
    accent: 'DC2626',
    background: 'FFFFFF',
    card: 'FFFFFF',
    text: '000000',
    textDark: '000000',
    textMuted: '9CA3AF',
    success: '000000',
    danger: 'DC2626',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Arial',
    charSpacingTitle: 0,
    lineSpacing: 1.4,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0,
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0,
    arrow: 'none',
    dividerOpacity: 0,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.35,
    colorCycling: ['DC2626'],
  },

  backgrounds: {
    title: { color: 'FFFFFF' },
    content: 'FFFFFF',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.65,
};

// ============================================================================
// WARM INK - Literary gravitas
// ============================================================================

const warm_ink_a: Subtheme = {
  id: 'warm_ink_a',
  name: 'Warm Ink - Decision Makers',
  mood: 'minimal',
  theme: 'warm_ink',
  persona: 'A',
  description: 'Dark brown on cream. Investor letter, annual letter to shareholders.',

  palette: {
    primary: '292017',
    secondary: '292017',
    accent: '8B5E34',
    background: 'FAF8F3',
    card: 'FAF8F3',
    text: '292017',
    textDark: '292017',
    textMuted: 'A09080',
    success: '292017',
    danger: '292017',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Georgia',
    charSpacingTitle: 0,
    lineSpacing: 1.6,
    subtitleStyle: { italic: true, color: '8B5E34' },
  },

  cards: {
    style: 'solid',
    fill: 'FAF8F3',
    radius: 0,
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    color: 'D5CFC5',
    arrow: 'none',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0,
    colorCycling: ['292017'],
  },

  backgrounds: {
    title: { color: 'FAF8F3' },
    content: 'FAF8F3',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.65,
};

const warm_ink_b: Subtheme = {
  id: 'warm_ink_b',
  name: 'Warm Ink - Collaborators',
  mood: 'minimal',
  theme: 'warm_ink',
  persona: 'B',
  description: 'Warm brown + olive. Editorial team notes, research review sessions.',

  palette: {
    primary: '3D3020',
    secondary: '5A4830',
    accent: '6B7A3A',
    background: 'FAF8F0',
    card: 'FFFFFF',
    text: '3D3020',
    textDark: '3D3020',
    textMuted: 'A09080',
    success: '6B7A3A',
    danger: '8B4040',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Georgia',
    charSpacingTitle: 0,
    lineSpacing: 1.5,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0,
    border: { color: 'D5CFC5', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'standard',
    weight: 0.5,
    color: 'D5CFC5',
    arrow: 'none',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0,
    colorCycling: ['3D3020'],
  },

  backgrounds: {
    title: { color: 'FAF8F0' },
    content: 'FAF8F0',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.5,
};

const warm_ink_c: Subtheme = {
  id: 'warm_ink_c',
  name: 'Warm Ink - External Audiences',
  mood: 'minimal',
  theme: 'warm_ink',
  persona: 'C',
  description: 'Dark brown + terracotta accent. Published research, magazine-style.',

  palette: {
    primary: '292017',
    secondary: '292017',
    accent: 'B85042',
    background: 'FAF8F3',
    card: 'FFFFFF',
    text: '292017',
    textDark: '292017',
    textMuted: 'A09080',
    success: '6B7A3A',
    danger: 'B85042',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Georgia',
    charSpacingTitle: 0,
    lineSpacing: 1.5,
    subtitleStyle: { italic: true, color: 'B85042' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0,
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    arrow: 'none',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0,
    colorCycling: ['B85042'],
  },

  backgrounds: {
    title: { color: 'FAF8F3' },
    content: 'FAF8F3',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.6,
};

// ============================================================================
// MIST - Research and analysis
// ============================================================================

const mist_a: Subtheme = {
  id: 'mist_a',
  name: 'Mist - Decision Makers',
  mood: 'minimal',
  theme: 'mist',
  persona: 'A',
  description: 'Near-black + rare indigo. Research firm presenting to board.',

  palette: {
    primary: '111827',
    secondary: '111827',
    accent: '6366F1',
    background: 'F9FAFB',
    card: 'FFFFFF',
    text: '111827',
    textDark: '111827',
    textMuted: '9CA3AF',
    success: '6366F1',
    danger: '111827',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.35,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0.1,
    border: { color: 'E5E7EB', width: 0.3 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    arrow: 'none',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0,
    colorCycling: ['6366F1'],
  },

  backgrounds: {
    title: { color: 'F9FAFB' },
    content: 'F9FAFB',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.55,
};

const mist_b: Subtheme = {
  id: 'mist_b',
  name: 'Mist - Collaborators',
  mood: 'minimal',
  theme: 'mist',
  persona: 'B',
  description: 'Grey + indigo for status. Research team working sessions.',

  palette: {
    primary: '1F2937',
    secondary: '1F2937',
    accent: '6366F1',
    background: 'F3F4F6',
    card: 'FFFFFF',
    text: '1F2937',
    textDark: '1F2937',
    textMuted: '9CA3AF',
    success: '059669',
    danger: 'DC2626',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.25,
    subtitleStyle: { color: '6366F1' },
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'E5E7EB', width: 0.5 },
  },

  shadows: {
    E1: { blur: 2, offset: 1, opacity: 0.03 },
  },

  lines: {
    style: 'standard',
    weight: 0.5,
    color: 'D1D5DB',
    arrow: 'none',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.35,
    colorCycling: ['6366F1'],
  },

  backgrounds: {
    title: { color: 'F3F4F6' },
    content: 'F3F4F6',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

const mist_c: Subtheme = {
  id: 'mist_c',
  name: 'Mist - External Audiences',
  mood: 'minimal',
  theme: 'mist',
  persona: 'C',
  description: 'Grey + indigo + coral contrast. Published insights, conference poster-style.',

  palette: {
    primary: '111827',
    secondary: '111827',
    accent: '6366F1',
    accentAlt: 'F97066',
    background: 'F9FAFB',
    card: 'FFFFFF',
    text: '111827',
    textDark: '111827',
    textMuted: '9CA3AF',
    success: '059669',
    danger: 'F97066',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.3,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0.1,
    border: { color: 'E5E7EB', width: 0.5 },
    accentBar: { position: 'top', width: 3, color: 'F97066' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
  },

  lines: {
    style: 'standard',
    weight: 0.5,
    arrow: 'none',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['6366F1', 'F97066'],
  },

  backgrounds: {
    title: { color: 'F9FAFB' },
    content: 'F9FAFB',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.5,
};

// ============================================================================
// CHARCOAL CLEAN - Dark minimal
// ============================================================================

const charcoal_clean_a: Subtheme = {
  id: 'charcoal_clean_a',
  name: 'Charcoal Clean - Decision Makers',
  mood: 'minimal',
  theme: 'charcoal_clean',
  persona: 'A',
  description: 'Near-black + white. Dark minimal for screencasts, night mode presentations.',

  palette: {
    primary: '18181B',
    secondary: '18181B',
    accent: 'FAFAFA',
    background: '18181B',
    card: '18181B',
    text: 'FAFAFA',
    textDark: 'FAFAFA',
    textMuted: '71717A',
    success: 'FAFAFA',
    danger: 'FAFAFA',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Arial',
    charSpacingTitle: 0,
    lineSpacing: 1.4,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: '18181B',
    radius: 0,
    border: { color: '3F3F46', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    color: '3F3F46',
    arrow: 'none',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0,
    colorCycling: ['FAFAFA'],
  },

  backgrounds: {
    title: { color: '18181B' },
    content: '18181B',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.6,
};

const charcoal_clean_b: Subtheme = {
  id: 'charcoal_clean_b',
  name: 'Charcoal Clean - Collaborators',
  mood: 'minimal',
  theme: 'charcoal_clean',
  persona: 'B',
  description: 'Dark grey + muted blue. Dark-mode team dashboards.',

  palette: {
    primary: '1E1E22',
    secondary: '27272A',
    accent: '60A5FA',
    background: '1E1E22',
    card: '27272A',
    text: 'E4E4E7',
    textDark: 'E4E4E7',
    textMuted: '71717A',
    success: '4ADE80',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.25,
    subtitleStyle: { color: '60A5FA' },
  },

  cards: {
    style: 'solid',
    fill: '27272A',
    radius: 0.06,
    border: { color: '3F3F46', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'standard',
    weight: 0.5,
    color: '3F3F46',
    arrow: 'none',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.35,
    colorCycling: ['60A5FA'],
  },

  backgrounds: {
    title: { color: '1E1E22' },
    content: '1E1E22',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

const charcoal_clean_c: Subtheme = {
  id: 'charcoal_clean_c',
  name: 'Charcoal Clean - External Audiences',
  mood: 'minimal',
  theme: 'charcoal_clean',
  persona: 'C',
  description: 'Black + white + neon accent. Developer keynote, product changelog.',

  palette: {
    primary: '09090B',
    secondary: '18181B',
    accent: '22D3EE',
    background: '09090B',
    card: '18181B',
    text: 'FAFAFA',
    textDark: 'FAFAFA',
    textMuted: '71717A',
    success: '4ADE80',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.3,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: '09090B',
    radius: 0.06,
    border: { color: '3F3F46', width: 0.5 },
    accentBar: { position: 'top', width: 3, color: '22D3EE' },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
    E3: { blur: 8, offset: 0, opacity: 0.08, glow: { color: '22D3EE', blur: 12, opacity: 0.10 } },
  },

  lines: {
    style: 'minimal',
    weight: 0.3,
    color: '3F3F46',
    arrow: 'none',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['22D3EE'],
  },

  backgrounds: {
    title: { color: '09090B' },
    content: '09090B',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.5,
};

// ============================================================================
// EXPORT MINIMAL SUBTHEMES
// ============================================================================

export const MINIMAL_SUBTHEMES: SubthemeRegistry = {
  paper_white_a,
  paper_white_b,
  paper_white_c,
  warm_ink_a,
  warm_ink_b,
  warm_ink_c,
  mist_a,
  mist_b,
  mist_c,
  charcoal_clean_a,
  charcoal_clean_b,
  charcoal_clean_c,
};
