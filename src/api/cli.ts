#!/usr/bin/env node
/**
 * InfographAI API Server CLI
 *
 * Starts the REST API server for presentation generation.
 *
 * Usage:
 *   npx tsx src/api/cli.ts [options]
 *
 * Options:
 *   --port, -p     Port to listen on (default: 3000)
 *   --host, -h     Host to bind to (default: 0.0.0.0)
 *   --output, -o   Output directory for generated files (default: ./output)
 */

// Load environment variables from .env file
import dotenv from 'dotenv';
import { resolve } from 'path';

// Try loading from current directory first, then parent directory
dotenv.config();
dotenv.config({ path: resolve(process.cwd(), '..', '.env') });

import { startServer } from './server.js';

// Parse command line arguments
const args = process.argv.slice(2);

interface CliOptions {
  port?: number;
  host?: string;
  outputDir?: string;
}

function parseArgs(args: string[]): CliOptions {
  const options: CliOptions = {};

  for (let i = 0; i < args.length; i++) {
    const arg = args[i];
    const nextArg = args[i + 1];

    switch (arg) {
      case '--port':
      case '-p':
        options.port = parseInt(nextArg, 10);
        i++;
        break;
      case '--host':
      case '-h':
        options.host = nextArg;
        i++;
        break;
      case '--output':
      case '-o':
        options.outputDir = nextArg;
        i++;
        break;
      case '--help':
        printHelp();
        process.exit(0);
    }
  }

  return options;
}

function printHelp(): void {
  console.log(`
InfographAI API Server

Usage:
  npx tsx src/api/cli.ts [options]
  npm run server -- [options]

Options:
  --port, -p     Port to listen on (default: 3000, or PORT env var)
  --host, -h     Host to bind to (default: 0.0.0.0, or HOST env var)
  --output, -o   Output directory for files (default: ./output, or OUTPUT_DIR env var)
  --help         Show this help message

Environment Variables:
  PORT           Server port
  HOST           Server host
  OUTPUT_DIR     Output directory
  CORS_ORIGINS   Allowed CORS origins (comma-separated or *)
  ANTHROPIC_API_KEY  API key for Claude

Examples:
  # Start with defaults
  npm run server

  # Custom port
  npm run server -- -p 8080

  # Full configuration
  npm run server -- -p 8080 -h localhost -o ./presentations
`);
}

// Main
const options = parseArgs(args);

console.log('');
console.log('  _____        __                          _           _____ ');
console.log(' |_   _|      / _|                        | |         |_   _|');
console.log('   | |  _ __ | |_ ___   __ _ _ __ __ _ _ __ | |__   __ _  | |  ');
console.log("   | | | '_ \\|  _/ _ \\ / _` | '__/ _` | '_ \\| '_ \\ / _` | | |  ");
console.log('  _| |_| | | | || (_) | (_| | | | (_| | |_) | | | | (_| |_| |_ ');
console.log(' |_____|_| |_|_| \\___/ \\__, |_|  \\__,_| .__/|_| |_|\\__,_|_____|');
console.log('                        __/ |        | |                       ');
console.log('                       |___/         |_|                       ');
console.log('');
console.log(' AI-Powered Presentation Generation');
console.log('');

startServer(options).catch((error) => {
  console.error('Failed to start server:', error);
  process.exit(1);
});
