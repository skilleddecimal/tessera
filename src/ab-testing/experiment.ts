/**
 * A/B Testing Experiment Management
 *
 * Handles experiment creation, variant assignment, and result tracking
 * for comparing different prompt strategies and template versions.
 */

import { randomUUID } from 'crypto';

export interface ExperimentVariant {
  id: string;
  name: string;
  description?: string;
  weight: number; // Probability weight (0-1)
  config: Record<string, unknown>;
}

export interface Experiment {
  id: string;
  name: string;
  description?: string;
  status: 'draft' | 'running' | 'paused' | 'completed';
  variants: ExperimentVariant[];
  startDate?: Date;
  endDate?: Date;
  targetSampleSize?: number;
  createdAt: Date;
  updatedAt: Date;
}

export interface ExperimentResult {
  experimentId: string;
  variantId: string;
  sessionId: string;
  timestamp: Date;
  metrics: ExperimentMetrics;
  metadata?: Record<string, unknown>;
}

export interface ExperimentMetrics {
  /** Quality score from scorer (0-100) */
  qualityScore: number;
  /** Render time in milliseconds */
  renderTimeMs: number;
  /** Number of defects detected */
  defectCount: number;
  /** Whether auto-fix was applied */
  autoFixApplied: boolean;
  /** Score after auto-fix (if applied) */
  fixedScore?: number;
  /** Number of slides generated */
  slideCount: number;
  /** Total element count */
  elementCount: number;
  /** User satisfaction rating (if collected) */
  userRating?: number;
  /** Custom metrics */
  custom?: Record<string, number>;
}

export interface ExperimentSummary {
  experimentId: string;
  experimentName: string;
  status: Experiment['status'];
  totalSamples: number;
  variantSummaries: VariantSummary[];
  winner?: string;
  confidence?: number;
}

export interface VariantSummary {
  variantId: string;
  variantName: string;
  sampleCount: number;
  metrics: {
    qualityScore: MetricStats;
    renderTimeMs: MetricStats;
    defectCount: MetricStats;
    slideCount: MetricStats;
    userRating?: MetricStats;
  };
}

export interface MetricStats {
  mean: number;
  stdDev: number;
  min: number;
  max: number;
  median: number;
  p95: number;
}

/**
 * Create a new experiment
 */
export function createExperiment(
  name: string,
  variants: Omit<ExperimentVariant, 'id'>[],
  options: {
    description?: string;
    targetSampleSize?: number;
  } = {}
): Experiment {
  // Validate weights sum to 1
  const totalWeight = variants.reduce((sum, v) => sum + v.weight, 0);
  if (Math.abs(totalWeight - 1) > 0.001) {
    throw new Error(`Variant weights must sum to 1, got ${totalWeight}`);
  }

  const now = new Date();

  return {
    id: randomUUID(),
    name,
    description: options.description,
    status: 'draft',
    variants: variants.map(v => ({
      ...v,
      id: randomUUID(),
    })),
    targetSampleSize: options.targetSampleSize,
    createdAt: now,
    updatedAt: now,
  };
}

/**
 * Assign a variant to a session (deterministic based on session ID)
 */
export function assignVariant(
  experiment: Experiment,
  sessionId: string
): ExperimentVariant {
  if (experiment.status !== 'running') {
    throw new Error(`Experiment ${experiment.id} is not running`);
  }

  // Create deterministic hash from session ID
  const hash = hashString(sessionId + experiment.id);
  const normalizedHash = hash / 0xffffffff; // Normalize to 0-1

  // Select variant based on weights
  let cumulative = 0;
  for (const variant of experiment.variants) {
    cumulative += variant.weight;
    if (normalizedHash < cumulative) {
      return variant;
    }
  }

  // Fallback to last variant
  return experiment.variants[experiment.variants.length - 1];
}

/**
 * Simple hash function for deterministic variant assignment
 */
function hashString(str: string): number {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    const char = str.charCodeAt(i);
    hash = ((hash << 5) - hash) + char;
    hash = hash & hash; // Convert to 32bit integer
  }
  return Math.abs(hash);
}

/**
 * Record an experiment result
 */
export function createResult(
  experimentId: string,
  variantId: string,
  sessionId: string,
  metrics: ExperimentMetrics,
  metadata?: Record<string, unknown>
): ExperimentResult {
  return {
    experimentId,
    variantId,
    sessionId,
    timestamp: new Date(),
    metrics,
    metadata,
  };
}

/**
 * Calculate metric statistics
 */
export function calculateStats(values: number[]): MetricStats {
  if (values.length === 0) {
    return {
      mean: 0,
      stdDev: 0,
      min: 0,
      max: 0,
      median: 0,
      p95: 0,
    };
  }

  const sorted = [...values].sort((a, b) => a - b);
  const sum = values.reduce((a, b) => a + b, 0);
  const mean = sum / values.length;

  const squaredDiffs = values.map(v => Math.pow(v - mean, 2));
  const variance = squaredDiffs.reduce((a, b) => a + b, 0) / values.length;
  const stdDev = Math.sqrt(variance);

  const medianIndex = Math.floor(sorted.length / 2);
  const median = sorted.length % 2 === 0
    ? (sorted[medianIndex - 1] + sorted[medianIndex]) / 2
    : sorted[medianIndex];

  const p95Index = Math.floor(sorted.length * 0.95);
  const p95 = sorted[Math.min(p95Index, sorted.length - 1)];

  return {
    mean,
    stdDev,
    min: sorted[0],
    max: sorted[sorted.length - 1],
    median,
    p95,
  };
}

