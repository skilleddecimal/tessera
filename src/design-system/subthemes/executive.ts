/**
 * Executive Mood Subthemes
 *
 * Boardroom authority. Dark anchor slides, restrained palettes,
 * serif options, generous whitespace.
 *
 * Themes: Midnight Command, Obsidian Shield, Carbon Slate, Royal Ink
 * × 3 Personas = 12 Subthemes
 */

import type { Subtheme } from './types.js';

// ============================================================================
// MIDNIGHT COMMAND
// Deep navy + cyan. Classic C-suite authority.
// ============================================================================

export const midnight_command_a: Subtheme = {
  id: 'midnight_command_a',
  name: 'Midnight Command — Decision Makers',
  mood: 'executive',
  theme: 'midnight_command',
  persona: 'A',
  description: 'Deep navy + cyan. Board directors, CFO, investors. Maximum restraint.',

  palette: {
    primary: '0B1426',
    secondary: '162040',
    accent: '06B6D4',
    background: 'F8FAFC',
    card: 'FFFFFF',
    text: 'F1F5F9',
    textDark: '1E293B',
    textMuted: '94A3B8',
    success: '10B981',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 1.5,
    charSpacingStats: -2,
    lineSpacing: 1.45,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.08,
    accentBar: { position: 'left', width: 0.05, color: '06B6D4' },
  },

  shadows: {
    E1: { blur: 4, offset: 1, opacity: 0.06 },
    E2: { blur: 8, offset: 3, opacity: 0.08, backing: { blur: 14, offset: 0, opacity: 0.03 } },
    E3: { blur: 6, offset: 0, opacity: 0.10, glow: { color: '06B6D4', blur: 16, opacity: 0.12 } },
  },

  lines: {
    style: 'minimal',
    weight: 0.8,
    arrow: 'stealth',
    arrowSize: 'sm',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['06B6D4', '10B981', '8B5CF6', 'F59E0B'],
    bgOpacity: 0.12,
  },

  backgrounds: {
    title: {
      color: '0B1426',
      gradient: { type: 'vertical', from: '080E1A', to: '0F1D32', slices: 10 },
    },
    content: 'F8FAFC',
    closing: '0B1426',
    pattern: 'none',
    decorations: [
      { type: 'circle', x: 7.5, y: -0.8, w: 4, h: 4, color: '06B6D4', opacity: 0.06 },
      { type: 'line', x: 0, y: 5.565, w: 10, h: 0.06, color: '06B6D4', opacity: 0.4 },
    ],
  },

  gradients: {
    hero: { type: 'vertical', from: '080E1A', to: '0F1D32', slices: 10 },
  },

  density: 'spacious',
  margin: 0.7,
};

