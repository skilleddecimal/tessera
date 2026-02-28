/**
 * Corporate Mood Subthemes (12 total)
 *
 * Approachable professionalism. All-light backgrounds, organized content,
 * functional color. For internal comms, team updates, roadmaps, and training.
 *
 * Themes: arctic_steel, sage_trust, slate_authority, ivory_prestige
 * Personas: A (Decision Makers), B (Collaborators), C (External Audiences)
 */

import type { Subtheme, SubthemeRegistry } from './types.js';

// ============================================================================
// ARCTIC STEEL - Cool blue authority
// ============================================================================

const arctic_steel_a: Subtheme = {
  id: 'arctic_steel_a',
  name: 'Arctic Steel - Decision Makers',
  mood: 'corporate',
  theme: 'arctic_steel',
  persona: 'A',
  description: 'Cool blue authority on white. Executive summaries, KPI dashboards.',

  palette: {
    primary: '1E40AF',
    secondary: '3B82F6',
    accent: '2563EB',
    background: 'F8FAFC',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1E293B',
    textMuted: '64748B',
    success: '16A34A',
    danger: 'DC2626',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.2,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.08,
    accentBar: { position: 'left', width: 4, color: '2563EB' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
    E2: { blur: 6, offset: 3, opacity: 0.08 },
  },

  lines: {
    style: 'minimal',
    weight: 0.8,
    arrow: 'stealth',
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['2563EB', '1E40AF'],
  },

  backgrounds: {
    title: { color: 'F0F4F8' },
    content: 'F8FAFC',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.5,
};

const arctic_steel_b: Subtheme = {
  id: 'arctic_steel_b',
  name: 'Arctic Steel - Collaborators',
  mood: 'corporate',
  theme: 'arctic_steel',
  persona: 'B',
  description: 'Sky blue + light grey. Sprint boards, team syncs. Maximum scannability.',

  palette: {
    primary: '2563EB',
    secondary: '60A5FA',
    accent: '3B82F6',
    background: 'F0F4FF',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1E293B',
    textMuted: '6B7280',
    success: '22C55E',
    warning: 'EAB308',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: '3B82F6' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'DBEAFE', width: 0.5 },
    accentBar: { position: 'left', width: 3, color: '3B82F6' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'stealth',
    dash: 'lgDash',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['3B82F6', '22C55E', 'EAB308', 'EF4444'],
  },

  backgrounds: {
    title: { color: 'F0F4FF' },
    content: 'F0F4FF',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.4,
};

const arctic_steel_c: Subtheme = {
  id: 'arctic_steel_c',
  name: 'Arctic Steel - External Audiences',
  mood: 'corporate',
  theme: 'arctic_steel',
  persona: 'C',
  description: 'Bold blue + white + accent orange. Webinar slides, case studies.',

  palette: {
    primary: '1E3A8A',
    secondary: '3B82F6',
    accent: 'F97316',
    accentAlt: '2563EB',
    background: 'FFFFFF',
    card: 'F8FAFC',
    text: 'FFFFFF',
    textDark: '1E293B',
    textMuted: '6B7280',
    success: '10B981',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'elevated',
    fill: 'F8FAFC',
    radius: 0.12,
    accentBar: { position: 'top', width: 4, color: 'F97316' },
  },

  shadows: {
    E1: { blur: 5, offset: 2, opacity: 0.07 },
    E2: { blur: 8, offset: 4, opacity: 0.09 },
    E3: { blur: 10, offset: 5, opacity: 0.1, glow: { color: 'F97316', blur: 14, opacity: 0.10 } },
  },

  lines: {
    style: 'standard',
    weight: 1.2,
    color: '3B82F6',
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.55,
    colorCycling: ['F97316', '2563EB', '10B981', '3B82F6'],
  },

  backgrounds: {
    title: { color: 'FFFFFF' },
    content: 'FFFFFF',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

// ============================================================================
// SAGE TRUST - Green trust and stability
// ============================================================================

const sage_trust_a: Subtheme = {
  id: 'sage_trust_a',
  name: 'Sage Trust - Decision Makers',
  mood: 'corporate',
  theme: 'sage_trust',
  persona: 'A',
  description: 'Deep forest + white. Healthcare board, sustainability reports.',

  palette: {
    primary: '166534',
    secondary: '15803D',
    accent: '22C55E',
    background: 'F7FAF7',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '14532D',
    textMuted: '6B8068',
    success: '16A34A',
    danger: 'B91C1C',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.25,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.08,
    accentBar: { position: 'left', width: 4, color: '22C55E' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.05, color: '166534' },
  },

  lines: {
    style: 'minimal',
    weight: 0.8,
    arrow: 'stealth',
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['22C55E', '166534'],
  },

  backgrounds: {
    title: { color: 'EFFAEF' },
    content: 'F7FAF7',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.5,
};

const sage_trust_b: Subtheme = {
  id: 'sage_trust_b',
  name: 'Sage Trust - Collaborators',
  mood: 'corporate',
  theme: 'sage_trust',
  persona: 'B',
  description: 'Medium green + warm grey. Clinical ops, program updates.',

  palette: {
    primary: '15803D',
    secondary: '4ADE80',
    accent: '059669',
    background: 'F0FFF0',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1A2E1A',
    textMuted: '6B8068',
    success: '16A34A',
    warning: 'CA8A04',
    danger: 'DC2626',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: '059669' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'D5E8D5', width: 0.5 },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['059669', '16A34A', '4ADE80', '15803D'],
  },

  backgrounds: {
    title: { color: 'F0FFF0' },
    content: 'F0FFF0',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.4,
};

const sage_trust_c: Subtheme = {
  id: 'sage_trust_c',
  name: 'Sage Trust - External Audiences',
  mood: 'corporate',
  theme: 'sage_trust',
  persona: 'C',
  description: 'Emerald + coral contrast. Wellness brand launch, impact reports.',

  palette: {
    primary: '064E3B',
    secondary: '10B981',
    accent: 'F87171',
    accentAlt: '34D399',
    background: 'F7FBF7',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '064E3B',
    textMuted: '6B8068',
    success: '10B981',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.12,
    accentBar: { position: 'top', width: 4, color: 'F87171' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
    E2: { blur: 8, offset: 4, opacity: 0.09 },
    E3: { blur: 10, offset: 5, opacity: 0.1, glow: { color: 'F87171', blur: 14, opacity: 0.10 } },
  },

  lines: {
    style: 'standard',
    weight: 1.2,
    color: '10B981',
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.55,
    colorCycling: ['F87171', '34D399', 'FBBF24', '10B981'],
  },

  backgrounds: {
    title: { color: 'F7FBF7' },
    content: 'F7FBF7',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

// ============================================================================
// SLATE AUTHORITY - Pure monochrome
// ============================================================================

const slate_authority_a: Subtheme = {
  id: 'slate_authority_a',
  name: 'Slate Authority - Decision Makers',
  mood: 'corporate',
  theme: 'slate_authority',
  persona: 'A',
  description: 'Pure monochrome grey. Legal briefs, audit reports, government.',

  palette: {
    primary: '334155',
    secondary: '334155',
    accent: '475569',
    background: 'F8FAFC',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1E293B',
    textMuted: '94A3B8',
    success: '334155',
    danger: '334155',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Arial',
    charSpacingTitle: 0,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0,
    border: { color: 'CBD5E1', width: 1 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 0.6,
    color: 'CBD5E1',
    arrow: 'stealth',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['475569'],
  },

  backgrounds: {
    title: { color: 'F8FAFC' },
    content: 'F8FAFC',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.5,
};

const slate_authority_b: Subtheme = {
  id: 'slate_authority_b',
  name: 'Slate Authority - Collaborators',
  mood: 'corporate',
  theme: 'slate_authority',
  persona: 'B',
  description: 'Medium grey + subtle blue hint. Policy team working sessions.',

  palette: {
    primary: '475569',
    secondary: '64748B',
    accent: '6B7280',
    background: 'F1F5F9',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1E293B',
    textMuted: '94A3B8',
    success: '4B5563',
    danger: '6B7280',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Arial',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: '64748B' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.06,
    border: { color: 'E2E8F0', width: 0.5 },
  },

  shadows: {
    E1: { blur: 2, offset: 1, opacity: 0.03 },
  },

  lines: {
    style: 'standard',
    weight: 0.8,
    arrow: 'stealth',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.4,
    colorCycling: ['64748B'],
  },

  backgrounds: {
    title: { color: 'F1F5F9' },
    content: 'F1F5F9',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.4,
};

const slate_authority_c: Subtheme = {
  id: 'slate_authority_c',
  name: 'Slate Authority - External Audiences',
  mood: 'corporate',
  theme: 'slate_authority',
  persona: 'C',
  description: 'Charcoal + crimson accent. Public-facing government reports.',

  palette: {
    primary: '1F2937',
    secondary: '374151',
    accent: 'B91C1C',
    background: 'F9FAFB',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '111827',
    textMuted: '6B7280',
    success: '059669',
    danger: 'B91C1C',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    accentBar: { position: 'left', width: 4, color: 'B91C1C' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['B91C1C', '374151', '059669'],
  },

  backgrounds: {
    title: { color: 'F9FAFB' },
    content: 'F9FAFB',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

// ============================================================================
// IVORY PRESTIGE - Warm luxury
// ============================================================================

const ivory_prestige_a: Subtheme = {
  id: 'ivory_prestige_a',
  name: 'Ivory Prestige - Decision Makers',
  mood: 'corporate',
  theme: 'ivory_prestige',
  persona: 'A',
  description: 'Navy + dark gold on warm white. Private banking, luxury real estate.',

  palette: {
    primary: '1E3A5F',
    secondary: '1E3A5F',
    accent: 'B8860B',
    background: 'FBF9F4',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1E3A5F',
    textMuted: '8B7E6A',
    success: '5F7A3A',
    danger: '8B3030',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.3,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.06,
    border: { color: 'E8E0D0', width: 0.5 },
    accentBar: { position: 'top', width: 3, color: 'B8860B' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
  },

  lines: {
    style: 'minimal',
    weight: 0.6,
    color: '8B7E6A',
    arrow: 'stealth',
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['B8860B'],
  },

  backgrounds: {
    title: { color: 'FBF9F4' },
    content: 'FBF9F4',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.55,
};

const ivory_prestige_b: Subtheme = {
  id: 'ivory_prestige_b',
  name: 'Ivory Prestige - Collaborators',
  mood: 'corporate',
  theme: 'ivory_prestige',
  persona: 'B',
  description: 'Soft navy + cream. Hospitality operations, property management.',

  palette: {
    primary: '2C5282',
    secondary: '4A90C8',
    accent: 'C49B30',
    background: 'FDF8EF',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '2C5282',
    textMuted: '9A8E7A',
    success: '5F7A3A',
    danger: 'C05050',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.2,
    subtitleStyle: { color: '2C5282' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'E8DCC8', width: 0.5 },
    accentBar: { position: 'left', width: 3, color: '2C5282' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['2C5282', 'C49B30', '5F7A3A', '4A90C8'],
  },

  backgrounds: {
    title: { color: 'FDF8EF' },
    content: 'FDF8EF',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

const ivory_prestige_c: Subtheme = {
  id: 'ivory_prestige_c',
  name: 'Ivory Prestige - External Audiences',
  mood: 'corporate',
  theme: 'ivory_prestige',
  persona: 'C',
  description: 'Navy + bright gold + teal accent. Luxury property showcase.',

  palette: {
    primary: '1A365D',
    secondary: '2A5298',
    accent: 'D4A017',
    accentAlt: '0D9488',
    background: 'FFFDF5',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1A365D',
    textMuted: '8B7E6A',
    success: '0D9488',
    danger: 'B91C1C',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.1,
    accentBar: { position: 'top', width: 4, color: 'D4A017' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
    E2: { blur: 7, offset: 3, opacity: 0.08 },
    E3: { blur: 10, offset: 5, opacity: 0.1, glow: { color: 'D4A017', blur: 12, opacity: 0.08 } },
  },

  lines: {
    style: 'standard',
    weight: 1.2,
    color: '1A365D',
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.55,
    colorCycling: ['D4A017', '0D9488', '2A5298', 'B91C1C'],
  },

  backgrounds: {
    title: { color: 'FFFDF5' },
    content: 'FFFDF5',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.45,
};

// ============================================================================
// EXPORT CORPORATE SUBTHEMES
// ============================================================================

export const CORPORATE_SUBTHEMES: SubthemeRegistry = {
  arctic_steel_a,
  arctic_steel_b,
  arctic_steel_c,
  sage_trust_a,
  sage_trust_b,
  sage_trust_c,
  slate_authority_a,
  slate_authority_b,
  slate_authority_c,
  ivory_prestige_a,
  ivory_prestige_b,
  ivory_prestige_c,
};
