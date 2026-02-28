/**
 * A/B Testing Data Store
 *
 * In-memory store with optional persistence for experiments and results.
 * Can be extended to use Redis, PostgreSQL, or other backends.
 */

import { writeFile, readFile, mkdir } from 'fs/promises';
import { existsSync } from 'fs';
import { join, dirname } from 'path';
import type {
  Experiment,
  ExperimentResult,
  ExperimentSummary,
} from './experiment.js';
import type { PromptVersion } from './prompt-versions.js';
import { summarizeExperiment, isExperimentComplete } from './experiment.js';

export interface StoreConfig {
  /** Enable file-based persistence */
  persist?: boolean;
  /** Directory for persistence files */
  persistDir?: string;
  /** Auto-save interval in milliseconds */
  autoSaveInterval?: number;
}

export interface StoreSnapshot {
  experiments: Experiment[];
  results: ExperimentResult[];
  promptVersions: PromptVersion[];
  savedAt: string;
}

/**
 * A/B Testing data store
 */
export class ABTestingStore {
  private experiments: Map<string, Experiment> = new Map();
  private results: Map<string, ExperimentResult[]> = new Map();
  private promptVersions: Map<string, PromptVersion> = new Map();
  private config: StoreConfig;
  private autoSaveTimer?: NodeJS.Timeout;
  private dirty: boolean = false;

  constructor(config: StoreConfig = {}) {
    this.config = {
      persist: false,
      persistDir: './.ab-testing-data',
      autoSaveInterval: 60000, // 1 minute
      ...config,
    };

    if (this.config.persist && this.config.autoSaveInterval) {
      this.startAutoSave();
    }
  }

  // ==================== Experiments ====================

  /**
   * Save an experiment
   */
  saveExperiment(experiment: Experiment): void {
    this.experiments.set(experiment.id, experiment);
    this.dirty = true;
  }

  /**
   * Get an experiment by ID
   */
  getExperiment(id: string): Experiment | undefined {
    return this.experiments.get(id);
  }

  /**
   * Get all experiments
   */
  getAllExperiments(): Experiment[] {
    return Array.from(this.experiments.values());
  }

  /**
   * Get experiments by status
   */
  getExperimentsByStatus(status: Experiment['status']): Experiment[] {
    return this.getAllExperiments().filter(e => e.status === status);
  }

  /**
   * Update experiment status
   */
  updateExperimentStatus(
    id: string,
    status: Experiment['status']
  ): Experiment | undefined {
    const experiment = this.experiments.get(id);
    if (!experiment) return undefined;

    const updated: Experiment = {
      ...experiment,
      status,
      updatedAt: new Date(),
      startDate: status === 'running' && !experiment.startDate ? new Date() : experiment.startDate,
      endDate: status === 'completed' ? new Date() : experiment.endDate,
    };

    this.experiments.set(id, updated);
    this.dirty = true;

    return updated;
  }

  /**
   * Delete an experiment
   */
  deleteExperiment(id: string): boolean {
    const deleted = this.experiments.delete(id);
    if (deleted) {
      this.results.delete(id);
      this.dirty = true;
    }
    return deleted;
  }

  // ==================== Results ====================

  /**
   * Add a result
   */
  addResult(result: ExperimentResult): void {
    const experimentResults = this.results.get(result.experimentId) || [];
    experimentResults.push(result);
    this.results.set(result.experimentId, experimentResults);
    this.dirty = true;

    // Check if experiment is complete
    const experiment = this.experiments.get(result.experimentId);
    if (experiment && isExperimentComplete(experiment, experimentResults)) {
      this.updateExperimentStatus(result.experimentId, 'completed');
    }
  }

  /**
   * Get results for an experiment
   */
  getResults(experimentId: string): ExperimentResult[] {
    return this.results.get(experimentId) || [];
  }

  /**
   * Get results for a specific variant
   */
  getVariantResults(experimentId: string, variantId: string): ExperimentResult[] {
    return this.getResults(experimentId).filter(r => r.variantId === variantId);
  }

  /**
   * Get result count
   */
  getResultCount(experimentId: string): number {
    return this.getResults(experimentId).length;
  }

  /**
   * Get experiment summary
   */
  getExperimentSummary(experimentId: string): ExperimentSummary | undefined {
    const experiment = this.experiments.get(experimentId);
    if (!experiment) return undefined;

    const results = this.getResults(experimentId);
    return summarizeExperiment(experiment, results);
  }

  // ==================== Prompt Versions ====================

  /**
   * Save a prompt version
   */
  savePromptVersion(version: PromptVersion): void {
    this.promptVersions.set(version.id, version);
    this.dirty = true;
  }

  /**
   * Get a prompt version
   */
  getPromptVersion(id: string): PromptVersion | undefined {
    return this.promptVersions.get(id);
  }

  /**
   * Get all prompt versions
   */
  getAllPromptVersions(): PromptVersion[] {
    return Array.from(this.promptVersions.values());
  }

