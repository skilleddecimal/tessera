// Narrator module exports

export {
  analyzeNarrative,
  testConnection,
  estimateTokens,
  NarratorError,
  type AnalyzeOptions,
} from './claude-client.js';

export {
  buildSystemPrompt,
  getAvailableDomains,
} from './system-prompt.js';

export {
  parseNarrativeResponse,
  extractLayouts,
  ParseError,
} from './response-parser.js';
