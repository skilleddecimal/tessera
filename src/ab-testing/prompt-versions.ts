/**
 * Prompt Version Management
 *
 * Manages different versions of prompts for A/B testing.
 * Each version can have different system prompts, parameters, and configurations.
 */

import { randomUUID } from 'crypto';

export interface PromptVersion {
  id: string;
  name: string;
  description?: string;
  version: string; // Semantic version e.g., "1.0.0"
  createdAt: Date;
  updatedAt: Date;
  status: 'draft' | 'active' | 'archived';

  /** System prompt template */
  systemPrompt: string;

  /** Model parameters */
  modelConfig: ModelConfig;

  /** Template-specific configurations */
  templateOverrides?: Record<string, unknown>;

  /** Tags for categorization */
  tags?: string[];
}

export interface ModelConfig {
  /** Model name/ID */
  model: string;
  /** Maximum tokens */
  maxTokens: number;
  /** Temperature (0-1) */
  temperature: number;
  /** Top-p sampling */
  topP?: number;
  /** Stop sequences */
  stopSequences?: string[];
}

export interface PromptVersionDiff {
  field: string;
  oldValue: unknown;
  newValue: unknown;
}

/**
 * Default system prompts for different strategies
 */
export const DEFAULT_PROMPTS = {
  /** Conservative prompt - prioritizes consistency and safety */
  conservative: `You are an infographic design assistant. Generate structured slide definitions following these guidelines:
- Use established design patterns
- Prioritize readability and clarity
- Maintain consistent spacing and alignment
- Use the provided color palette strictly
- Limit each slide to 8-12 elements maximum
- Follow accessibility guidelines for contrast`,

  /** Creative prompt - allows more visual experimentation */
  creative: `You are an innovative infographic designer. Create visually striking slide definitions:
- Experiment with asymmetric layouts when appropriate
- Use visual hierarchy to guide attention
- Incorporate subtle animations and transitions
- Balance whitespace creatively
- Use color accents strategically for emphasis
- Create memorable visual metaphors`,

  /** Data-focused prompt - optimizes for data visualization */
  dataFocused: `You are a data visualization specialist. Generate infographics optimized for data clarity:
- Prioritize accurate data representation
- Use appropriate chart types for data types
- Include clear labels and legends
- Minimize decorative elements
- Ensure scales are proportional and honest
- Add context and annotations where helpful`,

  /** Minimal prompt - clean, simple designs */
  minimal: `You are a minimalist design specialist. Create clean, focused slide definitions:
- Use maximum whitespace
- Limit colors to 2-3 per slide
- One main message per slide
- Remove all non-essential elements
- Use typography as primary design element
- Embrace simplicity over complexity`,
};

/**
 * Default model configurations
 */
export const DEFAULT_MODEL_CONFIGS: Record<string, ModelConfig> = {
  /** Balanced settings */
  balanced: {
    model: 'claude-sonnet-4-20250514',
    maxTokens: 4096,
    temperature: 0.7,
    topP: 0.9,
  },

  /** Conservative settings - more deterministic */
  conservative: {
    model: 'claude-sonnet-4-20250514',
    maxTokens: 4096,
    temperature: 0.3,
    topP: 0.8,
  },

  /** Creative settings - more variation */
  creative: {
    model: 'claude-sonnet-4-20250514',
    maxTokens: 4096,
    temperature: 0.9,
    topP: 0.95,
  },

  /** Fast settings - smaller model */
  fast: {
    model: 'claude-3-5-haiku-20241022',
    maxTokens: 2048,
    temperature: 0.5,
  },
};

/**
 * Create a new prompt version
 */
export function createPromptVersion(
  name: string,
  systemPrompt: string,
  modelConfig: ModelConfig,
  options: {
    description?: string;
    version?: string;
    templateOverrides?: Record<string, unknown>;
    tags?: string[];
  } = {}
): PromptVersion {
  const now = new Date();

  return {
    id: randomUUID(),
    name,
    description: options.description,
    version: options.version || '1.0.0',
    createdAt: now,
    updatedAt: now,
    status: 'draft',
    systemPrompt,
    modelConfig,
    templateOverrides: options.templateOverrides,
    tags: options.tags,
  };
}

