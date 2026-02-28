/**
 * Technical Mood Subthemes (12 total)
 *
 * Information-dense. Functional color. Monospace accents. Dark themes dominate.
 * Lines and connectors are the primary visual elements. For architecture diagrams,
 * security briefings, and engineering reviews.
 *
 * Themes: cyber_dark, terminal_green, blueprint, data_forge
 * Personas: A (Decision Makers), B (Collaborators), C (External Audiences)
 */

import type { Subtheme, SubthemeRegistry } from './types.js';

// ============================================================================
// CYBER DARK - Security and threat visualization
// ============================================================================

const cyber_dark_a: Subtheme = {
  id: 'cyber_dark_a',
  name: 'Cyber Dark - Decision Makers',
  mood: 'technical',
  theme: 'cyber_dark',
  persona: 'A',
  description: 'Dark navy + teal. CISO board briefing, security posture report.',

  palette: {
    primary: '0A1628',
    secondary: '132240',
    accent: '06B6D4',
    background: '0A1628',
    card: '132240',
    text: 'E2E8F0',
    textDark: 'E2E8F0',
    textMuted: '64748B',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'EF4444',
  },

  typography: {
    headerFont: 'Trebuchet MS',
    bodyFont: 'Calibri',
    charSpacingTitle: 3,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: '132240',
    radius: 0.06,
    border: { color: '1E3A5F', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'glow',
    weight: 1.5,
    color: '06B6D4',
    arrow: 'stealth',
    glow: { color: '06B6D4', blur: 8, opacity: 0.12 },
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.4,
    colorCycling: ['06B6D4', '10B981', 'F59E0B', 'EF4444'],
  },

  backgrounds: {
    title: { color: '0A1628' },
    content: '0A1628',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.45,
};

const cyber_dark_b: Subtheme = {
  id: 'cyber_dark_b',
  name: 'Cyber Dark - Collaborators',
  mood: 'technical',
  theme: 'cyber_dark',
  persona: 'B',
  description: 'Medium navy + multi-color status. SOC team dashboards, incident reviews.',

  palette: {
    primary: '0E1E34',
    secondary: '152B48',
    accent: '38BDF8',
    background: '0E1E34',
    card: '152B48',
    text: 'CBD5E1',
    textDark: 'CBD5E1',
    textMuted: '64748B',
    success: '4ADE80',
    warning: 'FBBF24',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.1,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: '152B48',
    radius: 0.04,
    border: { color: '1E3A5F', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: '38BDF8',
    arrow: 'stealth',
    dash: 'dot',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.4,
    colorCycling: ['4ADE80', 'FBBF24', 'F87171', '38BDF8'],
  },

  backgrounds: {
    title: { color: '0E1E34' },
    content: '0E1E34',
    pattern: 'none',
  },

  gradients: {},

  density: 'compact',
  margin: 0.35,
};

const cyber_dark_c: Subtheme = {
  id: 'cyber_dark_c',
  name: 'Cyber Dark - External Audiences',
  mood: 'technical',
  theme: 'cyber_dark',
  persona: 'C',
  description: 'Deep navy + neon cyan + magenta threat. RSA conference, vendor showcase.',

  palette: {
    primary: '060E1C',
    secondary: '0C1A30',
    accent: '22D3EE',
    accentAlt: 'F472B6',
    background: 'F8FAFC',
    card: '0C1A30',
    text: 'E0F0FF',
    textDark: '060E1C',
    textMuted: '6B8CAE',
    success: '4ADE80',
    danger: 'F87171',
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
    fillOpacity: 0.94,
    radius: 0.1,
    border: { color: '22D3EE', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
    E3: { blur: 12, offset: 6, opacity: 0.15, glow: { color: '22D3EE', blur: 18, opacity: 0.18 } },
  },

  lines: {
    style: 'glow',
    weight: 2,
    color: '22D3EE',
    arrow: 'stealth',
    glow: { color: '22D3EE', blur: 10, opacity: 0.16 },
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.55,
    colorCycling: ['22D3EE', 'F472B6', '4ADE80', 'FBBF24'],
  },

  backgrounds: {
    title: {
      color: '060E1C',
      gradient: { type: 'vertical', from: '060E1C', to: '0C1A30' },
      mesh: [
        { color: '22D3EE', opacity: 0.05, position: 'top-right' },
        { color: 'F472B6', opacity: 0.03, position: 'bottom-left' },
      ],
    },
    content: 'F8FAFC',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'diagonal', from: '060E1C', to: '0C1A30' },
    accentBar: { type: 'horizontal', from: '22D3EE', to: 'F472B6' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// TERMINAL GREEN - Retro hacker aesthetic
// ============================================================================

const terminal_green_a: Subtheme = {
  id: 'terminal_green_a',
  name: 'Terminal Green - Decision Makers',
  mood: 'technical',
  theme: 'terminal_green',
  persona: 'A',
  description: 'Black + phosphor green. CTO report on infrastructure. Retro authority.',

  palette: {
    primary: '0C0C0C',
    secondary: '1A1A1A',
    accent: '00FF88',
    background: '0C0C0C',
    card: '141414',
    text: '00FF88',
    textDark: '00FF88',
    textMuted: '4A7A5A',
    success: '00FF88',
    danger: 'FF4444',
  },

  typography: {
    headerFont: 'Consolas',
    bodyFont: 'Consolas',
    charSpacingTitle: 2,
    lineSpacing: 1.3,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: '0C0C0C',
    radius: 0,
    border: { color: '00FF88', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'glow',
    weight: 1,
    color: '00FF88',
    arrow: 'stealth',
    glow: { color: '00FF88', blur: 6, opacity: 0.15 },
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['00FF88'],
  },

  backgrounds: {
    title: { color: '0C0C0C' },
    content: '0C0C0C',
    pattern: 'dot_grid',
    patternOpacity: 0.015,
  },

  gradients: {},

  density: 'spacious',
  margin: 0.5,
};

const terminal_green_b: Subtheme = {
  id: 'terminal_green_b',
  name: 'Terminal Green - Collaborators',
  mood: 'technical',
  theme: 'terminal_green',
  persona: 'B',
  description: 'Dark grey + dual green. DevOps standups, runbook walkthroughs.',

  palette: {
    primary: '111111',
    secondary: '1C1C1C',
    accent: '00CC66',
    background: '111111',
    card: '1C1C1C',
    text: '00CC66',
    textDark: '00CC66',
    textMuted: '3D7A4A',
    success: '00FF88',
    warning: 'FFD700',
    danger: 'FF4444',
  },

  typography: {
    headerFont: 'Consolas',
    bodyFont: 'Consolas',
    charSpacingTitle: 1,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: '1C1C1C',
    radius: 0.04,
    border: { color: '2A4A2A', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: '00CC66',
    arrow: 'stealth',
    dash: 'dot',
    dividerOpacity: 0.2,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.4,
    colorCycling: ['00FF88', 'FFD700', 'FF4444', '00CC66'],
  },

  backgrounds: {
    title: { color: '111111' },
    content: '111111',
    pattern: 'none',
  },

  gradients: {},

  density: 'compact',
  margin: 0.35,
};

const terminal_green_c: Subtheme = {
  id: 'terminal_green_c',
  name: 'Terminal Green - External Audiences',
  mood: 'technical',
  theme: 'terminal_green',
  persona: 'C',
  description: 'Black + matrix neon + amber. Hacker conference, pen-test showcase.',

  palette: {
    primary: '040804',
    secondary: '0A140A',
    accent: '00FF88',
    accentAlt: 'FFD700',
    background: 'F0FDF4',
    card: '0A140A',
    text: '00FF88',
    textDark: '040804',
    textMuted: '3D7A4A',
    success: '00FF88',
    danger: 'FF4444',
  },

  typography: {
    headerFont: 'Consolas',
    bodyFont: 'Consolas',
    charSpacingTitle: 3,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: '040804',
    radius: 0,
    border: { color: '00FF88', width: 1 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
    E3: { blur: 8, offset: 0, opacity: 0.1, glow: { color: '00FF88', blur: 12, opacity: 0.22 } },
  },

  lines: {
    style: 'glow',
    weight: 2,
    color: '00FF88',
    arrow: 'stealth',
    glow: { color: '00FF88', blur: 12, opacity: 0.22 },
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.5,
    colorCycling: ['00FF88', 'FFD700'],
  },

  backgrounds: {
    title: { color: '040804' },
    content: '040804',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// BLUEPRINT - Architecture diagrams
// ============================================================================

const blueprint_a: Subtheme = {
  id: 'blueprint_a',
  name: 'Blueprint - Decision Makers',
  mood: 'technical',
  theme: 'blueprint',
  persona: 'A',
  description: 'Blueprint blue + white lines. VP Eng presenting architecture to board.',

  palette: {
    primary: '0F1F3D',
    secondary: '162D54',
    accent: 'FFFFFF',
    background: '0F1F3D',
    card: '162D54',
    text: 'FFFFFF',
    textDark: 'FFFFFF',
    textMuted: '7B9EC7',
    success: 'FFFFFF',
    danger: 'FFFFFF',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.25,
    subtitleStyle: {},
  },

  cards: {
    style: 'outlined',
    fill: '0F1F3D',
    radius: 0,
    border: { color: 'FFFFFF', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'minimal',
    weight: 1,
    color: 'FFFFFF',
    arrow: 'stealth',
    dividerOpacity: 0.3,
  },

  icons: {
    shape: 'circle',
    fill: 'ghost',
    size: 0.4,
    colorCycling: ['FFFFFF'],
  },

  backgrounds: {
    title: { color: '0F1F3D' },
    content: '0F1F3D',
    pattern: 'dot_grid',
    patternOpacity: 0.04,
  },

  gradients: {},

  density: 'spacious',
  margin: 0.5,
};

const blueprint_b: Subtheme = {
  id: 'blueprint_b',
  name: 'Blueprint - Collaborators',
  mood: 'technical',
  theme: 'blueprint',
  persona: 'B',
  description: 'Blueprint + colored annotations. Engineering design reviews.',

  palette: {
    primary: '0F1F3D',
    secondary: '162D54',
    accent: 'FFFFFF',
    background: '0F1F3D',
    card: '162D54',
    text: 'FFFFFF',
    textDark: 'FFFFFF',
    textMuted: '7B9EC7',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Consolas',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: '162D54',
    radius: 0.04,
    border: { color: '7B9EC7', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: 'FFFFFF',
    arrow: 'stealth',
    dividerOpacity: 0.25,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.4,
    colorCycling: ['06B6D4', 'F59E0B', '10B981', 'F87171'],
  },

  backgrounds: {
    title: { color: '0F1F3D' },
    content: '0F1F3D',
    pattern: 'dot_grid',
    patternOpacity: 0.03,
  },

  gradients: {},

  density: 'compact',
  margin: 0.35,
};

const blueprint_c: Subtheme = {
  id: 'blueprint_c',
  name: 'Blueprint - External Audiences',
  mood: 'technical',
  theme: 'blueprint',
  persona: 'C',
  description: 'Blueprint + cyan glow lines. Conference architecture talks.',

  palette: {
    primary: '0A1830',
    secondary: '12264A',
    accent: '00D4FF',
    background: 'F0F8FF',
    card: '12264A',
    text: 'E0F0FF',
    textDark: '0A1830',
    textMuted: '6B8EC0',
    success: '10B981',
    danger: 'F87171',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.93,
    radius: 0.08,
    border: { color: '00D4FF', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
    E3: { blur: 8, offset: 0, opacity: 0.1, glow: { color: '00D4FF', blur: 10, opacity: 0.16 } },
  },

  lines: {
    style: 'glow',
    weight: 1.5,
    color: '00D4FF',
    arrow: 'stealth',
    glow: { color: '00D4FF', blur: 10, opacity: 0.16 },
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'circle',
    fill: 'solid',
    size: 0.5,
    colorCycling: ['00D4FF'],
  },

  backgrounds: {
    title: {
      color: '0A1830',
      gradient: { type: 'vertical', from: '0A1830', to: '12264A' },
    },
    content: 'F0F8FF',
    pattern: 'dot_grid',
    patternOpacity: 0.03,
  },

  gradients: {
    hero: { type: 'vertical', from: '0A1830', to: '12264A' },
    accentBar: { type: 'horizontal', from: '00D4FF', to: '00D4FF' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// DATA FORGE - Data pipeline visualization
// ============================================================================

const data_forge_a: Subtheme = {
  id: 'data_forge_a',
  name: 'Data Forge - Decision Makers',
  mood: 'technical',
  theme: 'data_forge',
  persona: 'A',
  description: 'Dark grey + orange. Data strategy board presentation.',

  palette: {
    primary: '1C1C1E',
    secondary: '2C2C2E',
    accent: 'FF6B35',
    background: 'F5F5F5',
    card: '2C2C2E',
    text: 'F5F5F5',
    textDark: '1C1C1E',
    textMuted: '8E8E93',
    success: '30D158',
    danger: 'FF453A',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 1,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: '2C2C2E',
    radius: 0.06,
    border: { color: '3C3C3E', width: 0.5 },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.05 },
  },

  lines: {
    style: 'standard',
    weight: 1.5,
    color: 'FF6B35',
    arrow: 'stealth',
    dividerOpacity: 0.15,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.45,
    colorCycling: ['FF6B35', '30D158', 'FF453A', '8E8E93'],
  },

  backgrounds: {
    title: { color: '1C1C1E' },
    content: 'F5F5F5',
    pattern: 'none',
  },

  gradients: {},

  density: 'spacious',
  margin: 0.45,
};

const data_forge_b: Subtheme = {
  id: 'data_forge_b',
  name: 'Data Forge - Collaborators',
  mood: 'technical',
  theme: 'data_forge',
  persona: 'B',
  description: 'Light grey + orange + blue. Data engineering team standups.',

  palette: {
    primary: '3C3C3E',
    secondary: '636366',
    accent: 'FF6B35',
    accentAlt: '0A84FF',
    background: 'F2F2F7',
    card: 'FFFFFF',
    text: 'FFFFFF',
    textDark: '1C1C1E',
    textMuted: '8E8E93',
    success: '30D158',
    warning: 'FFD60A',
    danger: 'FF453A',
  },

  typography: {
    headerFont: 'Calibri',
    bodyFont: 'Consolas',
    charSpacingTitle: 0,
    lineSpacing: 1.15,
    subtitleStyle: {},
  },

  cards: {
    style: 'solid',
    fill: 'FFFFFF',
    radius: 0.08,
    border: { color: 'D1D1D6', width: 0.5 },
  },

  shadows: {
    E1: { blur: 3, offset: 1, opacity: 0.04 },
  },

  lines: {
    style: 'standard',
    weight: 1,
    color: 'FF6B35',
    arrow: 'stealth',
    dividerOpacity: 0.12,
  },

  icons: {
    shape: 'rounded_square',
    fill: 'solid',
    size: 0.45,
    colorCycling: ['FF6B35', '0A84FF', '30D158', 'FFD60A'],
  },

  backgrounds: {
    title: { color: 'F2F2F7' },
    content: 'F2F2F7',
    pattern: 'dot_grid',
    patternOpacity: 0.02,
  },

  gradients: {},

  density: 'compact',
  margin: 0.35,
};

const data_forge_c: Subtheme = {
  id: 'data_forge_c',
  name: 'Data Forge - External Audiences',
  mood: 'technical',
  theme: 'data_forge',
  persona: 'C',
  description: 'Dark + orange glow pipelines. Data platform conference talk.',

  palette: {
    primary: '121214',
    secondary: '1C1C20',
    accent: 'FF6B35',
    accentAlt: 'BF5AF2',
    background: 'F5F5F5',
    card: '1C1C20',
    text: 'F0F0F0',
    textDark: '121214',
    textMuted: '8E8E93',
    success: '30D158',
    danger: 'FF453A',
  },

  typography: {
    headerFont: 'Arial',
    bodyFont: 'Calibri',
    charSpacingTitle: 2,
    lineSpacing: 1.2,
    subtitleStyle: {},
  },

  cards: {
    style: 'glass',
    fill: 'FFFFFF',
    fillOpacity: 0.93,
    radius: 0.1,
    border: { color: 'FF6B35', width: 0.5 },
  },

  shadows: {
    E1: { blur: 0, offset: 0, opacity: 0 },
    E3: { blur: 12, offset: 6, opacity: 0.15, glow: { color: 'FF6B35', blur: 18, opacity: 0.18 } },
  },

  lines: {
    style: 'glow',
    weight: 2,
    color: 'FF6B35',
    arrow: 'stealth',
    glow: { color: 'FF6B35', blur: 10, opacity: 0.16 },
    dividerOpacity: 0.1,
  },

  icons: {
    shape: 'circle',
    fill: 'gradient',
    size: 0.55,
    colorCycling: ['FF6B35', 'BF5AF2'],
    gradientColors: ['FF6B35', 'BF5AF2'],
  },

  backgrounds: {
    title: {
      color: '121214',
      gradient: { type: 'vertical', from: '121214', to: '1C1C20' },
      mesh: [{ color: 'FF6B35', opacity: 0.05, position: 'center' }],
    },
    content: 'F5F5F5',
    pattern: 'none',
  },

  gradients: {
    hero: { type: 'vertical', from: '121214', to: '1C1C20' },
    accentBar: { type: 'horizontal', from: 'FF6B35', to: 'BF5AF2' },
  },

  density: 'comfortable',
  margin: 0.4,
};

// ============================================================================
// EXPORT TECHNICAL SUBTHEMES
// ============================================================================

export const TECHNICAL_SUBTHEMES: SubthemeRegistry = {
  cyber_dark_a,
  cyber_dark_b,
  cyber_dark_c,
  terminal_green_a,
  terminal_green_b,
  terminal_green_c,
  blueprint_a,
  blueprint_b,
  blueprint_c,
  data_forge_a,
  data_forge_b,
  data_forge_c,
};
