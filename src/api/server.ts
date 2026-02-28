/**
 * InfographAI REST API Server
 *
 * Express-based API for presentation generation with:
 * - Async job queue
 * - Prompt caching
 * - Brand customization
 * - Edit tracking
 */

import express, { Request, Response, NextFunction } from 'express';
import cors from 'cors';
import helmet from 'helmet';
import compression from 'compression';
import { join, resolve } from 'path';
import { existsSync, mkdirSync, createReadStream, statSync } from 'fs';

import generateRoutes from './routes/generate.js';
import brandRoutes from './routes/brand.js';
import editRoutes from './routes/edits.js';

import { getQueue } from './services/queue.js';
import { getCache } from './services/cache.js';
import { generate } from '../index.js';
import type { ApiResponse, HealthStatus, GenerationResult, GenerationJob } from './types.js';

// Server configuration
interface ServerConfig {
  port: number;
  host: string;
  outputDir: string;
  corsOrigins: string | string[];
  rateLimitWindow: number;
  rateLimitMax: number;
}

const DEFAULT_CONFIG: ServerConfig = {
  port: parseInt(process.env.PORT || '3000', 10),
  host: process.env.HOST || '0.0.0.0',
  outputDir: process.env.OUTPUT_DIR || './output',
  corsOrigins: process.env.CORS_ORIGINS || '*',
  rateLimitWindow: 60000, // 1 minute
  rateLimitMax: 100,
};

// Simple in-memory rate limiter
class RateLimiter {
  private requests: Map<string, number[]> = new Map();

  constructor(
    private windowMs: number,
    private maxRequests: number
  ) {}

  isAllowed(ip: string): boolean {
    const now = Date.now();
    const timestamps = this.requests.get(ip) || [];

    // Remove old timestamps
    const validTimestamps = timestamps.filter(t => now - t < this.windowMs);

    if (validTimestamps.length >= this.maxRequests) {
      return false;
    }

    validTimestamps.push(now);
    this.requests.set(ip, validTimestamps);
    return true;
  }

  getRemainingRequests(ip: string): number {
    const now = Date.now();
    const timestamps = this.requests.get(ip) || [];
    const validTimestamps = timestamps.filter(t => now - t < this.windowMs);
    return Math.max(0, this.maxRequests - validTimestamps.length);
  }
}