/**
 * Create a version from a preset
 */
export function createFromPreset(
  presetName: keyof typeof DEFAULT_PROMPTS,
  modelConfigName: keyof typeof DEFAULT_MODEL_CONFIGS = 'balanced',
  overrides: Partial<PromptVersion> = {}
): PromptVersion {
  return createPromptVersion(
    overrides.name || `${presetName}-preset`,
    DEFAULT_PROMPTS[presetName],
    DEFAULT_MODEL_CONFIGS[modelConfigName],
    {
      description: overrides.description || `Auto-generated from ${presetName} preset`,
      tags: overrides.tags || [presetName, modelConfigName],
    }
  );
}

/**
 * Clone a prompt version with modifications
 */
export function cloneVersion(
  source: PromptVersion,
  modifications: Partial<Omit<PromptVersion, 'id' | 'createdAt' | 'updatedAt'>>
): PromptVersion {
  const now = new Date();

  return {
    ...source,
    ...modifications,
    id: randomUUID(),
    version: incrementVersion(source.version),
    createdAt: now,
    updatedAt: now,
    status: 'draft',
    modelConfig: {
      ...source.modelConfig,
      ...modifications.modelConfig,
    },
  };
}

/**
 * Increment semantic version
 */
function incrementVersion(version: string): string {
  const parts = version.split('.').map(Number);

  if (parts.length !== 3) {
    return '1.0.0';
  }

  parts[2]++; // Increment patch version

  return parts.join('.');
}

/**
 * Compare two prompt versions
 */
export function compareVersions(
  v1: PromptVersion,
  v2: PromptVersion
): PromptVersionDiff[] {
  const diffs: PromptVersionDiff[] = [];

  if (v1.systemPrompt !== v2.systemPrompt) {
    diffs.push({
      field: 'systemPrompt',
      oldValue: v1.systemPrompt,
      newValue: v2.systemPrompt,
    });
  }

  const configKeys = new Set([
    ...Object.keys(v1.modelConfig),
    ...Object.keys(v2.modelConfig),
  ]) as Set<keyof ModelConfig>;

  for (const key of configKeys) {
    if (v1.modelConfig[key] !== v2.modelConfig[key]) {
      diffs.push({
        field: `modelConfig.${key}`,
        oldValue: v1.modelConfig[key],
        newValue: v2.modelConfig[key],
      });
    }
  }

  return diffs;
}

/**
 * Validate prompt version configuration
 */
export function validatePromptVersion(version: PromptVersion): string[] {
  const errors: string[] = [];

  if (!version.name?.trim()) {
    errors.push('Name is required');
  }

  if (!version.systemPrompt?.trim()) {
    errors.push('System prompt is required');
  }

  if (!version.modelConfig?.model) {
    errors.push('Model must be specified');
  }

  if (version.modelConfig?.temperature < 0 || version.modelConfig?.temperature > 1) {
    errors.push('Temperature must be between 0 and 1');
  }

  if (version.modelConfig?.maxTokens < 1) {
    errors.push('Max tokens must be positive');
  }

  return errors;
}

/**
 * Create experiment variants from prompt versions
 */
export function versionsToVariants(
  versions: PromptVersion[],
  equalWeights: boolean = true
): Array<{
  name: string;
  weight: number;
  config: { promptVersionId: string; modelConfig: ModelConfig };
}> {
  const weight = equalWeights ? 1 / versions.length : undefined;

  return versions.map((v, i) => ({
    name: v.name,
    weight: weight ?? (1 / versions.length),
    config: {
      promptVersionId: v.id,
      modelConfig: v.modelConfig,
    },
  }));
}

/**
 * Merge template overrides with defaults
 */
export function applyTemplateOverrides<T extends Record<string, unknown>>(
  defaults: T,
  overrides?: Record<string, unknown>
): T {
  if (!overrides) return defaults;

  return {
    ...defaults,
    ...overrides,
  } as T;
}