export const midnight_command_b: Subtheme = {
  id: 'midnight_command_b',
  name: 'Midnight Command — Collaborators',
  mood: 'executive',
  theme: 'midnight_command',
  persona: 'B',
  description: 'Medium navy + sky blue. Team syncs, roadmap reviews.',

  palette: {
    primary: '1E3A5F',
    secondary: '2563EB',
    accent: '38BDF8',
    background: 'F0F7FF',
    card: 'FFFFFF',
    text: '1E3A5F',
    textDark: '1E293B',
    textMuted: '6B8CAE',
    success: '16A34A',
    danger: 'DC2626',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.35,
    subtitleStyle: { color: '2563EB' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'E2E8F0', width: 0.5 },
    accentBar: { position: 'left', width: 0.05, color: '2563EB' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.05 },
    E2: { blur: 6, offset: 2, opacity: 0.06 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'triangle',
    arrowSize: 'md',
    dash: 'lgDash',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['2563EB', '38BDF8', '1E3A5F', '6B8CAE'],
  },

  backgrounds: {
    title: { color: 'F0F7FF' }, // Light, not dark
    content: 'F0F7FF',
    pattern: 'dot_grid',
    patternOpacity: 0.025,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.6,
};

export const midnight_command_c: Subtheme = {
  id: 'midnight_command_c',
  name: 'Midnight Command — External Audiences',
  mood: 'executive',
  theme: 'midnight_command',
  persona: 'C',
  description: 'Navy + electric cyan gradient. Conference keynote energy.',

  palette: {
    primary: '070D1A',
    secondary: '0E1B33',
    accent: '22D3EE',
    accentAlt: '818CF8',
    background: 'F8FAFC',
    card: 'FFFFFF',
    text: 'F0F8FF',
    textDark: '1E293B',
    textMuted: '94A3B8',
    success: '34D399',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.3,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.9,
    radius: 0.14,
    border: { color: 'FFFFFF', width: 0.5 },
  },

  shadows: {
    E1: { blur: 5, offset: 2, opacity: 0.08 },
    E2: { blur: 10, offset: 4, opacity: 0.10, backing: { blur: 16, offset: 0, opacity: 0.04 } },
    E3: { blur: 8, offset: 0, opacity: 0.12, glow: { color: '22D3EE', blur: 20, opacity: 0.18 } },
  },

  lines: {
    style: 'glow',
    weight: 1.5,
    color: '22D3EE',
    arrow: 'triangle',
    arrowSize: 'md',
    glow: { color: '22D3EE', blur: 8, opacity: 0.14 },
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.6,
    colorCycling: ['22D3EE', '818CF8', '34D399', 'F87171', 'FBBF24'],
    gradientColors: ['22D3EE', '818CF8'],
  },

  backgrounds: {
    title: {
      color: '070D1A',
      gradient: { type: 'diagonal', from: '070D1A', to: '0E1B33', slices: 12 },
      mesh: [
        { color: '22D3EE', opacity: 0.05, position: 'top-right' },
        { color: '818CF8', opacity: 0.03, position: 'bottom-left' },
      ],
    },
    content: 'F8FAFC',
    pattern: 'radial_wash',
  },

  gradients: {
    hero: { type: 'diagonal', from: '070D1A', to: '0E1B33', slices: 12 },
    accentBar: { type: 'horizontal', from: '22D3EE', to: '818CF8' },
    cardFill: true,
  },

  density: 'comfortable',
  margin: 0.5,
};

// ============================================================================
// OBSIDIAN SHIELD
// Black + gold. Ultra-premium authority.
// ============================================================================

export const obsidian_shield_a: Subtheme = {
  id: 'obsidian_shield_a',
  name: 'Obsidian Shield — Decision Makers',
  mood: 'executive',
  theme: 'obsidian_shield',
  persona: 'A',
  description: 'Black + gold. Private banking, wealth management.',

  palette: {
    primary: '0A0A0A',
    secondary: '1A1A1A',
    accent: 'D4A843',
    background: 'FAFAF8',
    card: 'FFFFFF',
    text: 'F5F0E6',
    textDark: '1C1C1C',
    textMuted: '8A8A7A',
    success: '6B8E4E',
    danger: '9B3B3B',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    charSpacingLabels: 4,
    lineSpacing: 1.4,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0,
    border: { color: 'E5E0D5', width: 0.8 },
    accentBar: { position: 'top', width: 0.04, color: 'D4A843' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.05, color: '3D3520' },
    E2: { blur: 6, offset: 2, opacity: 0.07, color: '3D3520' },
  },

  lines: {
    style: 'minimal',
    weight: 0.6,
    color: '8A8A7A',
    arrow: 'stealth',
    arrowSize: 'sm',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['D4A843'], // Single color, no cycling
    bgOpacity: 0.1,
  },

  backgrounds: {
    title: {
      color: '0A0A0A',
      gradient: { type: 'vertical', from: '050505', to: '141414' },
    },
    content: 'FAFAF8',
    closing: '0A0A0A',
    pattern: 'none',
    decorations: [
      { type: 'line', x: 0.6, y: 0.5, w: 3.5, h: 0.01, color: 'D4A843', opacity: 0.25 },
    ],
  },

  gradients: {
    hero: { type: 'vertical', from: '050505', to: '141414' },
  },

  density: 'spacious',
  margin: 0.7,
};

export const obsidian_shield_b: Subtheme = {
  id: 'obsidian_shield_b',
  name: 'Obsidian Shield — Collaborators',
  mood: 'executive',
  theme: 'obsidian_shield',
  persona: 'B',
  description: 'Warm charcoal + amber. Internal operations, portfolio reviews.',

  palette: {
    primary: '3D3520',
    secondary: '5C4A2E',
    accent: 'B8860B',
    background: 'FBF9F4',
    card: 'FFFFFF',
    text: '3D3520',
    textDark: '1C1C1C',
    textMuted: 'A09080',
    success: '6B8E4E',
    danger: '9B3B3B',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.35,
    subtitleStyle: { color: 'B8860B' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.06,
    border: { color: 'E8E0D0', width: 0.5 },
    accentBar: { position: 'left', width: 0.05, color: 'B8860B' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04, color: '3D3520' },
    E2: { blur: 5, offset: 2, opacity: 0.05, color: '3D3520' },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: 'A09080',
    arrow: 'triangle',
    arrowSize: 'md',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['B8860B', '6B8E4E', '5C4A2E', 'A09080'],
  },

  backgrounds: {
    title: { color: 'FBF9F4' },
    content: 'FBF9F4',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.6,
};

export const obsidian_shield_c: Subtheme = {
  id: 'obsidian_shield_c',
  name: 'Obsidian Shield — External Audiences',
  mood: 'executive',
  theme: 'obsidian_shield',
  persona: 'C',
  description: 'Black + rose gold + champagne. Luxury event keynotes.',

  palette: {
    primary: '080808',
    secondary: '141414',
    accent: 'E8A87C',
    accentAlt: 'C9B037',
    background: 'FAF8F5',
    card: 'FFFFFF',
    text: 'F5EDE4',
    textDark: '1C1C1C',
    textMuted: '9A8E82',
    success: '7BAE7B',
    danger: 'C75050',
  },

  typography: {
    headerFont: 'Georgia',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.35,
    subtitleStyle: { bold: true, italic: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.92,
    radius: 0.12,
    border: { color: 'E8A87C', width: 0.5 },
  },

  shadows: {
    E1: { blur: 4, offset: 0, opacity: 0.06, color: '3D3520' },
    E3: { blur: 8, offset: 0, opacity: 0.1, glow: { color: 'E8A87C', blur: 16, opacity: 0.14 } },
  },

  lines: {
    style: 'glow',
    weight: 1.2,
    color: 'E8A87C',
    arrow: 'triangle',
    arrowSize: 'md',
    glow: { color: 'E8A87C', blur: 6, opacity: 0.12 },
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.55,
    colorCycling: ['E8A87C', 'C9B037'],
    gradientColors: ['E8A87C', 'C9B037'],
  },

  backgrounds: {
    title: {
      color: '080808',
      gradient: { type: 'vertical', from: '080808', to: '141414' },
      mesh: [{ color: 'E8A87C', opacity: 0.04, position: 'center' }],
    },
    content: 'FAF8F5',
    pattern: 'radial_wash',
  },

  gradients: {
    hero: { type: 'vertical', from: '080808', to: '141414' },
    accentBar: { type: 'horizontal', from: 'E8A87C', to: 'C9B037' },
    cardFill: true,
  },

  density: 'comfortable',
  margin: 0.5,
};

// ============================================================================
// CARBON SLATE
// Charcoal + sky blue. Modern corporate gravitas.
// ============================================================================

export const carbon_slate_a: Subtheme = {
  id: 'carbon_slate_a',
  name: 'Carbon Slate — Decision Makers',
  mood: 'executive',
  theme: 'carbon_slate',
  persona: 'A',
  description: 'Charcoal + sky blue. Think Accenture Strategy.',

  palette: {
    primary: '1E2A38',
    secondary: '2D3E50',
    accent: '0EA5E9',
    background: 'F4F6F8',
    card: 'FFFFFF',
    text: 'ECF0F4',
    textDark: '2D3E50',
    textMuted: '7B8FA0',
    success: '059669',
    danger: 'DC2626',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.4,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'elevated',
    fill: 'FFFFFF',
    radius: 0.1,
    accentBar: { position: 'left', width: 0.05, color: '0EA5E9' },
  },

  shadows: {
    E1: { blur: 4, offset: 1, opacity: 0.06 },
    E2: { blur: 8, offset: 3, opacity: 0.08, backing: { blur: 12, offset: 0, opacity: 0.03 } },
  },

  lines: {
    style: 'minimal',
    weight: 0.8,
    arrow: 'stealth',
    arrowSize: 'sm',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.45,
    colorCycling: ['0EA5E9'],
    bgOpacity: 0.1,
  },

  backgrounds: {
    title: {
      color: '1E2A38',
      gradient: { type: 'vertical', from: '1A2430', to: '2A3A4E' },
    },
    content: 'F4F6F8',
    closing: '1E2A38',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'vertical', from: '1A2430', to: '2A3A4E' },
  },

  density: 'spacious',
  margin: 0.7,
};

export const carbon_slate_b: Subtheme = {
  id: 'carbon_slate_b',
  name: 'Carbon Slate — Collaborators',
  mood: 'executive',
  theme: 'carbon_slate',
  persona: 'B',
  description: 'Steel grey + teal. Team dashboards, sprint reviews.',

  palette: {
    primary: '334155',
    secondary: '475569',
    accent: '14B8A6',
    background: 'F1F5F9',
    card: 'FFFFFF',
    text: '334155',
    textDark: '1E293B',
    textMuted: '94A3B8',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.35,
    subtitleStyle: { color: '14B8A6' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'CBD5E1', width: 0.5 },
    accentBar: { position: 'left', width: 0.05, color: '14B8A6' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
    E2: { blur: 5, offset: 2, opacity: 0.06 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    arrow: 'triangle',
    arrowSize: 'md',
    dash: 'lgDash',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['14B8A6', '10B981', 'F59E0B', 'EF4444'], // Status colors
  },

  backgrounds: {
    title: { color: 'F1F5F9' },
    content: 'F1F5F9',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.6,
};

export const carbon_slate_c: Subtheme = {
  id: 'carbon_slate_c',
  name: 'Carbon Slate — External Audiences',
  mood: 'executive',
  theme: 'carbon_slate',
  persona: 'C',
  description: 'Dark slate + electric blue + violet. Tech conference impact.',

  palette: {
    primary: '141E2B',
    secondary: '1E2E40',
    accent: '3B82F6',
    accentAlt: 'A78BFA',
    background: 'F8FAFC',
    card: 'FFFFFF',
    text: 'E8EDF4',
    textDark: '1E293B',
    textMuted: '8094AA',
    success: '34D399',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.3,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.9,
    radius: 0.14,
    border: { color: '3B82F6', width: 0.5 },
  },

  shadows: {
    E1: { blur: 5, offset: 2, opacity: 0.08 },
    E3: { blur: 8, offset: 0, opacity: 0.12, glow: { color: '3B82F6', blur: 18, opacity: 0.16 } },
  },

  lines: {
    style: 'glow',
    weight: 1.5,
    color: '3B82F6',
    arrow: 'triangle',
    arrowSize: 'md',
    glow: { color: '3B82F6', blur: 8, opacity: 0.12 },
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.6,
    colorCycling: ['3B82F6', 'A78BFA', '34D399', 'F87171', 'FBBF24'],
    gradientColors: ['3B82F6', 'A78BFA'],
  },

  backgrounds: {
    title: {
      color: '141E2B',
      gradient: { type: 'diagonal', from: '141E2B', to: '1E2E40' },
      mesh: [
        { color: '3B82F6', opacity: 0.05, position: 'top-right' },
        { color: 'A78BFA', opacity: 0.03, position: 'bottom-left' },
      ],
    },
    content: 'F8FAFC',
    pattern: 'gradient_sweep',
  },

  gradients: {
    hero: { type: 'diagonal', from: '141E2B', to: '1E2E40' },
    accentBar: { type: 'horizontal', from: '3B82F6', to: 'A78BFA' },
    cardFill: true,
    iconBg: true,
  },

  density: 'comfortable',
  margin: 0.5,
};

// ============================================================================
// ROYAL INK
// Deep indigo + copper. Luxury corporate boardroom.
// ============================================================================

export const royal_ink_a: Subtheme = {
  id: 'royal_ink_a',
  name: 'Royal Ink — Decision Makers',
  mood: 'executive',
  theme: 'royal_ink',
  persona: 'A',
  description: 'Deep indigo + copper. Think LVMH, Hermès.',

  palette: {
    primary: '1A1040',
    secondary: '2A1F5E',
    accent: 'C07A4E',
    background: 'FAF8F5',
    card: 'FFFFFF',
    text: 'EDE8F5',
    textDark: '2A1F3E',
    textMuted: '9088A8',
    success: '5B8C5A',
    danger: 'A03030',
  },

  typography: {
    headerFont: 'Palatino Linotype',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    charSpacingLabels: 5,
    lineSpacing: 1.4,
    subtitleStyle: { italic: true },
  },

  cards: {
    style: 'outlined',
    fill: 'FFFFFF',
    radius: 0,
    border: { color: 'C07A4E', width: 0.5 },
    accentBar: { position: 'top', width: 0.03, color: 'C07A4E' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.05, color: '2A1F3E' },
    E2: { blur: 6, offset: 2, opacity: 0.07, color: '2A1F3E' },
  },

  lines: {
    style: 'minimal',
    weight: 0.6,
    color: '9088A8',
    arrow: 'stealth',
    arrowSize: 'sm',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'squircle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['C07A4E'],
    bgOpacity: 0.1,
  },

  backgrounds: {
    title: {
      color: '1A1040',
      gradient: { type: 'diagonal', from: '120A30', to: '1E1450' },
    },
    content: 'FAF8F5',
    closing: '1A1040',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'diagonal', from: '120A30', to: '1E1450' },
  },

  density: 'spacious',
  margin: 0.7,
};

export const royal_ink_b: Subtheme = {
  id: 'royal_ink_b',
  name: 'Royal Ink — Collaborators',
  mood: 'executive',
  theme: 'royal_ink',
  persona: 'B',
  description: 'Soft lavender + muted copper. Internal luxury brand operations.',

  palette: {
    primary: '4A4070',
    secondary: '6B5B95',
    accent: 'B87333',
    background: 'F8F6FB',
    card: 'FFFFFF',
    text: '4A4070',
    textDark: '2A1F3E',
    textMuted: '9088A8',
    success: '5B8C5A',
    danger: 'A03030',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 0,
    lineSpacing: 1.35,
    subtitleStyle: { color: 'B87333' },
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'E8E4F0', width: 0.5 },
    accentBar: { position: 'left', width: 0.05, color: 'B87333' },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04, color: '4A4070' },
    E2: { blur: 5, offset: 2, opacity: 0.05, color: '4A4070' },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: '9088A8',
    arrow: 'triangle',
    arrowSize: 'md',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['B87333', '6B5B95', '5B8C5A', '9088A8'],
  },

  backgrounds: {
    title: { color: 'F8F6FB' },
    content: 'F8F6FB',
    pattern: 'none',
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.6,
};

export const royal_ink_c: Subtheme = {
  id: 'royal_ink_c',
  name: 'Royal Ink — External Audiences',
  mood: 'executive',
  theme: 'royal_ink',
  persona: 'C',
  description: 'Deep indigo + copper + gold. Luxury brand keynotes.',

  palette: {
    primary: '0E0825',
    secondary: '1A1040',
    accent: 'D4883A',
    accentAlt: 'C9B037',
    background: 'FAF8F5',
    card: 'FFFFFF',
    text: 'F0EAF8',
    textDark: '2A1F3E',
    textMuted: '9088A8',
    success: '5B8C5A',
    danger: 'A03030',
  },

  typography: {
    headerFont: 'Palatino Linotype',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.3,
    subtitleStyle: { bold: true },
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.9,
    radius: 0.12,
    border: { color: 'D4883A', width: 0.5 },
  },

  shadows: {
    E1: { blur: 5, offset: 2, opacity: 0.08, color: '2A1F3E' },
    E3: { blur: 8, offset: 0, opacity: 0.12, glow: { color: 'D4883A', blur: 16, opacity: 0.14 } },
  },

  lines: {
    style: 'glow',
    weight: 1.2,
    color: 'D4883A',
    arrow: 'triangle',
    arrowSize: 'md',
    glow: { color: 'D4883A', blur: 6, opacity: 0.12 },
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.55,
    colorCycling: ['D4883A', 'C9B037'],
    gradientColors: ['D4883A', 'C9B037'],
  },

  backgrounds: {
    title: {
      color: '0E0825',
      gradient: { type: 'diagonal', from: '0E0825', to: '1A1040' },
      mesh: [{ color: 'D4883A', opacity: 0.04, position: 'center' }],
    },
    content: 'FAF8F5',
    pattern: 'radial_wash',
  },

  gradients: {
    hero: { type: 'diagonal', from: '0E0825', to: '1A1040' },
    accentBar: { type: 'horizontal', from: 'D4883A', to: 'C9B037' },
    cardFill: true,
  },

  density: 'comfortable',
  margin: 0.5,
};

// Export all executive subthemes
export const EXECUTIVE_SUBTHEMES = {
  midnight_command_a,
  midnight_command_b,
  midnight_command_c,
  obsidian_shield_a,
  obsidian_shield_b,
  obsidian_shield_c,
  carbon_slate_a,
  carbon_slate_b,
  carbon_slate_c,
  royal_ink_a,
  royal_ink_b,
  royal_ink_c,
};