export function createServer(config: Partial<ServerConfig> = {}): express.Application {
  const serverConfig = { ...DEFAULT_CONFIG, ...config };
  const app = express();

  // Ensure output directory exists
  const outputDir = resolve(serverConfig.outputDir);
  if (!existsSync(outputDir)) {
    mkdirSync(outputDir, { recursive: true });
  }

  // Rate limiter
  const rateLimiter = new RateLimiter(
    serverConfig.rateLimitWindow,
    serverConfig.rateLimitMax
  );

  // Middleware
  app.use(helmet({
    contentSecurityPolicy: false, // Allow inline scripts for potential web UI
  }));
  app.use(cors({
    origin: serverConfig.corsOrigins,
  }));
  app.use(compression());
  app.use(express.json({ limit: '10mb' }));

  // Rate limiting middleware
  app.use((req: Request, res: Response, next: NextFunction) => {
    const ip = req.ip || req.socket.remoteAddress || 'unknown';

    if (!rateLimiter.isAllowed(ip)) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'RATE_LIMITED',
          message: 'Too many requests',
        },
      };
      res.status(429).json(response);
      return;
    }

    res.setHeader('X-RateLimit-Remaining', rateLimiter.getRemainingRequests(ip).toString());
    next();
  });

  // Request logging
  app.use((req: Request, _res: Response, next: NextFunction) => {
    console.log(`${new Date().toISOString()} ${req.method} ${req.path}`);
    next();
  });

  // Root endpoint - API welcome
  app.get('/', (_req: Request, res: Response) => {
    res.json({
      name: 'InfographAI API',
      version: '1.0.0',
      description: 'AI-Powered Presentation Generation',
      endpoints: {
        health: 'GET /health',
        generate: {
          async: 'POST /api/generate',
          sync: 'POST /api/generate/sync',
          status: 'GET /api/generate/status/:jobId',
          result: 'GET /api/generate/result/:jobId',
          jobs: 'GET /api/generate/jobs',
        },
        brands: {
          create: 'POST /api/brands',
          list: 'GET /api/brands',
          get: 'GET /api/brands/:id',
          update: 'PUT /api/brands/:id',
          delete: 'DELETE /api/brands/:id',
        },
        edits: {
          record: 'POST /api/edits/:jobId',
          list: 'GET /api/edits/:jobId',
          summary: 'GET /api/edits/:jobId/summary',
          undo: 'POST /api/edits/:jobId/undo',
        },
        stats: {
          cache: 'GET /api/cache/stats',
          queue: 'GET /api/queue/stats',
        },
      },
      docs: 'https://github.com/anthropics/infographai',
    });
  });

  // Health check
  app.get('/health', (_req: Request, res: Response) => {
    const queue = getQueue();
    const cache = getCache();

    const status: HealthStatus = {
      status: 'healthy',
      version: '1.0.0',
      uptime: process.uptime(),
      services: {
        api: 'up',
        queue: queue ? 'up' : 'down',
        cache: cache ? 'up' : 'down',
        claude: process.env.ANTHROPIC_API_KEY ? 'up' : 'down',
      },
    };

    res.json(status);
  });

  // API routes
  app.use('/api/generate', generateRoutes);
  app.use('/api/brands', brandRoutes);
  app.use('/api/edits', editRoutes);

  // File download endpoint
  app.get('/api/download/:filename', (req: Request, res: Response) => {
    try {
      const filename = decodeURIComponent(req.params.filename as string);
      const filePath = resolve(filename);

      // Security check: ensure file is in output directory
      if (!filePath.startsWith(outputDir)) {
        const response: ApiResponse = {
          success: false,
          error: {
            code: 'FORBIDDEN',
            message: 'Access denied',
          },
        };
        res.status(403).json(response);
        return;
      }

      if (!existsSync(filePath)) {
        const response: ApiResponse = {
          success: false,
          error: {
            code: 'NOT_FOUND',
            message: 'File not found',
          },
        };
        res.status(404).json(response);
        return;
      }

      const stats = statSync(filePath);
      const ext = filePath.split('.').pop()?.toLowerCase();

      const contentTypes: Record<string, string> = {
        pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        pdf: 'application/pdf',
        json: 'application/json',
      };

      res.setHeader('Content-Type', contentTypes[ext || ''] || 'application/octet-stream');
      res.setHeader('Content-Length', stats.size);
      res.setHeader('Content-Disposition', `attachment; filename="${filename.split('/').pop()}"`);

      createReadStream(filePath).pipe(res);
    } catch (error) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'DOWNLOAD_ERROR',
          message: error instanceof Error ? error.message : 'Unknown error',
        },
      };
      res.status(500).json(response);
    }
  });

  // Cache stats endpoint
  app.get('/api/cache/stats', (_req: Request, res: Response) => {
    const cache = getCache();
    const stats = cache.getStats();

    const response: ApiResponse<typeof stats> = {
      success: true,
      data: stats,
    };
    res.json(response);
  });

  // Queue stats endpoint
  app.get('/api/queue/stats', (_req: Request, res: Response) => {
    const queue = getQueue();
    const stats = queue.getStats();

    const response: ApiResponse<typeof stats> = {
      success: true,
      data: stats,
    };
    res.json(response);
  });

  // 404 handler
  app.use((_req: Request, res: Response) => {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'NOT_FOUND',
        message: 'Endpoint not found',
      },
    };
    res.status(404).json(response);
  });

  // Error handler
  app.use((err: Error, _req: Request, res: Response, _next: NextFunction) => {
    console.error('Unhandled error:', err);
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'INTERNAL_ERROR',
        message: process.env.NODE_ENV === 'production'
          ? 'Internal server error'
          : err.message,
      },
    };
    res.status(500).json(response);
  });

  // Initialize job processor
  const queue = getQueue();
  queue.setProcessor(async (job: GenerationJob): Promise<GenerationResult> => {
    const startTime = Date.now();
    const outputPath = join(outputDir, `presentation-${job.id}.pptx`);

    // Update progress
    await queue.updateProgress(job.id, 10, 'Analyzing prompt');

    const result = await generate(job.request.prompt, {
      outputPath,
      planOnly: job.request.planOnly,
    });

    await queue.updateProgress(job.id, 90, 'Finalizing');

    const stats = statSync(outputPath);
    const duration = Date.now() - startTime;

    const cache = getCache();
    const cacheKey = cache.generateKey(job.request);

    const generationResult: GenerationResult = {
      filePath: outputPath,
      format: job.request.format || 'pptx',
      fileSize: stats.size,
      slideCount: result.slideCount,
      downloadUrl: `/api/download/${encodeURIComponent(outputPath)}`,
      metadata: {
        duration,
        cacheHit: false,
        promptHash: cacheKey,
      },
    };

    // Cache the result
    await cache.set(cacheKey, generationResult);

    return generationResult;
  });

  return app;
}

/**
 * Start the API server
 */
export async function startServer(config: Partial<ServerConfig> = {}): Promise<void> {
  const serverConfig = { ...DEFAULT_CONFIG, ...config };
  const app = createServer(serverConfig);

  return new Promise((resolve) => {
    app.listen(serverConfig.port, serverConfig.host, () => {
      console.log(`InfographAI API server running at http://${serverConfig.host}:${serverConfig.port}`);
      console.log('');
      console.log('Endpoints:');
      console.log('  GET  /health              - Health check');
      console.log('  POST /api/generate        - Start async generation');
      console.log('  POST /api/generate/sync   - Synchronous generation');
      console.log('  GET  /api/generate/status/:id - Get job status');
      console.log('  GET  /api/generate/result/:id - Get job result');
      console.log('  GET  /api/generate/jobs   - List all jobs');
      console.log('  POST /api/brands          - Create brand profile');
      console.log('  GET  /api/brands          - List brand profiles');
      console.log('  POST /api/edits/:jobId    - Record edit');
      console.log('  GET  /api/edits/:jobId    - Get edits');
      console.log('  GET  /api/cache/stats     - Cache statistics');
      console.log('  GET  /api/queue/stats     - Queue statistics');
      console.log('');
      resolve();
    });
  });
}

// Export for use as module
export { ServerConfig };
