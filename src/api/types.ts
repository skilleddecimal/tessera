/**
 * API Types for InfographAI REST API
 */

export interface GenerationRequest {
  /** User prompt describing the presentation */
  prompt: string;
  /** Optional output format */
  format?: 'pptx' | 'pdf' | 'json';
  /** Optional brand customization */
  brand?: BrandCustomization;
  /** Whether to return plan only (no rendering) */
  planOnly?: boolean;
  /** Optional existing plan to use */
  plan?: unknown;
}

export interface BrandCustomization {
  /** Primary brand color (hex) */
  primaryColor?: string;
  /** Secondary brand color (hex) */
  secondaryColor?: string;
  /** Accent color (hex) */
  accentColor?: string;
  /** Background color (hex) */
  backgroundColor?: string;
  /** Company/brand name */
  companyName?: string;
  /** Logo URL or base64 */
  logo?: string;
  /** Font family for headings */
  headingFont?: string;
  /** Font family for body text */
  bodyFont?: string;
}

export interface GenerationJob {
  /** Unique job identifier */
  id: string;
  /** Job status */
  status: 'queued' | 'processing' | 'completed' | 'failed';
  /** Creation timestamp */
  createdAt: string;
  /** Last update timestamp */
  updatedAt: string;
  /** Original request */
  request: GenerationRequest;
  /** Progress percentage (0-100) */
  progress: number;
  /** Current stage description */
  stage?: string;
  /** Result (when completed) */
  result?: GenerationResult;
  /** Error message (when failed) */
  error?: string;
}

export interface GenerationResult {
  /** Path to generated file */
  filePath: string;
  /** File format */
  format: 'pptx' | 'pdf' | 'json';
  /** File size in bytes */
  fileSize: number;
  /** Number of slides */
  slideCount: number;
  /** Download URL */
  downloadUrl: string;
  /** Generation metadata */
  metadata: {
    duration: number;
    cacheHit: boolean;
    promptHash: string;
  };
  /** Quality control metrics */
  quality?: {
    /** Overall quality score (0-100) */
    score: number;
    /** Whether quality threshold (70) was met */
    pass: boolean;
    /** Number of auto-fix iterations performed */
    fixIterations: number;
    /** Defect summaries that could not be auto-fixed */
    unfixedDefects: string[];
  };
}

export interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: {
    code: string;
    message: string;
    details?: unknown;
  };
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
  hasMore: boolean;
}

export interface HealthStatus {
  status: 'healthy' | 'degraded' | 'unhealthy';
  version: string;
  uptime: number;
  services: {
    api: 'up' | 'down';
    queue: 'up' | 'down';
    cache: 'up' | 'down';
    claude: 'up' | 'down';
  };
}

export interface EditTrackingEntry {
  /** Edit identifier */
  id: string;
  /** Job/presentation ID */
  jobId: string;
  /** Type of edit */
  editType: 'text' | 'layout' | 'style' | 'element' | 'delete' | 'add';
  /** Slide index affected */
  slideIndex: number;
  /** Element ID affected (if applicable) */
  elementId?: string;
  /** Previous value */
  previousValue: unknown;
  /** New value */
  newValue: unknown;
  /** Timestamp */
  timestamp: string;
  /** User identifier (if available) */
  userId?: string;
}
