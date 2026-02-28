/**
 * Generation Routes for InfographAI API
 */

import { Router, Request, Response } from 'express';
import { generate } from '../../index.js';
import { getCache } from '../services/cache.js';
import { getQueue } from '../services/queue.js';
import { getBrandService } from '../services/brand.js';
import type { GenerationRequest, ApiResponse, GenerationJob, GenerationResult } from '../types.js';
import { statSync } from 'fs';
import { join } from 'path';

const router = Router();
const OUTPUT_DIR = process.env.OUTPUT_DIR || './output';

/**
 * POST /api/generate
 * Start a new presentation generation job
 */
router.post('/', async (req: Request, res: Response) => {
  try {
    const request = req.body as GenerationRequest;

    // Validate request
    if (!request.prompt || typeof request.prompt !== 'string') {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_REQUEST',
          message: 'prompt is required and must be a string',
        },
      };
      res.status(400).json(response);
      return;
    }

    if (request.prompt.length > 10000) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'PROMPT_TOO_LONG',
          message: 'prompt must be 10000 characters or less',
        },
      };
      res.status(400).json(response);
      return;
    }

    // Validate brand customization if provided
    if (request.brand) {
      const brandService = getBrandService();
      const validation = brandService.validateCustomization(request.brand);
      if (!validation.valid) {
        const response: ApiResponse = {
          success: false,
          error: {
            code: 'INVALID_BRAND',
            message: 'Invalid brand customization',
            details: validation.errors,
          },
        };
        res.status(400).json(response);
        return;
      }
    }

    // Check cache
    const cache = getCache();
    const cacheKey = cache.generateKey(request);
    const cachedResult = await cache.get(cacheKey);

    if (cachedResult) {
      const response: ApiResponse<GenerationResult> = {
        success: true,
        data: {
          ...cachedResult,
          metadata: {
            ...cachedResult.metadata,
            cacheHit: true,
          },
        },
      };
      res.json(response);
      return;
    }

    // Add to queue for async processing
    const queue = getQueue();
    const job = await queue.addJob(request);

    const response: ApiResponse<{ jobId: string; status: string }> = {
      success: true,
      data: {
        jobId: job.id,
        status: job.status,
      },
    };
    res.status(202).json(response);
  } catch (error) {
    console.error('Generation error:', error);
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'GENERATION_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * POST /api/generate/sync
 * Synchronous generation (waits for completion)
 */
router.post('/sync', async (req: Request, res: Response) => {
  try {
    const request = req.body as GenerationRequest;

    // Validate request
    if (!request.prompt || typeof request.prompt !== 'string') {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_REQUEST',
          message: 'prompt is required and must be a string',
        },
      };
      res.status(400).json(response);
      return;
    }

    // Check cache
    const cache = getCache();
    const cacheKey = cache.generateKey(request);
    const cachedResult = await cache.get(cacheKey);

    if (cachedResult) {
      const response: ApiResponse<GenerationResult> = {
        success: true,
        data: {
          ...cachedResult,
          metadata: {
            ...cachedResult.metadata,
            cacheHit: true,
          },
        },
      };
      res.json(response);
      return;
    }

    // Generate synchronously
    const startTime = Date.now();
    const outputPath = join(OUTPUT_DIR, `presentation-${Date.now()}.pptx`);

    const result = await generate(request.prompt, {
      outputPath,
      planOnly: request.planOnly,
      brandCustomization: request.brand,
    });

    const duration = Date.now() - startTime;
    const fileStats = statSync(outputPath);

    const generationResult: GenerationResult = {
      filePath: outputPath,
      format: request.format || 'pptx',
      fileSize: fileStats.size,
      slideCount: result.slideCount,
      downloadUrl: `/api/download/${encodeURIComponent(outputPath)}`,
      metadata: {
        duration,
        cacheHit: false,
        promptHash: cacheKey,
      },
      quality: {
        score: result.qualityScore,
        pass: result.qualityPass,
        fixIterations: result.fixIterations,
        unfixedDefects: result.unfixedDefects.map(d => d.message),
      },
    };

    // Cache the result
    await cache.set(cacheKey, generationResult);

    const response: ApiResponse<GenerationResult> = {
      success: true,
      data: generationResult,
    };
    res.json(response);
  } catch (error) {
    console.error('Sync generation error:', error);
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'GENERATION_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/generate/status/:jobId
 * Get job status
 */
router.get('/status/:jobId', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;
    const queue = getQueue();
    const job = await queue.getJob(jobId);

    if (!job) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'JOB_NOT_FOUND',
          message: `Job ${jobId} not found`,
        },
      };
      res.status(404).json(response);
      return;
    }

    const response: ApiResponse<GenerationJob> = {
      success: true,
      data: job,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'STATUS_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/generate/result/:jobId
 * Get job result (when completed)
 */
router.get('/result/:jobId', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;
    const queue = getQueue();
    const job = await queue.getJob(jobId);

    if (!job) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'JOB_NOT_FOUND',
          message: `Job ${jobId} not found`,
        },
      };
      res.status(404).json(response);
      return;
    }

    if (job.status !== 'completed') {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'JOB_NOT_COMPLETE',
          message: `Job is ${job.status}`,
          details: { progress: job.progress, stage: job.stage },
        },
      };
      res.status(400).json(response);
      return;
    }

    const response: ApiResponse<GenerationResult> = {
      success: true,
      data: job.result!,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'RESULT_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * DELETE /api/generate/:jobId
 * Cancel a queued job
 */
router.delete('/:jobId', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;
    const queue = getQueue();
    const cancelled = await queue.cancelJob(jobId);

    if (!cancelled) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'CANCEL_FAILED',
          message: 'Job could not be cancelled (may be processing or not found)',
        },
      };
      res.status(400).json(response);
      return;
    }

    const response: ApiResponse<{ cancelled: boolean }> = {
      success: true,
      data: { cancelled: true },
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'CANCEL_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/generate/jobs
 * List all jobs
 */
router.get('/jobs', async (req: Request, res: Response) => {
  try {
    const { status, limit, offset } = req.query;
    const queue = getQueue();

    const jobs = await queue.getJobs({
      status: status as GenerationJob['status'] | undefined,
      limit: limit ? parseInt(limit as string, 10) : undefined,
      offset: offset ? parseInt(offset as string, 10) : undefined,
    });

    const response: ApiResponse<GenerationJob[]> = {
      success: true,
      data: jobs,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'LIST_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

export default router;
