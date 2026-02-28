/**
 * Caching Service for InfographAI
 *
 * Implements prompt-based caching to avoid regenerating identical presentations.
 * Uses a hash of the prompt + options as the cache key.
 */

import { createHash } from 'crypto';
import type { GenerationRequest, GenerationResult } from '../types.js';

interface CacheEntry {
  result: GenerationResult;
  createdAt: number;
  accessCount: number;
  lastAccessed: number;
}

interface CacheConfig {
  /** Maximum number of entries to cache */
  maxEntries: number;
  /** TTL in milliseconds (default: 24 hours) */
  ttlMs: number;
  /** Whether to use Redis (false = in-memory) */
  useRedis: boolean;
  /** Redis connection URL */
  redisUrl?: string;
}

const DEFAULT_CONFIG: CacheConfig = {
  maxEntries: 1000,
  ttlMs: 24 * 60 * 60 * 1000, // 24 hours
  useRedis: false,
};

/**
 * In-memory cache implementation
 * For production, this would be backed by Redis
 */
class CacheService {
  private cache: Map<string, CacheEntry> = new Map();
  private config: CacheConfig;

  constructor(config: Partial<CacheConfig> = {}) {
    this.config = { ...DEFAULT_CONFIG, ...config };
  }

  /**
   * Generate a cache key from a generation request
   */
  generateKey(request: GenerationRequest): string {
    const hashInput = JSON.stringify({
      prompt: request.prompt,
      format: request.format || 'pptx',
      brand: request.brand || null,
      planOnly: request.planOnly || false,
    });

    return createHash('sha256').update(hashInput).digest('hex').slice(0, 16);
  }

  /**
   * Get a cached result
   */
  async get(key: string): Promise<GenerationResult | null> {
    const entry = this.cache.get(key);

    if (!entry) {
      return null;
    }

    // Check TTL
    if (Date.now() - entry.createdAt > this.config.ttlMs) {
      this.cache.delete(key);
      return null;
    }

    // Update access stats
    entry.accessCount++;
    entry.lastAccessed = Date.now();

    return entry.result;
  }

  /**
   * Store a result in cache
   */
  async set(key: string, result: GenerationResult): Promise<void> {
    // Evict old entries if at capacity
    if (this.cache.size >= this.config.maxEntries) {
      this.evictOldest();
    }

    this.cache.set(key, {
      result,
      createdAt: Date.now(),
      accessCount: 1,
      lastAccessed: Date.now(),
    });
  }

  /**
   * Check if a key exists in cache
   */
  async has(key: string): Promise<boolean> {
    const entry = this.cache.get(key);
    if (!entry) return false;

    // Check TTL
    if (Date.now() - entry.createdAt > this.config.ttlMs) {
      this.cache.delete(key);
      return false;
    }

    return true;
  }

  /**
   * Delete a cached entry
   */
  async delete(key: string): Promise<boolean> {
    return this.cache.delete(key);
  }

  /**
   * Clear all cached entries
   */
  async clear(): Promise<void> {
    this.cache.clear();
  }

  /**
   * Get cache statistics
   */
  getStats(): {
    size: number;
    maxSize: number;
    hitRate: number;
    avgAccessCount: number;
  } {
    let totalAccesses = 0;
    for (const entry of this.cache.values()) {
      totalAccesses += entry.accessCount;
    }

    return {
      size: this.cache.size,
      maxSize: this.config.maxEntries,
      hitRate: this.cache.size > 0 ? totalAccesses / this.cache.size : 0,
      avgAccessCount: this.cache.size > 0 ? totalAccesses / this.cache.size : 0,
    };
  }

  /**
   * Evict the oldest/least accessed entries
   */
  private evictOldest(): void {
    // Simple LRU: remove the entry with oldest lastAccessed
    let oldestKey: string | null = null;
    let oldestTime = Infinity;

    for (const [key, entry] of this.cache.entries()) {
      if (entry.lastAccessed < oldestTime) {
        oldestTime = entry.lastAccessed;
        oldestKey = key;
      }
    }

    if (oldestKey) {
      this.cache.delete(oldestKey);
    }
  }
}

// Singleton instance
let cacheInstance: CacheService | null = null;

export function getCache(config?: Partial<CacheConfig>): CacheService {
  if (!cacheInstance) {
    cacheInstance = new CacheService(config);
  }
  return cacheInstance;
}

export function resetCache(): void {
  if (cacheInstance) {
    cacheInstance.clear();
  }
  cacheInstance = null;
}

export { CacheService, CacheConfig };
