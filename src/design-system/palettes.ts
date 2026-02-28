import type { ColorPalette } from '../types/index.js';

/**
 * Complete color palettes for different moods and domains.
 * Each palette contains all 10 required color slots.
 */
export const PALETTES: Record<string, ColorPalette> = {
  midnight_executive: {
    primary: '0B1426',
    secondary: '162040',
    accent: '06B6D4',
    background: '0B1426',
    cardBg: '162040',
    text: 'FFFFFF',
    textMuted: '94A3B8',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'EF4444',
  },

  forest_moss: {
    primary: '1A2F23',
    secondary: '2D4A3E',
    accent: '4ADE80',
    background: '1A2F23',
    cardBg: '2D4A3E',
    text: 'F0FDF4',
    textMuted: '86EFAC',
    success: '22C55E',
    warning: 'FCD34D',
    danger: 'F87171',
  },

  coral_energy: {
    primary: '1F1F1F',
    secondary: '2D2D2D',
    accent: 'F97316',
    background: '1F1F1F',
    cardBg: '2D2D2D',
    text: 'FFFFFF',
    textMuted: 'A3A3A3',
    success: '34D399',
    warning: 'FBBF24',
    danger: 'FB7185',
  },

  ocean_depth: {
    primary: '0C1929',
    secondary: '1E3A5F',
    accent: '0EA5E9',
    background: '0C1929',
    cardBg: '1E3A5F',
    text: 'F0F9FF',
    textMuted: '7DD3FC',
    success: '2DD4BF',
    warning: 'FCD34D',
    danger: 'F87171',
  },

  slate_professional: {
    primary: 'F8FAFC',
    secondary: 'E2E8F0',
    accent: '3B82F6',
    background: 'F8FAFC',
    cardBg: 'FFFFFF',
    text: '1E293B',
    textMuted: '64748B',
    success: '22C55E',
    warning: 'F59E0B',
    danger: 'EF4444',
  },

  arctic_clean: {
    primary: 'FFFFFF',
    secondary: 'F1F5F9',
    accent: '14B8A6',
    background: 'FFFFFF',
    cardBg: 'F8FAFC',
    text: '0F172A',
    textMuted: '475569',
    success: '10B981',
    warning: 'F59E0B',
    danger: 'EF4444',
  },

  sunset_warm: {
    primary: '1C1917',
    secondary: '292524',
    accent: 'FB923C',
    background: '1C1917',
    cardBg: '292524',
    text: 'FEF3C7',
    textMuted: 'D6D3D1',
    success: '84CC16',
    warning: 'FBBF24',
    danger: 'F87171',
  },

  royal_purple: {
    primary: '1E1B4B',
    secondary: '312E81',
    accent: 'A78BFA',
    background: '1E1B4B',
    cardBg: '312E81',
    text: 'F5F3FF',
    textMuted: 'C4B5FD',
    success: '34D399',
    warning: 'FCD34D',
    danger: 'FB7185',
  },

  earth_tone: {
    primary: '1C1917',
    secondary: '44403C',
    accent: 'D97706',
    background: '1C1917',
    cardBg: '44403C',
    text: 'FAFAF9',
    textMuted: 'A8A29E',
    success: '65A30D',
    warning: 'EAB308',
    danger: 'DC2626',
  },

  neon_tech: {
    primary: '09090B',
    secondary: '18181B',
    accent: '22D3EE',
    background: '09090B',
    cardBg: '18181B',
    text: 'FAFAFA',
    textMuted: '71717A',
    success: '4ADE80',
    warning: 'FACC15',
    danger: 'F43F5E',
  },
} as const;

/**
 * Get a palette by name with fallback to midnight_executive.
 */
export function getPalette(name: string): ColorPalette {
  return PALETTES[name] || PALETTES.midnight_executive;
}

/**
 * Domain-to-palette mapping for automatic selection.
 */
export const DOMAIN_PALETTES: Record<string, string> = {
  cybersecurity: 'midnight_executive',
  finance: 'slate_professional',
  marketing: 'coral_energy',
  engineering: 'neon_tech',
  healthcare: 'arctic_clean',
  education: 'ocean_depth',
  legal: 'slate_professional',
  hr: 'forest_moss',
  sales: 'sunset_warm',
  product: 'royal_purple',
} as const;