/**
 * Calculate variant summary from results
 */
export function summarizeVariant(
  variant: ExperimentVariant,
  results: ExperimentResult[]
): VariantSummary {
  const variantResults = results.filter(r => r.variantId === variant.id);

  const qualityScores = variantResults.map(r => r.metrics.qualityScore);
  const renderTimes = variantResults.map(r => r.metrics.renderTimeMs);
  const defectCounts = variantResults.map(r => r.metrics.defectCount);
  const slideCounts = variantResults.map(r => r.metrics.slideCount);
  const userRatings = variantResults
    .filter(r => r.metrics.userRating !== undefined)
    .map(r => r.metrics.userRating!);

  return {
    variantId: variant.id,
    variantName: variant.name,
    sampleCount: variantResults.length,
    metrics: {
      qualityScore: calculateStats(qualityScores),
      renderTimeMs: calculateStats(renderTimes),
      defectCount: calculateStats(defectCounts),
      slideCount: calculateStats(slideCounts),
      userRating: userRatings.length > 0 ? calculateStats(userRatings) : undefined,
    },
  };
}

/**
 * Calculate experiment summary with statistical analysis
 */
export function summarizeExperiment(
  experiment: Experiment,
  results: ExperimentResult[]
): ExperimentSummary {
  const variantSummaries = experiment.variants.map(v => summarizeVariant(v, results));

  // Determine winner based on quality score (if statistically significant)
  let winner: string | undefined;
  let confidence: number | undefined;

  if (variantSummaries.length >= 2 && results.length >= 30) {
    const sorted = [...variantSummaries].sort(
      (a, b) => b.metrics.qualityScore.mean - a.metrics.qualityScore.mean
    );

    const best = sorted[0];
    const secondBest = sorted[1];

    // Calculate statistical significance using t-test approximation
    const tStat = calculateTStatistic(
      best.metrics.qualityScore,
      best.sampleCount,
      secondBest.metrics.qualityScore,
      secondBest.sampleCount
    );

    // Approximate p-value from t-statistic
    confidence = 1 - pValueFromT(tStat, best.sampleCount + secondBest.sampleCount - 2);

    if (confidence >= 0.95) {
      winner = best.variantId;
    }
  }

  return {
    experimentId: experiment.id,
    experimentName: experiment.name,
    status: experiment.status,
    totalSamples: results.length,
    variantSummaries,
    winner,
    confidence,
  };
}

/**
 * Calculate t-statistic for comparing two groups
 */
function calculateTStatistic(
  stats1: MetricStats,
  n1: number,
  stats2: MetricStats,
  n2: number
): number {
  if (n1 < 2 || n2 < 2) return 0;

  const pooledVariance = (
    ((n1 - 1) * stats1.stdDev * stats1.stdDev + (n2 - 1) * stats2.stdDev * stats2.stdDev) /
    (n1 + n2 - 2)
  );

  const standardError = Math.sqrt(pooledVariance * (1 / n1 + 1 / n2));

  if (standardError === 0) return 0;

  return (stats1.mean - stats2.mean) / standardError;
}

/**
 * Approximate p-value from t-statistic (using normal approximation for large df)
 */
function pValueFromT(t: number, df: number): number {
  if (df <= 0) return 1;

  // For large degrees of freedom, t-distribution approximates normal
  // Using simple approximation: p = 1 - CDF(|t|)
  const x = Math.abs(t);

  // Standard normal CDF approximation (error < 0.01%)
  const a1 = 0.254829592;
  const a2 = -0.284496736;
  const a3 = 1.421413741;
  const a4 = -1.453152027;
  const a5 = 1.061405429;
  const p = 0.3275911;

  const sign = x >= 0 ? 1 : -1;
  const z = Math.abs(x) / Math.sqrt(2);

  const t_val = 1.0 / (1.0 + p * z);
  const y = 1.0 - (((((a5 * t_val + a4) * t_val) + a3) * t_val + a2) * t_val + a1) * t_val * Math.exp(-z * z);

  const cdf = 0.5 * (1.0 + sign * y);

  // Two-tailed p-value
  return 2 * (1 - cdf);
}

/**
 * Check if experiment has reached target sample size
 */
export function isExperimentComplete(
  experiment: Experiment,
  results: ExperimentResult[]
): boolean {
  if (experiment.status === 'completed') return true;

  if (experiment.targetSampleSize) {
    return results.length >= experiment.targetSampleSize;
  }

  if (experiment.endDate) {
    return new Date() >= experiment.endDate;
  }

  return false;
}

/**
 * Get minimum sample size for desired statistical power
 * Uses simplified formula for comparing two proportions
 */
export function calculateMinSampleSize(
  baselineRate: number,
  minimumDetectableEffect: number,
  power: number = 0.8,
  significance: number = 0.05
): number {
  // Z-scores for power and significance
  const zAlpha = 1.96; // 95% confidence (two-tailed)
  const zBeta = power === 0.8 ? 0.84 : power === 0.9 ? 1.28 : 1.64;

  const p1 = baselineRate;
  const p2 = baselineRate + minimumDetectableEffect;
  const pBar = (p1 + p2) / 2;

  const n = (
    2 * pBar * (1 - pBar) * Math.pow(zAlpha + zBeta, 2) /
    Math.pow(p2 - p1, 2)
  );

  return Math.ceil(n);
}
