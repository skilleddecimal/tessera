import Anthropic from '@anthropic-ai/sdk';
import type { NarrativePlan } from '../types/index.js';
import { buildSystemPrompt } from './system-prompt.js';
import { parseNarrativeResponse, ParseError } from './response-parser.js';

/**
 * Error thrown when narrative analysis fails.
 */
export class NarratorError extends Error {
  constructor(
    message: string,
    public readonly cause?: Error,
    public readonly raw?: string
  ) {
    super(message);
    this.name = 'NarratorError';
  }
}

/**
 * Options for narrative analysis.
 */
export interface AnalyzeOptions {
  /** Domain for specialized prompt modules */
  domain?: string;
  /** Claude model to use (default: claude-haiku-4-5-20251001) */
  model?: string;
  /** Maximum number of slides to generate (default: 10) */
  maxSlides?: number;
  /** API key override (default: ANTHROPIC_API_KEY env var) */
  apiKey?: string;
  /** Maximum tokens for response (default: 4096) */
  maxTokens?: number;
}

/**
 * Default options for narrative analysis.
 */
const DEFAULT_OPTIONS: Required<Omit<AnalyzeOptions, 'domain' | 'apiKey'>> = {
  model: 'claude-haiku-4-5-20251001',
  maxSlides: 10,
  maxTokens: 4096,
};

/**
 * Analyze a user prompt and generate a narrative plan.
 *
 * @param prompt - The user's description of the presentation
 * @param options - Configuration options
 * @returns A typed NarrativePlan ready for composition
 * @throws NarratorError on API or parsing failures
 */
export async function analyzeNarrative(
  prompt: string,
  options?: AnalyzeOptions
): Promise<NarrativePlan> {
  const opts = { ...DEFAULT_OPTIONS, ...options };

  // Build the system prompt
  const systemPrompt = buildSystemPrompt(opts.domain);

  // Build the user prompt with constraints
  const userPrompt = buildUserPrompt(prompt, opts.maxSlides);

  // Initialize Anthropic client
  const client = new Anthropic({
    apiKey: opts.apiKey || process.env.ANTHROPIC_API_KEY,
  });

  if (!client.apiKey) {
    throw new NarratorError(
      'ANTHROPIC_API_KEY environment variable is required'
    );
  }

  let rawResponse: string;

  try {
    // Call Claude API
    const message = await client.messages.create({
      model: opts.model,
      max_tokens: opts.maxTokens,
      system: systemPrompt,
      messages: [
        {
          role: 'user',
          content: userPrompt,
        },
      ],
    });

    // Extract text content from response
    const textContent = message.content.find(block => block.type === 'text');
    if (!textContent || textContent.type !== 'text') {
      throw new NarratorError('No text content in API response');
    }

    rawResponse = textContent.text;
  } catch (error) {
    if (error instanceof NarratorError) throw error;

    const apiError = error as Error;
    throw new NarratorError(
      `Claude API call failed: ${apiError.message}`,
      apiError
    );
  }

  // Parse and validate the response
  try {
    return parseNarrativeResponse(rawResponse);
  } catch (error) {
    if (error instanceof ParseError) {
      throw new NarratorError(
        `Failed to parse Claude response: ${error.message}`,
        error,
        rawResponse
      );
    }
    throw error;
  }
}

/**
 * Build the user prompt with formatting instructions.
 */
function buildUserPrompt(prompt: string, maxSlides: number): string {
  return `Create a presentation based on this description:

${prompt}

Requirements:
- Generate between 3 and ${maxSlides} slides as appropriate for the content
- First slide should be a title_slide
- Last slide should be a closing_slide with a call-to-action
- Select the most appropriate layout archetype for each slide's content
- Extract all statistics, features, and process steps from the description
- If the content describes a system architecture or process flow, include a graph definition
- Return ONLY the JSON object, no other text`;
}

/**
 * Test the Claude API connection.
 * Returns true if connection is successful.
 */
export async function testConnection(apiKey?: string): Promise<boolean> {
  const client = new Anthropic({
    apiKey: apiKey || process.env.ANTHROPIC_API_KEY,
  });

  try {
    const message = await client.messages.create({
      model: 'claude-haiku-4-5-20251001',
      max_tokens: 10,
      messages: [{ role: 'user', content: 'Reply with: OK' }],
    });

    return message.content.some(
      block => block.type === 'text' && block.text.includes('OK')
    );
  } catch {
    return false;
  }
}

/**
 * Estimate token count for a prompt (rough approximation).
 * Claude uses ~4 characters per token on average.
 */
export function estimateTokens(text: string): number {
  return Math.ceil(text.length / 4);
}
