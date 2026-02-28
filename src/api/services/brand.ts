/**
 * Brand Customization Service for InfographAI
 *
 * Manages brand profiles and applies customizations to presentations.
 */

import { randomUUID } from 'crypto';
import type { BrandCustomization } from '../types.js';
import type { PresentationMetadata, ColorPalette } from '../../types/index.js';

interface BrandProfile extends BrandCustomization {
  id: string;
  name: string;
  createdAt: string;
  updatedAt: string;
}

interface BrandConfig {
  /** Maximum number of brand profiles */
  maxProfiles: number;
}

const DEFAULT_CONFIG: BrandConfig = {
  maxProfiles: 100,
};

class BrandService {
  private profiles: Map<string, BrandProfile> = new Map();
  private config: BrandConfig;

  constructor(config: Partial<BrandConfig> = {}) {
    this.config = { ...DEFAULT_CONFIG, ...config };
  }

  /**
   * Create a new brand profile
   */
  async createProfile(
    name: string,
    customization: BrandCustomization
  ): Promise<BrandProfile> {
    if (this.profiles.size >= this.config.maxProfiles) {
      throw new Error('Maximum brand profiles reached');
    }

    const now = new Date().toISOString();
    const profile: BrandProfile = {
      id: randomUUID(),
      name,
      createdAt: now,
      updatedAt: now,
      ...customization,
    };

    this.profiles.set(profile.id, profile);
    return profile;
  }

  /**
   * Get a brand profile by ID
   */
  async getProfile(id: string): Promise<BrandProfile | null> {
    return this.profiles.get(id) || null;
  }

  /**
   * Update a brand profile
   */
  async updateProfile(
    id: string,
    updates: Partial<BrandCustomization>
  ): Promise<BrandProfile | null> {
    const profile = this.profiles.get(id);
    if (!profile) return null;

    Object.assign(profile, updates, {
      updatedAt: new Date().toISOString(),
    });

    return profile;
  }

  /**
   * Delete a brand profile
   */
  async deleteProfile(id: string): Promise<boolean> {
    return this.profiles.delete(id);
  }

  /**
   * List all brand profiles
   */
  async listProfiles(): Promise<BrandProfile[]> {
    return Array.from(this.profiles.values());
  }

  /**
   * Apply brand customization to presentation metadata
   */
  applyToMetadata(
    metadata: PresentationMetadata,
    brand: BrandCustomization
  ): PresentationMetadata {
    const updatedMetadata = { ...metadata };

    // Apply colors to palette
    if (brand.primaryColor || brand.secondaryColor || brand.accentColor || brand.backgroundColor) {
      const updatedPalette: ColorPalette = { ...metadata.palette };

      if (brand.primaryColor) {
        updatedPalette.primary = brand.primaryColor;
      }
      if (brand.secondaryColor) {
        updatedPalette.secondary = brand.secondaryColor;
      }
      if (brand.accentColor) {
        updatedPalette.accent = brand.accentColor;
      }
      if (brand.backgroundColor) {
        updatedPalette.background = brand.backgroundColor;
      }

      updatedMetadata.palette = updatedPalette;
    }

    // Apply fonts
    if (brand.headingFont || brand.bodyFont) {
      updatedMetadata.fonts = {
        header: brand.headingFont || metadata.fonts.header,
        body: brand.bodyFont || metadata.fonts.body,
      };
    }

    // Apply brand tokens
    if (brand.companyName || brand.logo) {
      updatedMetadata.brand_tokens = {
        ...metadata.brand_tokens,
        company_name: brand.companyName || metadata.brand_tokens.company_name,
        logo_url: brand.logo || metadata.brand_tokens.logo_url,
      };
    }

    return updatedMetadata;
  }

  /**
   * Validate brand customization values
   */
  validateCustomization(brand: BrandCustomization): {
    valid: boolean;
    errors: string[];
  } {
    const errors: string[] = [];
    const hexColorRegex = /^#([A-Fa-f0-9]{6}|[A-Fa-f0-9]{3})$/;

    if (brand.primaryColor && !hexColorRegex.test(brand.primaryColor)) {
      errors.push('Invalid primary color format (expected hex like #FF0000)');
    }
    if (brand.secondaryColor && !hexColorRegex.test(brand.secondaryColor)) {
      errors.push('Invalid secondary color format');
    }
    if (brand.accentColor && !hexColorRegex.test(brand.accentColor)) {
      errors.push('Invalid accent color format');
    }
    if (brand.backgroundColor && !hexColorRegex.test(brand.backgroundColor)) {
      errors.push('Invalid background color format');
    }

    return {
      valid: errors.length === 0,
      errors,
    };
  }
}

// Singleton instance
let brandInstance: BrandService | null = null;

export function getBrandService(config?: Partial<BrandConfig>): BrandService {
  if (!brandInstance) {
    brandInstance = new BrandService(config);
  }
  return brandInstance;
}

export function resetBrandService(): void {
  brandInstance = null;
}

export { BrandService, BrandConfig, BrandProfile };
