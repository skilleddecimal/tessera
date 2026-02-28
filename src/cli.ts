#!/usr/bin/env node
/**
 * InfographAI CLI
 *
 * Generate presentations from the command line.
 *
 * Usage:
 *   npx tsx src/cli.ts "Your presentation description" [options]
 *
 * Options:
 *   --output, -o    Output file path (default: output.pptx)
 *   --domain, -d    Domain for specialized prompts (cybersecurity, finance, marketing, engineering)
 *   --plan-only     Output the narrative plan without generating PPTX
 *   --help, -h      Show help
 *
 * Environment:
 *   ANTHROPIC_API_KEY    Required for API calls
 */

import { generate } from './index.js';

interface CliOptions {
  prompt: string;
  output: string;
  domain?: string;
  planOnly: boolean;
  help: boolean;
}

function parseArgs(args: string[]): CliOptions {
  const options: CliOptions = {
    prompt: '',
    output: 'output.pptx',
    planOnly: false,
    help: false,
  };

  let i = 0;
  while (i < args.length) {
    const arg = args[i];

    if (arg === '--help' || arg === '-h') {
      options.help = true;
    } else if (arg === '--output' || arg === '-o') {
      options.output = args[++i] || 'output.pptx';
    } else if (arg === '--domain' || arg === '-d') {
      options.domain = args[++i];
    } else if (arg === '--plan-only') {
      options.planOnly = true;
    } else if (!arg.startsWith('-')) {
      // Accumulate non-flag arguments as the prompt
      if (options.prompt) {
        options.prompt += ' ' + arg;
      } else {
        options.prompt = arg;
      }
    }

    i++;
  }

  return options;
}

function showHelp(): void {
  console.log(`
InfographAI - AI-Powered Presentation Generator

Usage:
  npx tsx src/cli.ts "<prompt>" [options]

Arguments:
  <prompt>          Description of the presentation to generate

Options:
  -o, --output      Output file path (default: output.pptx)
  -d, --domain      Domain specialization:
                      cybersecurity, finance, marketing, engineering
      --plan-only   Output narrative plan JSON without generating PPTX
  -h, --help        Show this help message

Environment Variables:
  ANTHROPIC_API_KEY Required for Claude API calls

Examples:
  # Basic generation
  npx tsx src/cli.ts "Create a 5-slide pitch for a SaaS product"

  # With options
  npx tsx src/cli.ts "Explain our security architecture" -d cybersecurity -o security-deck.pptx

  # Plan only (for debugging)
  npx tsx src/cli.ts "Company quarterly results" --plan-only
`);
}

async function main(): Promise<void> {
  // Skip node and script path
  const args = process.argv.slice(2);

  if (args.length === 0) {
    showHelp();
    process.exit(0);
  }

  const options = parseArgs(args);

  if (options.help) {
    showHelp();
    process.exit(0);
  }

  if (!options.prompt) {
    console.error('Error: No prompt provided');
    console.error('Run with --help for usage information');
    process.exit(1);
  }

  // Check for API key
  if (!process.env.ANTHROPIC_API_KEY) {
    console.error('Error: ANTHROPIC_API_KEY environment variable is required');
    process.exit(1);
  }

  console.log('InfographAI - Generating presentation...');
  console.log(`Prompt: "${options.prompt.substring(0, 100)}${options.prompt.length > 100 ? '...' : ''}"`);

  if (options.domain) {
    console.log(`Domain: ${options.domain}`);
  }

  try {
    const startTime = Date.now();

    const result = await generate(options.prompt, {
      outputPath: options.output,
      domain: options.domain,
      planOnly: options.planOnly,
    });

    const elapsed = ((Date.now() - startTime) / 1000).toFixed(2);

    if (options.planOnly) {
      console.log('\n--- Narrative Plan ---');
      console.log(JSON.stringify(result.plan, null, 2));
    } else {
      console.log(`\nGenerated ${result.slideCount} slides`);
      console.log(`Output: ${result.outputPath}`);

      // Display quality metrics
      const qualityStatus = result.qualityPass ? 'PASS' : 'NEEDS REVIEW';
      console.log(`\nQuality: ${result.qualityScore.toFixed(0)}/100 [${qualityStatus}]`);
      if (result.fixIterations > 0) {
        console.log(`Auto-fixes applied: ${result.fixIterations} iteration(s)`);
      }
      if (result.unfixedDefects.length > 0) {
        console.log(`Unfixed issues: ${result.unfixedDefects.length}`);
        result.unfixedDefects.slice(0, 3).forEach(d => {
          console.log(`  - ${d.message}`);
        });
        if (result.unfixedDefects.length > 3) {
          console.log(`  ... and ${result.unfixedDefects.length - 3} more`);
        }
      }
    }

    console.log(`Time: ${elapsed}s`);

    // Show slide summary
    console.log('\nSlide Summary:');
    result.plan.slides.forEach((slide, i) => {
      console.log(`  ${i + 1}. [${slide.layout}] ${slide.title || slide.role}`);
    });

  } catch (error) {
    console.error('\nGeneration failed:');
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}

// Run CLI
main().catch(error => {
  console.error('Unexpected error:', error);
  process.exit(1);
});
