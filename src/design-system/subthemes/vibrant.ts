/**
 * Vibrant Mood Subthemes (12 total)
 *
 * Bold, expressive, attention-commanding. Gradients, glassmorphism,
 * glowing shadows, large icons. For product launches, marketing campaigns,
 * startup pitches, and event keynotes.
 *
 * Themes: coral_pulse, neon_gradient, sunrise_bloom, electric_mint
 * Personas: A (Decision Makers), B (Collaborators), C (External Audiences)
 */

import type { Subtheme, SubthemeRegistry } from './types.js';

// ============================================================================
// CORAL PULSE - Indigo + coral energy
// ============================================================================

const coral_pulse_a: Subtheme = {
  id: 'coral_pulse_a',
  name: 'Coral Pulse - Decision Makers',
  mood: 'vibrant',
  theme: 'coral_pulse',
  persona: 'A',
  description: 'Deep indigo + restrained coral. VC pitch, Series B deck.',

  palette: {
    primary: '1E1B4B',
    secondary: '312E81',
    accent: 'F97066',
    background: 'FFFBFA',
    card: 'FFFFFF',
    text: 'F9FAFB',
    textDark: '1E1B4B',
    textMuted: '9CA3AF',
    success: '34D399',
    danger: 'F97066',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 1.5,
    lineSpacing: 1.25,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.1,
    accentBar: { position: 'left', width: 4, color: 'F97066' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.07 },
    E2: { blur: 8, offset: 4, opacity: 0.09, backing: { blur: 2, offset: 1, opacity: 0.03 } },
  },

  lines: {
    style: 'minimal',
    weight: 1,
    arrow: 'stealth',
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['F97066'],
  },

  backgrounds: {
    title: {
      color: '1E1B4B',
      gradient: { type: 'diagonal', from: '1E1B4B', to: '4338CA' },
    },
    content: 'FFFBFA',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'diagonal', from: '1E1B4B', to: '4338CA' },
  },

  density: 'spacious',
  margin: 0.5,
};

