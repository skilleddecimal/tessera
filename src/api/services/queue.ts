/**
 * Queue Service for InfographAI
 *
 * Implements async job queue for presentation generation.
 * Uses an in-memory queue for development; Bull/Redis for production.
 */

import { randomUUID } from 'crypto';
import type { GenerationJob, GenerationRequest, GenerationResult } from '../types.js';

type JobProcessor = (job: GenerationJob) => Promise<GenerationResult>;

interface QueueConfig {
  /** Maximum concurrent jobs */
  concurrency: number;
  /** Job timeout in milliseconds */
  timeoutMs: number;
  /** Maximum retry attempts */
  maxRetries: number;
  /** Retry delay in milliseconds */
  retryDelayMs: number;
}

const DEFAULT_CONFIG: QueueConfig = {
  concurrency: 3,
  timeoutMs: 120000, // 2 minutes
  maxRetries: 2,
  retryDelayMs: 5000,
};

/**
 * In-memory queue implementation
 * For production, replace with Bull + Redis
 */
class QueueService {
  private jobs: Map<string, GenerationJob> = new Map();
  private queue: string[] = [];
  private processing: Set<string> = new Set();
  private processor: JobProcessor | null = null;
  private config: QueueConfig;
  private isRunning: boolean = false;

  constructor(config: Partial<QueueConfig> = {}) {
    this.config = { ...DEFAULT_CONFIG, ...config };
  }

  /**
   * Register the job processor function
   */
  setProcessor(processor: JobProcessor): void {
    this.processor = processor;
  }

  /**
   * Add a job to the queue
   */
  async addJob(request: GenerationRequest): Promise<GenerationJob> {
    const now = new Date().toISOString();
    const job: GenerationJob = {
      id: randomUUID(),
      status: 'queued',
      createdAt: now,
      updatedAt: now,
      request,
      progress: 0,
      stage: 'Waiting in queue',
    };

    this.jobs.set(job.id, job);
    this.queue.push(job.id);

    // Start processing if not already running
    this.processQueue();

    return job;
  }

  /**
   * Get a job by ID
   */
  async getJob(jobId: string): Promise<GenerationJob | null> {
    return this.jobs.get(jobId) || null;
  }

  /**
   * Get all jobs (with optional filtering)
   */
  async getJobs(options: {
    status?: GenerationJob['status'];
    limit?: number;
    offset?: number;
  } = {}): Promise<GenerationJob[]> {
    let jobs = Array.from(this.jobs.values());

    if (options.status) {
      jobs = jobs.filter(j => j.status === options.status);
    }

    // Sort by creation time (newest first)
    jobs.sort((a, b) =>
      new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()
    );

    const offset = options.offset || 0;
    const limit = options.limit || 100;

    return jobs.slice(offset, offset + limit);
  }

  /**
   * Update job progress
   */
  async updateProgress(
    jobId: string,
    progress: number,
    stage?: string
  ): Promise<void> {
    const job = this.jobs.get(jobId);
    if (job) {
      job.progress = Math.min(100, Math.max(0, progress));
      job.updatedAt = new Date().toISOString();
      if (stage) {
        job.stage = stage;
      }
    }
  }

  /**
   * Cancel a queued job
   */
  async cancelJob(jobId: string): Promise<boolean> {
    const job = this.jobs.get(jobId);
    if (!job) return false;

    if (job.status === 'queued') {
      // Remove from queue
      const queueIndex = this.queue.indexOf(jobId);
      if (queueIndex > -1) {
        this.queue.splice(queueIndex, 1);
      }
      job.status = 'failed';
      job.error = 'Cancelled by user';
      job.updatedAt = new Date().toISOString();
      return true;
    }

    // Can't cancel processing jobs in this simple implementation
    return false;
  }

  /**
   * Get queue statistics
   */
  getStats(): {
    queued: number;
    processing: number;
    completed: number;
    failed: number;
    total: number;
  } {
    const stats = {
      queued: 0,
      processing: 0,
      completed: 0,
      failed: 0,
      total: this.jobs.size,
    };

    for (const job of this.jobs.values()) {
      switch (job.status) {
        case 'queued':
          stats.queued++;
          break;
        case 'processing':
          stats.processing++;
          break;
        case 'completed':
          stats.completed++;
          break;
        case 'failed':
          stats.failed++;
          break;
      }
    }

    return stats;
  }

  /**
   * Clear completed/failed jobs older than specified age
   */
  async cleanOldJobs(maxAgeMs: number = 3600000): Promise<number> {
    const cutoff = Date.now() - maxAgeMs;
    let removed = 0;

    for (const [id, job] of this.jobs.entries()) {
      if (
        (job.status === 'completed' || job.status === 'failed') &&
        new Date(job.updatedAt).getTime() < cutoff
      ) {
        this.jobs.delete(id);
        removed++;
      }
    }

    return removed;
  }

  /**
   * Process jobs from the queue
   */
  private async processQueue(): Promise<void> {
    if (this.isRunning) return;
    if (!this.processor) {
      console.warn('No job processor registered');
      return;
    }

    this.isRunning = true;

    while (this.queue.length > 0) {
      // Check concurrency limit
      if (this.processing.size >= this.config.concurrency) {
        await this.sleep(100);
        continue;
      }

      const jobId = this.queue.shift();
      if (!jobId) continue;

      const job = this.jobs.get(jobId);
      if (!job || job.status !== 'queued') continue;

      // Process job
      this.processing.add(jobId);
      job.status = 'processing';
      job.stage = 'Starting generation';
      job.updatedAt = new Date().toISOString();

      this.processJob(job).catch(err => {
        console.error(`Job ${jobId} failed:`, err);
      });
    }

    this.isRunning = false;
  }

  /**
   * Process a single job
   */
  private async processJob(job: GenerationJob): Promise<void> {
    try {
      const result = await Promise.race([
        this.processor!(job),
        this.timeout(this.config.timeoutMs),
      ]) as GenerationResult;

      job.status = 'completed';
      job.progress = 100;
      job.stage = 'Complete';
      job.result = result;
    } catch (error) {
      job.status = 'failed';
      job.error = error instanceof Error ? error.message : 'Unknown error';
      job.stage = 'Failed';
    } finally {
      job.updatedAt = new Date().toISOString();
      this.processing.delete(job.id);

      // Continue processing queue
      if (this.queue.length > 0) {
        this.processQueue();
      }
    }
  }

  private timeout(ms: number): Promise<never> {
    return new Promise((_, reject) => {
      setTimeout(() => reject(new Error('Job timeout')), ms);
    });
  }

  private sleep(ms: number): Promise<void> {
    return new Promise(resolve => setTimeout(resolve, ms));
  }
}

// Singleton instance
let queueInstance: QueueService | null = null;

export function getQueue(config?: Partial<QueueConfig>): QueueService {
  if (!queueInstance) {
    queueInstance = new QueueService(config);
  }
  return queueInstance;
}

export function resetQueue(): void {
  queueInstance = null;
}

export { QueueService, QueueConfig };
