/**
 * A/B Testing Framework
 *
 * Framework for experimenting with different prompt strategies,
 * template versions, and model configurations.
 *
 * @example
 * ```typescript
 * import {
 *   createExperiment,
 *   createFromPreset,
 *   versionsToVariants,
 *   getDefaultStore,
 * } from './ab-testing/index.js';
 *
 * // Create prompt versions
 * const conservative = createFromPreset('conservative');
 * const creative = createFromPreset('creative');
 *
 * // Create experiment
 * const experiment = createExperiment(
 *   'prompt-strategy-test',
 *   versionsToVariants([conservative, creative]),
 *   { targetSampleSize: 100 }
 * );
 *
 * // Save to store
 * const store = getDefaultStore({ persist: true });
 * store.saveExperiment(experiment);
 *
 * // Assign variant to session
 * const variant = assignVariant(experiment, sessionId);
 *
 * // Record result
 * store.addResult(createResult(
 *   experiment.id,
 *   variant.id,
 *   sessionId,
 *   { qualityScore: 85, renderTimeMs: 1200, ... }
 * ));
 *
 * // Get summary
 * const summary = store.getExperimentSummary(experiment.id);
 * ```
 */

// Experiment management
export {
  createExperiment,
  assignVariant,
  createResult,
  calculateStats,
  summarizeVariant,
  summarizeExperiment,
  isExperimentComplete,
  calculateMinSampleSize,
} from './experiment.js';

export type {
  Experiment,
  ExperimentVariant,
  ExperimentResult,
  ExperimentMetrics,
  ExperimentSummary,
  VariantSummary,
  MetricStats,
} from './experiment.js';

// Prompt version management
export {
  createPromptVersion,
  createFromPreset,
  cloneVersion,
  compareVersions,
  validatePromptVersion,
  versionsToVariants,
  applyTemplateOverrides,
  DEFAULT_PROMPTS,
  DEFAULT_MODEL_CONFIGS,
} from './prompt-versions.js';

export type {
  PromptVersion,
  ModelConfig,
  PromptVersionDiff,
} from './prompt-versions.js';

// Data store
export {
  ABTestingStore,
  getDefaultStore,
  resetDefaultStore,
} from './store.js';

export type {
  StoreConfig,
  StoreSnapshot,
} from './store.js';

import {
  createFromPreset as _createFromPreset,
  versionsToVariants as _versionsToVariants,
  type PromptVersion as _PromptVersion,
} from './prompt-versions.js';
import { createExperiment as _createExperiment } from './experiment.js';
import { getDefaultStore as _getDefaultStore } from './store.js';

/**
 * Quick setup for common A/B testing scenarios
 */
export function quickSetup(options: {
  experimentName: string;
  presets?: Array<'conservative' | 'creative' | 'dataFocused' | 'minimal'>;
  targetSampleSize?: number;
  persist?: boolean;
} = { experimentName: 'default-experiment' }) {
  const presets = options.presets || ['conservative', 'creative'];
  const versions = presets.map((p) => _createFromPreset(p));

  const experiment = _createExperiment(
    options.experimentName,
    _versionsToVariants(versions),
    { targetSampleSize: options.targetSampleSize }
  );

  const store = _getDefaultStore({ persist: options.persist });

  // Save versions and experiment
  for (const version of versions) {
    store.savePromptVersion(version);
  }
  store.saveExperiment(experiment);

  return {
    experiment,
    versions,
    store,
  };
}
