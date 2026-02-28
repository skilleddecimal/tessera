/**
 * Phase 4 API Tests
 *
 * Tests for REST API, caching, queue, brand customization, and edit tracking.
 */

import { describe, it, expect, beforeEach, afterEach } from 'vitest';

// Import API services
import { getCache, resetCache, CacheService } from '../src/api/services/cache.js';
import { getQueue, resetQueue, QueueService } from '../src/api/services/queue.js';
import { getBrandService, resetBrandService, BrandService } from '../src/api/services/brand.js';
import { getEditTracker, resetEditTracker, EditTracker } from '../src/api/services/edit-tracker.js';

import type { GenerationRequest, GenerationResult, BrandCustomization } from '../src/api/types.js';

describe('Phase 4: API Services', () => {
  beforeEach(() => {
    // Reset all services before each test
    resetCache();
    resetQueue();
    resetBrandService();
    resetEditTracker();
  });

  afterEach(() => {
    // Clean up after each test
    resetCache();
    resetQueue();
    resetBrandService();
    resetEditTracker();
  });

  describe('Cache Service', () => {
    it('should generate consistent cache keys', () => {
      const cache = getCache();
      const request: GenerationRequest = {
        prompt: 'Test presentation about AI',
        format: 'pptx',
      };

      const key1 = cache.generateKey(request);
      const key2 = cache.generateKey(request);

      expect(key1).toBe(key2);
      expect(key1).toHaveLength(16);
    });

    it('should generate different keys for different prompts', () => {
      const cache = getCache();

      const key1 = cache.generateKey({ prompt: 'Prompt A' });
      const key2 = cache.generateKey({ prompt: 'Prompt B' });

      expect(key1).not.toBe(key2);
    });

    it('should store and retrieve cached results', async () => {
      const cache = getCache();
      const key = 'test-key-123';
      const result: GenerationResult = {
        filePath: '/output/test.pptx',
        format: 'pptx',
        fileSize: 12345,
        slideCount: 5,
        downloadUrl: '/api/download/test.pptx',
        metadata: {
          duration: 1000,
          cacheHit: false,
          promptHash: key,
        },
      };

      await cache.set(key, result);
      const retrieved = await cache.get(key);

      expect(retrieved).toEqual(result);
    });

    it('should return null for non-existent keys', async () => {
      const cache = getCache();
      const retrieved = await cache.get('non-existent');

      expect(retrieved).toBeNull();
    });

    it('should correctly report cache statistics', async () => {
      const cache = getCache();

      const result: GenerationResult = {
        filePath: '/output/test.pptx',
        format: 'pptx',
        fileSize: 1000,
        slideCount: 3,
        downloadUrl: '/api/download/test.pptx',
        metadata: {
          duration: 500,
          cacheHit: false,
          promptHash: 'abc123',
        },
      };

      await cache.set('key1', result);
      await cache.set('key2', result);
      await cache.get('key1');
      await cache.get('key1');

      const stats = cache.getStats();

      expect(stats.size).toBe(2);
      expect(stats.avgAccessCount).toBeGreaterThan(1);
    });

    it('should delete cached entries', async () => {
      const cache = getCache();
      const result: GenerationResult = {
        filePath: '/test.pptx',
        format: 'pptx',
        fileSize: 100,
        slideCount: 1,
        downloadUrl: '/api/download/test.pptx',
        metadata: { duration: 100, cacheHit: false, promptHash: 'x' },
      };

      await cache.set('delete-me', result);
      expect(await cache.has('delete-me')).toBe(true);

      await cache.delete('delete-me');
      expect(await cache.has('delete-me')).toBe(false);
    });
  });

  describe('Queue Service', () => {
    it('should add jobs to the queue', async () => {
      const queue = getQueue();
      const request: GenerationRequest = {
        prompt: 'Create a sales presentation',
      };

      const job = await queue.addJob(request);

      expect(job.id).toBeDefined();
      expect(job.status).toBe('queued');
      expect(job.request).toEqual(request);
      expect(job.progress).toBe(0);
    });

    it('should retrieve jobs by ID', async () => {
      const queue = getQueue();
      const job = await queue.addJob({ prompt: 'Test' });

      const retrieved = await queue.getJob(job.id);

      expect(retrieved).not.toBeNull();
      expect(retrieved!.id).toBe(job.id);
    });

    it('should return null for non-existent job IDs', async () => {
      const queue = getQueue();
      const retrieved = await queue.getJob('fake-id');

      expect(retrieved).toBeNull();
    });

    it('should update job progress', async () => {
      const queue = getQueue();
      const job = await queue.addJob({ prompt: 'Test' });

      await queue.updateProgress(job.id, 50, 'Processing');

      const updated = await queue.getJob(job.id);
      expect(updated!.progress).toBe(50);
      expect(updated!.stage).toBe('Processing');
    });

    it('should list jobs with filtering', async () => {
      const queue = getQueue();

      await queue.addJob({ prompt: 'Job 1' });
      await queue.addJob({ prompt: 'Job 2' });
      await queue.addJob({ prompt: 'Job 3' });

      const allJobs = await queue.getJobs();
      expect(allJobs.length).toBe(3);

      const queuedJobs = await queue.getJobs({ status: 'queued' });
      expect(queuedJobs.length).toBe(3);
    });

    it('should cancel queued jobs', async () => {
      const queue = getQueue();
      const job = await queue.addJob({ prompt: 'Cancel me' });

      const cancelled = await queue.cancelJob(job.id);

      expect(cancelled).toBe(true);
      const updated = await queue.getJob(job.id);
      expect(updated!.status).toBe('failed');
      expect(updated!.error).toBe('Cancelled by user');
    });

    it('should report queue statistics', async () => {
      const queue = getQueue();

      await queue.addJob({ prompt: 'Job 1' });
      await queue.addJob({ prompt: 'Job 2' });
      const job3 = await queue.addJob({ prompt: 'Job 3' });
      await queue.cancelJob(job3.id);

      const stats = queue.getStats();

      expect(stats.total).toBe(3);
      expect(stats.queued).toBe(2);
      expect(stats.failed).toBe(1);
    });
  });

  describe('Brand Service', () => {
    it('should create brand profiles', async () => {
      const service = getBrandService();
      const customization: BrandCustomization = {
        primaryColor: '#FF0000',
        secondaryColor: '#00FF00',
        companyName: 'Test Corp',
      };

      const profile = await service.createProfile('Test Brand', customization);

      expect(profile.id).toBeDefined();
      expect(profile.name).toBe('Test Brand');
      expect(profile.primaryColor).toBe('#FF0000');
      expect(profile.companyName).toBe('Test Corp');
    });

    it('should retrieve brand profiles', async () => {
      const service = getBrandService();
      const profile = await service.createProfile('My Brand', {
        primaryColor: '#0000FF',
      });

      const retrieved = await service.getProfile(profile.id);

      expect(retrieved).not.toBeNull();
      expect(retrieved!.name).toBe('My Brand');
    });

    it('should update brand profiles', async () => {
      const service = getBrandService();
      const profile = await service.createProfile('Update Me', {
        primaryColor: '#111111',
      });

      const updated = await service.updateProfile(profile.id, {
        primaryColor: '#222222',
        accentColor: '#333333',
      });

      expect(updated!.primaryColor).toBe('#222222');
      expect(updated!.accentColor).toBe('#333333');
    });

    it('should delete brand profiles', async () => {
      const service = getBrandService();
      const profile = await service.createProfile('Delete Me', {});

      const deleted = await service.deleteProfile(profile.id);
      expect(deleted).toBe(true);

      const retrieved = await service.getProfile(profile.id);
      expect(retrieved).toBeNull();
    });

    it('should list all brand profiles', async () => {
      const service = getBrandService();

      await service.createProfile('Brand 1', {});
      await service.createProfile('Brand 2', {});
      await service.createProfile('Brand 3', {});

      const profiles = await service.listProfiles();

      expect(profiles.length).toBe(3);
    });

    it('should validate brand customization', () => {
      const service = getBrandService();

      const valid = service.validateCustomization({
        primaryColor: '#FF0000',
        secondaryColor: '#00FF00',
      });
      expect(valid.valid).toBe(true);
      expect(valid.errors.length).toBe(0);

      const invalid = service.validateCustomization({
        primaryColor: 'not-a-color',
        accentColor: 'rgb(255,0,0)',
      });
      expect(invalid.valid).toBe(false);
      expect(invalid.errors.length).toBe(2);
    });

    it('should apply brand customization to metadata', () => {
      const service = getBrandService();
      const originalMetadata = {
        palette: {
          primary: '#000000',
          secondary: '#111111',
          accent: '#222222',
          background: '#FFFFFF',
          textPrimary: '#333333',
          textMuted: '#666666',
        },
        fonts: {
          heading: 'Arial',
          body: 'Georgia',
        },
        brand_tokens: {
          company_name: 'Original',
          logo_url: '',
          tagline: '',
          cta_default: 'Learn More',
        },
      };

      const brand: BrandCustomization = {
        primaryColor: '#FF0000',
        companyName: 'New Company',
        headingFont: 'Helvetica',
      };

      const updated = service.applyToMetadata(originalMetadata, brand);

      expect(updated.palette.primary).toBe('#FF0000');
      expect(updated.palette.secondary).toBe('#111111'); // unchanged
      expect(updated.fonts.header).toBe('Helvetica');
      expect(updated.fonts.body).toBe('Georgia'); // unchanged
      expect(updated.brand_tokens.company_name).toBe('New Company');
    });
  });

  describe('Edit Tracker', () => {
    it('should record edits', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-123';

      const entry = await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        elementId: 'title-1',
        previousValue: 'Old Title',
        newValue: 'New Title',
      });

      expect(entry.id).toBeDefined();
      expect(entry.jobId).toBe(jobId);
      expect(entry.editType).toBe('text');
      expect(entry.timestamp).toBeDefined();
    });

    it('should retrieve edits for a job', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-456';

      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'A',
        newValue: 'B',
      });
      await tracker.recordEdit(jobId, {
        editType: 'style',
        slideIndex: 1,
        previousValue: { color: 'red' },
        newValue: { color: 'blue' },
      });

      const edits = await tracker.getEdits(jobId);

      expect(edits.length).toBe(2);
    });

    it('should filter edits by slide index', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-789';

      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'A',
        newValue: 'B',
      });
      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 1,
        previousValue: 'C',
        newValue: 'D',
      });
      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'B',
        newValue: 'E',
      });

      const slide0Edits = await tracker.getEdits(jobId, { slideIndex: 0 });

      expect(slide0Edits.length).toBe(2);
    });

    it('should filter edits by type', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-type';

      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'A',
        newValue: 'B',
      });
      await tracker.recordEdit(jobId, {
        editType: 'style',
        slideIndex: 0,
        previousValue: {},
        newValue: {},
      });
      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 1,
        previousValue: 'C',
        newValue: 'D',
      });

      const textEdits = await tracker.getEdits(jobId, { editType: 'text' });

      expect(textEdits.length).toBe(2);
    });

    it('should get edit summary', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-summary';

      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: '',
        newValue: 'Title',
      });
      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: '',
        newValue: 'Subtitle',
      });
      await tracker.recordEdit(jobId, {
        editType: 'style',
        slideIndex: 1,
        previousValue: {},
        newValue: { bg: 'blue' },
      });

      const summary = await tracker.getEditSummary(jobId);

      expect(summary.totalEdits).toBe(3);
      expect(summary.byType['text']).toBe(2);
      expect(summary.byType['style']).toBe(1);
      expect(summary.bySlide[0]).toBe(2);
      expect(summary.bySlide[1]).toBe(1);
      expect(summary.firstEdit).toBeDefined();
      expect(summary.lastEdit).toBeDefined();
    });

    it('should undo last edit', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-undo';

      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'First',
        newValue: 'Second',
      });
      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'Second',
        newValue: 'Third',
      });

      const undone = await tracker.undoLastEdit(jobId);

      expect(undone).not.toBeNull();
      expect(undone!.newValue).toBe('Third');

      const remaining = await tracker.getEdits(jobId);
      expect(remaining.length).toBe(1);
    });

    it('should clear edits for a job', async () => {
      const tracker = getEditTracker();
      const jobId = 'job-clear';

      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 0,
        previousValue: 'A',
        newValue: 'B',
      });
      await tracker.recordEdit(jobId, {
        editType: 'text',
        slideIndex: 1,
        previousValue: 'C',
        newValue: 'D',
      });

      const cleared = await tracker.clearEdits(jobId);

      expect(cleared).toBe(2);

      const edits = await tracker.getEdits(jobId);
      expect(edits.length).toBe(0);
    });

    it('should get global statistics', async () => {
      const tracker = getEditTracker();

      await tracker.recordEdit('job-a', {
        editType: 'text',
        slideIndex: 0,
        previousValue: '',
        newValue: 'X',
      });
      await tracker.recordEdit('job-a', {
        editType: 'text',
        slideIndex: 1,
        previousValue: '',
        newValue: 'Y',
      });
      await tracker.recordEdit('job-b', {
        editType: 'style',
        slideIndex: 0,
        previousValue: {},
        newValue: {},
      });

      const stats = tracker.getStats();

      expect(stats.totalJobs).toBe(2);
      expect(stats.totalEdits).toBe(3);
      expect(stats.avgEditsPerJob).toBe(1.5);
    });
  });
});

describe('Phase 4: PDF Renderer', () => {
  it('should be importable', async () => {
    const { renderPdf } = await import('../src/renderer/pdf-renderer.js');
    expect(typeof renderPdf).toBe('function');
  });
});

describe('Phase 4: API Server', () => {
  it('should create Express app', async () => {
    const { createServer } = await import('../src/api/server.js');
    const app = createServer();

    expect(app).toBeDefined();
    expect(typeof app.listen).toBe('function');
  });
});
