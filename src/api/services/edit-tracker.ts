/**
 * Edit Tracking Service for InfographAI
 *
 * Tracks user edits to generated presentations for analytics and undo/redo.
 */

import { randomUUID } from 'crypto';
import type { EditTrackingEntry } from '../types.js';

interface EditTrackerConfig {
  /** Maximum edits to store per job */
  maxEditsPerJob: number;
  /** Whether to persist edits */
  persist: boolean;
}

const DEFAULT_CONFIG: EditTrackerConfig = {
  maxEditsPerJob: 1000,
  persist: false,
};

class EditTracker {
  private edits: Map<string, EditTrackingEntry[]> = new Map();
  private config: EditTrackerConfig;

  constructor(config: Partial<EditTrackerConfig> = {}) {
    this.config = { ...DEFAULT_CONFIG, ...config };
  }

  /**
   * Record an edit
   */
  async recordEdit(
    jobId: string,
    edit: Omit<EditTrackingEntry, 'id' | 'jobId' | 'timestamp'>
  ): Promise<EditTrackingEntry> {
    const entry: EditTrackingEntry = {
      id: randomUUID(),
      jobId,
      timestamp: new Date().toISOString(),
      ...edit,
    };

    let jobEdits = this.edits.get(jobId);
    if (!jobEdits) {
      jobEdits = [];
      this.edits.set(jobId, jobEdits);
    }

    jobEdits.push(entry);

    // Trim if over limit
    if (jobEdits.length > this.config.maxEditsPerJob) {
      jobEdits.shift();
    }

    return entry;
  }

  /**
   * Get all edits for a job
   */
  async getEdits(
    jobId: string,
    options: {
      slideIndex?: number;
      editType?: EditTrackingEntry['editType'];
      limit?: number;
      offset?: number;
    } = {}
  ): Promise<EditTrackingEntry[]> {
    let edits = this.edits.get(jobId) || [];

    if (options.slideIndex !== undefined) {
      edits = edits.filter(e => e.slideIndex === options.slideIndex);
    }

    if (options.editType) {
      edits = edits.filter(e => e.editType === options.editType);
    }

    const offset = options.offset || 0;
    const limit = options.limit || 100;

    return edits.slice(offset, offset + limit);
  }

  /**
   * Get edit history summary for a job
   */
  async getEditSummary(jobId: string): Promise<{
    totalEdits: number;
    byType: Record<string, number>;
    bySlide: Record<number, number>;
    firstEdit: string | null;
    lastEdit: string | null;
  }> {
    const edits = this.edits.get(jobId) || [];

    const byType: Record<string, number> = {};
    const bySlide: Record<number, number> = {};

    for (const edit of edits) {
      byType[edit.editType] = (byType[edit.editType] || 0) + 1;
      bySlide[edit.slideIndex] = (bySlide[edit.slideIndex] || 0) + 1;
    }

    return {
      totalEdits: edits.length,
      byType,
      bySlide,
      firstEdit: edits.length > 0 ? edits[0].timestamp : null,
      lastEdit: edits.length > 0 ? edits[edits.length - 1].timestamp : null,
    };
  }

  /**
   * Undo the last edit for a job
   */
  async undoLastEdit(jobId: string): Promise<EditTrackingEntry | null> {
    const edits = this.edits.get(jobId);
    if (!edits || edits.length === 0) {
      return null;
    }

    return edits.pop() || null;
  }

  /**
   * Clear edits for a job
   */
  async clearEdits(jobId: string): Promise<number> {
    const edits = this.edits.get(jobId);
    const count = edits?.length || 0;
    this.edits.delete(jobId);
    return count;
  }

  /**
   * Get global statistics
   */
  getStats(): {
    totalJobs: number;
    totalEdits: number;
    avgEditsPerJob: number;
  } {
    let totalEdits = 0;
    for (const edits of this.edits.values()) {
      totalEdits += edits.length;
    }

    return {
      totalJobs: this.edits.size,
      totalEdits,
      avgEditsPerJob: this.edits.size > 0 ? totalEdits / this.edits.size : 0,
    };
  }
}

// Singleton instance
let trackerInstance: EditTracker | null = null;

export function getEditTracker(config?: Partial<EditTrackerConfig>): EditTracker {
  if (!trackerInstance) {
    trackerInstance = new EditTracker(config);
  }
  return trackerInstance;
}

export function resetEditTracker(): void {
  trackerInstance = null;
}

export { EditTracker, EditTrackerConfig };