  /**
   * Get prompt versions by status
   */
  getPromptVersionsByStatus(status: PromptVersion['status']): PromptVersion[] {
    return this.getAllPromptVersions().filter(v => v.status === status);
  }

  /**
   * Get prompt versions by tag
   */
  getPromptVersionsByTag(tag: string): PromptVersion[] {
    return this.getAllPromptVersions().filter(
      v => v.tags?.includes(tag)
    );
  }

  /**
   * Update prompt version status
   */
  updatePromptVersionStatus(
    id: string,
    status: PromptVersion['status']
  ): PromptVersion | undefined {
    const version = this.promptVersions.get(id);
    if (!version) return undefined;

    const updated: PromptVersion = {
      ...version,
      status,
      updatedAt: new Date(),
    };

    this.promptVersions.set(id, updated);
    this.dirty = true;

    return updated;
  }

  /**
   * Delete a prompt version
   */
  deletePromptVersion(id: string): boolean {
    const deleted = this.promptVersions.delete(id);
    if (deleted) {
      this.dirty = true;
    }
    return deleted;
  }

  // ==================== Persistence ====================

  /**
   * Save store to disk
   */
  async save(): Promise<void> {
    if (!this.config.persist || !this.config.persistDir) return;

    const snapshot: StoreSnapshot = {
      experiments: this.getAllExperiments(),
      results: Array.from(this.results.entries()).flatMap(([_, results]) => results),
      promptVersions: this.getAllPromptVersions(),
      savedAt: new Date().toISOString(),
    };

    const filePath = join(this.config.persistDir, 'ab-testing-store.json');

    // Ensure directory exists
    const dir = dirname(filePath);
    if (!existsSync(dir)) {
      await mkdir(dir, { recursive: true });
    }

    await writeFile(filePath, JSON.stringify(snapshot, null, 2));
    this.dirty = false;
  }

  /**
   * Load store from disk
   */
  async load(): Promise<void> {
    if (!this.config.persist || !this.config.persistDir) return;

    const filePath = join(this.config.persistDir, 'ab-testing-store.json');

    if (!existsSync(filePath)) return;

    try {
      const content = await readFile(filePath, 'utf-8');
      const snapshot: StoreSnapshot = JSON.parse(content);

      // Restore experiments
      this.experiments.clear();
      for (const exp of snapshot.experiments) {
        this.experiments.set(exp.id, {
          ...exp,
          createdAt: new Date(exp.createdAt),
          updatedAt: new Date(exp.updatedAt),
          startDate: exp.startDate ? new Date(exp.startDate) : undefined,
          endDate: exp.endDate ? new Date(exp.endDate) : undefined,
        });
      }

      // Restore results (grouped by experiment)
      this.results.clear();
      for (const result of snapshot.results) {
        const experimentResults = this.results.get(result.experimentId) || [];
        experimentResults.push({
          ...result,
          timestamp: new Date(result.timestamp),
        });
        this.results.set(result.experimentId, experimentResults);
      }

      // Restore prompt versions
      this.promptVersions.clear();
      for (const version of snapshot.promptVersions) {
        this.promptVersions.set(version.id, {
          ...version,
          createdAt: new Date(version.createdAt),
          updatedAt: new Date(version.updatedAt),
        });
      }

      this.dirty = false;
    } catch (error) {
      console.error('Failed to load A/B testing store:', error);
    }
  }

  /**
   * Start auto-save timer
   */
  private startAutoSave(): void {
    if (this.autoSaveTimer) return;

    this.autoSaveTimer = setInterval(async () => {
      if (this.dirty) {
        await this.save();
      }
    }, this.config.autoSaveInterval);
  }

  /**
   * Stop auto-save timer
   */
  stopAutoSave(): void {
    if (this.autoSaveTimer) {
      clearInterval(this.autoSaveTimer);
      this.autoSaveTimer = undefined;
    }
  }

  /**
   * Clear all data
   */
  clear(): void {
    this.experiments.clear();
    this.results.clear();
    this.promptVersions.clear();
    this.dirty = true;
  }

  /**
   * Get store statistics
   */
  getStats(): {
    experimentCount: number;
    resultCount: number;
    promptVersionCount: number;
    activeExperiments: number;
  } {
    return {
      experimentCount: this.experiments.size,
      resultCount: Array.from(this.results.values()).reduce((sum, r) => sum + r.length, 0),
      promptVersionCount: this.promptVersions.size,
      activeExperiments: this.getExperimentsByStatus('running').length,
    };
  }
}

/**
 * Default store instance
 */
let defaultStore: ABTestingStore | undefined;

/**
 * Get or create the default store
 */
export function getDefaultStore(config?: StoreConfig): ABTestingStore {
  if (!defaultStore) {
    defaultStore = new ABTestingStore(config);
  }
  return defaultStore;
}

/**
 * Reset the default store (mainly for testing)
 */
export function resetDefaultStore(): void {
  if (defaultStore) {
    defaultStore.stopAutoSave();
    defaultStore = undefined;
  }
}