const coral_pulse_b: Subtheme = {
  id: 'coral_pulse_b',
  name: 'Coral Pulse - Collaborators',
  mood: 'vibrant',
  theme: 'coral_pulse',
  persona: 'B',
  description: 'Warm indigo-grey + peach. Product team syncs, design reviews.',

  palette: {
    primary: '4338CA',
    secondary: '6366F1',
    accent: 'FB923C',
    background: 'FFF7F5',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '312E81',
    textMuted: '9CA3AF',
    success: '34D399',
    warning: 'FBBF24',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: 'FB923C' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.1,
    border: { color: 'FDE8E4', width: 0.5 },
    accentBar: { position: 'left', width: 3, color: 'FB923C' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.05 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'stealth',
    dash: 'lgDash',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['FB923C', '6366F1', '34D399', 'FBBF24'],
  },

  backgrounds: {
    title: { color: 'FFF7F5' },
    content: 'FFF7F5',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.4,
};

const coral_pulse_c: Subtheme = {
  id: 'coral_pulse_c',
  name: 'Coral Pulse - External Audiences',
  mood: 'vibrant',
  theme: 'coral_pulse',
  persona: 'C',
  description: 'Indigo gradient + neon coral + mint. Conference stage, Product Hunt launch.',

  palette: {
    primary: '1E1B4B',
    secondary: '3730A3',
    accent: 'F97066',
    accentAlt: '818CF8',
    background: 'FFFBFA',
    card: 'FFFFFF',
    text: 'F0F0FF',
    textDark: '1E1B4B',
    textMuted: '9CA3AF',
    success: '34D399',
    warning: 'FBBF24',
    danger: 'F97066',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.88,
    radius: 0.14,
    border: { color: 'FFFFFF', width: 0.5 },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.08 },
    E3: { blur: 10, offset: 5, opacity: 0.14, glow: { color: 'F97066', blur: 20, opacity: 0.18 } },
  },

  lines: {
    style: 'glow',
    weight: 2,
    color: 'F97066',
    arrow: 'stealth',
    glow: { color: 'F97066', blur: 8, opacity: 0.15 },
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.6,
    colorCycling: ['F97066', '818CF8', '34D399', 'FBBF24', 'F472B6'],
  },

  backgrounds: {
    title: {
      color: '1E1B4B',
      gradient: { type: 'diagonal', from: '1E1B4B', to: '4338CA' },
      mesh: [
        { color: 'F97066', opacity: 0.05, position: 'top-right' },
        { color: '34D399', opacity: 0.03, position: 'bottom-left' },
      ],
    },
    content: 'FFFBFA',
    pattern: 'gradient_sweep',
  },

  gradients: {
    hero: { type: 'diagonal', from: '1E1B4B', to: '4338CA' },
    accentBar: { type: 'horizontal', from: 'F97066', to: '818CF8' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// NEON GRADIENT - Purple tech futurism
// ============================================================================

const neon_gradient_a: Subtheme = {
  id: 'neon_gradient_a',
  name: 'Neon Gradient - Decision Makers',
  mood: 'vibrant',
  theme: 'neon_gradient',
  persona: 'A',
  description: 'Near-black + purple. AI company board deck. Futuristic restraint.',

  palette: {
    primary: '09090B',
    secondary: '18181B',
    accent: '8B5CF6',
    background: 'FAFAFA',
    card: 'FFFFFF',
    text: 'FAFAFA',
    textDark: '18181B',
    textMuted: '71717A',
    success: '34D399',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 1.5,
    lineSpacing: 1.25,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.08,
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
    E2: { blur: 8, offset: 4, opacity: 0.08 },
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
    colorCycling: ['8B5CF6'],
  },

  backgrounds: {
    title: { color: '09090B', gradient: { type: 'vertical', from: '09090B', to: '151520' } },
    content: 'FAFAFA',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'vertical', from: '09090B', to: '151520' },
  },

  density: 'spacious',
  margin: 0.5,
};

const neon_gradient_b: Subtheme = {
  id: 'neon_gradient_b',
  name: 'Neon Gradient - Collaborators',
  mood: 'vibrant',
  theme: 'neon_gradient',
  persona: 'B',
  description: 'Dark grey + soft purple. Dev team sprints, architecture discussions.',

  palette: {
    primary: '1C1C22',
    secondary: '27272A',
    accent: 'A78BFA',
    background: '18181B',
    card: '27272A',
    text: 'E4E4E7',
    textDark: 'FAFAFA',
    textMuted: '71717A',
    success: '4ADE80',
    warning: 'FBBF24',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Consolas',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: 'A78BFA' },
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
    weight: 1,
    color: 'A78BFA',
    arrow: 'stealth',
    dash: 'dot',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.45,
    colorCycling: ['A78BFA', '4ADE80', 'FBBF24', 'F87171'],
  },

  backgrounds: {
    title: { color: '18181B' },
    content: '18181B',
    pattern: 'dot_grid',
    patternOpacity: 0.015,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.35,
};

const neon_gradient_c: Subtheme = {
  id: 'neon_gradient_c',
  name: 'Neon Gradient - External Audiences',
  mood: 'vibrant',
  theme: 'neon_gradient',
  persona: 'C',
  description: 'Black + purple→pink→blue mesh. Tech keynote, dev conference. Maximum spectacle.',

  palette: {
    primary: '09090B',
    secondary: '18181B',
    accent: '8B5CF6',
    accentAlt: 'EC4899',
    background: 'FAFAFA',
    card: 'FFFFFF',
    text: 'FAFAFA',
    textDark: '18181B',
    textMuted: '71717A',
    success: '4ADE80',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 3,
    charSpacingStats: 2,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.94,
    radius: 0.16,
    border: { color: '3F3F46', width: 0.5 },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.08 },
    E3: { blur: 12, offset: 6, opacity: 0.15, glow: { color: '8B5CF6', blur: 22, opacity: 0.20 } },
  },

  lines: {
    style: 'glow',
    weight: 2,
    color: '8B5CF6',
    arrow: 'stealth',
    glow: { color: '8B5CF6', blur: 10, opacity: 0.18 },
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.65,
    colorCycling: ['8B5CF6', 'EC4899', '3B82F6', '4ADE80'],
    gradientColors: ['8B5CF6', 'EC4899'],
  },

  backgrounds: {
    title: {
      color: '09090B',
      mesh: [
        { color: '8B5CF6', opacity: 0.06, position: 'top-right' },
        { color: 'EC4899', opacity: 0.04, position: 'center' },
        { color: '3B82F6', opacity: 0.03, position: 'bottom-left' },
      ],
    },
    content: 'FAFAFA',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'diagonal', from: '8B5CF6', to: 'EC4899' },
    accentBar: { type: 'horizontal', from: '8B5CF6', to: '3B82F6' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// SUNRISE BLOOM - Warm optimism
// ============================================================================

const sunrise_bloom_a: Subtheme = {
  id: 'sunrise_bloom_a',
  name: 'Sunrise Bloom - Decision Makers',
  mood: 'vibrant',
  theme: 'sunrise_bloom',
  persona: 'A',
  description: 'Warm dark + amber. EdTech board, impact investor pitch.',

  palette: {
    primary: '1C1917',
    secondary: '292524',
    accent: 'F59E0B',
    background: 'FFFBEB',
    card: 'FFFFFF',
    text: 'FEF3C7',
    textDark: '292524',
    textMuted: 'A8A29E',
    success: '14B8A6',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.25,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.1,
    accentBar: { position: 'left', width: 4, color: 'F59E0B' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
  },

  lines: {
    style: 'minimal',
    weight: 1,
    arrow: 'stealth',
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['F59E0B'],
  },

  backgrounds: {
    title: {
      color: '1C1917',
      gradient: { type: 'vertical', from: '1C1917', to: '44403C' },
    },
    content: 'FFFBEB',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'vertical', from: '1C1917', to: '44403C' },
  },

  density: 'spacious',
  margin: 0.5,
};

const sunrise_bloom_b: Subtheme = {
  id: 'sunrise_bloom_b',
  name: 'Sunrise Bloom - Collaborators',
  mood: 'vibrant',
  theme: 'sunrise_bloom',
  persona: 'B',
  description: 'Warm cream + teal + orange. Program updates, training materials.',

  palette: {
    primary: '92400E',
    secondary: 'D97706',
    accent: '14B8A6',
    background: 'FFFDF0',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '292524',
    textMuted: 'A8A29E',
    success: '14B8A6',
    warning: 'F59E0B',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: '14B8A6' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.1,
    border: { color: 'FDE68A', width: 0.5 },
    accentBar: { position: 'left', width: 3, color: '14B8A6' },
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
    colorCycling: ['14B8A6', 'F59E0B', 'EF4444', 'D97706'],
  },

  backgrounds: {
    title: { color: 'FFFDF0' },
    content: 'FFFDF0',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.4,
};

const sunrise_bloom_c: Subtheme = {
  id: 'sunrise_bloom_c',
  name: 'Sunrise Bloom - External Audiences',
  mood: 'vibrant',
  theme: 'sunrise_bloom',
  persona: 'C',
  description: 'Warm gradient + sunset accent bar. Social impact showcase, TEDx-style.',

  palette: {
    primary: '1C1917',
    secondary: '44403C',
    accent: 'F59E0B',
    accentAlt: 'EF4444',
    background: 'FFFBEB',
    card: 'FFFFFF',
    text: 'FEF3C7',
    textDark: '292524',
    textMuted: 'A8A29E',
    success: '14B8A6',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.88,
    radius: 0.12,
    border: { color: 'F59E0B', width: 0.5 },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.08 },
    E3: { blur: 10, offset: 5, opacity: 0.12, glow: { color: 'F59E0B', blur: 18, opacity: 0.16 } },
  },

  lines: {
    style: 'glow',
    weight: 1.5,
    color: 'F59E0B',
    arrow: 'stealth',
    glow: { color: 'F59E0B', blur: 8, opacity: 0.14 },
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.6,
    colorCycling: ['F59E0B', 'EF4444', '14B8A6', '8B5CF6', 'F97316'],
  },

  backgrounds: {
    title: {
      color: '1C1917',
      gradient: { type: 'vertical', from: '1C1917', to: '44403C' },
      mesh: [{ color: 'F59E0B', opacity: 0.04, position: 'center' }],
    },
    content: 'FFFBEB',
    pattern: 'gradient_sweep',
  },

  gradients: {
    hero: { type: 'vertical', from: '1C1917', to: '44403C' },
    accentBar: { type: 'horizontal', from: 'F59E0B', to: 'EF4444' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// ELECTRIC MINT - Neon fintech
// ============================================================================

const electric_mint_a: Subtheme = {
  id: 'electric_mint_a',
  name: 'Electric Mint - Decision Makers',
  mood: 'vibrant',
  theme: 'electric_mint',
  persona: 'A',
  description: 'Deep forest + bright mint. Fintech board, crypto fund report.',

  palette: {
    primary: '052E16',
    secondary: '14532D',
    accent: '4ADE80',
    background: 'F0FDF4',
    card: 'FFFFFF',
    text: 'DCFCE7',
    textDark: '052E16',
    textMuted: '6B7280',
    success: '4ADE80',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 1.5,
    lineSpacing: 1.25,
    subtitleStyle: {},
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.08,
    accentBar: { position: 'left', width: 4, color: '4ADE80' },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.06 },
    E2: { blur: 8, offset: 4, opacity: 0.08 },
  },

  lines: {
    style: 'minimal',
    weight: 1,
    arrow: 'stealth',
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['4ADE80'],
  },

  backgrounds: {
    title: {
      color: '052E16',
      gradient: { type: 'vertical', from: '031A0D', to: '052E16' },
    },
    content: 'F0FDF4',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'vertical', from: '031A0D', to: '052E16' },
  },

  density: 'spacious',
  margin: 0.5,
};

const electric_mint_b: Subtheme = {
  id: 'electric_mint_b',
  name: 'Electric Mint - Collaborators',
  mood: 'vibrant',
  theme: 'electric_mint',
  persona: 'B',
  description: 'Light mint + grey. Dev team dashboards, API metrics.',

  palette: {
    primary: '14532D',
    secondary: '166534',
    accent: '10B981',
    background: 'ECFDF5',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '052E16',
    textMuted: '6B7280',
    success: '22C55E',
    warning: 'EAB308',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Consolas',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: { color: '10B981' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.06,
    border: { color: 'A7F3D0', width: 0.5 },
  },

  shadows: {
    E1: { blur: 2, offset: 1, opacity: 0.03 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: '10B981',
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.45,
    colorCycling: ['10B981', '22C55E', 'EAB308', 'EF4444'],
  },

  backgrounds: {
    title: { color: 'ECFDF5' },
    content: 'ECFDF5',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.35,
};

const electric_mint_c: Subtheme = {
  id: 'electric_mint_c',
  name: 'Electric Mint - External Audiences',
  mood: 'vibrant',
  theme: 'electric_mint',
  persona: 'C',
  description: 'Black + neon green matrix. Crypto launch, DeFi conference.',

  palette: {
    primary: '020A04',
    secondary: '0A1F0F',
    accent: '4ADE80',
    accentAlt: '22D3EE',
    background: 'F0FDF4',
    card: 'FFFFFF',
    text: 'D1FAE5',
    textDark: '052E16',
    textMuted: '6B7280',
    success: '4ADE80',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.2,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: '4ADE80',
    fillOpacity: 0.95,
    radius: 0.12,
    border: { color: '4ADE80', width: 0.5 },
  },

  shadows: {
    E1: { blur: 4, offset: 2, opacity: 0.08 },
    E3: { blur: 12, offset: 6, opacity: 0.15, glow: { color: '4ADE80', blur: 20, opacity: 0.20 } },
  },

  lines: {
    style: 'glow',
    weight: 2,
    color: '4ADE80',
    arrow: 'stealth',
    glow: { color: '4ADE80', blur: 12, opacity: 0.20 },
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.6,
    colorCycling: ['4ADE80', '22D3EE'],
    gradientColors: ['4ADE80', '22D3EE'],
  },

  backgrounds: {
    title: {
      color: '020A04',
      gradient: { type: 'vertical', from: '020A04', to: '0A1F0F' },
      mesh: [{ color: '4ADE80', opacity: 0.06, position: 'center' }],
    },
    content: 'F0FDF4',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'diagonal', from: '020A04', to: '0A1F0F' },
    accentBar: { type: 'horizontal', from: '4ADE80', to: '22D3EE' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// EXPORT VIBRANT SUBTHEMES
// ============================================================================

export const VIBRANT_SUBTHEMES: SubthemeRegistry = {
  coral_pulse_a,
  coral_pulse_b,
  coral_pulse_c,
  neon_gradient_a,
  neon_gradient_b,
  neon_gradient_c,
  sunrise_bloom_a,
  sunrise_bloom_b,
  sunrise_bloom_c,
  electric_mint_a,
  electric_mint_b,
  electric_mint_c,
};
