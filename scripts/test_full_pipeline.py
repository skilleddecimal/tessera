"""
End-to-End Pipeline Test for InfographAI

Tests the FULL pipeline from prompt to PPTX with comprehensive logging:
1. Prompt Input
2. Claude API Content Generation
3. Template Selection (type + learned style)
4. Style/Color Selection
5. Shape Selection & Composition
6. Content Constraint Enforcement
7. Validation System
8. PPTX Generation

Run: python test_full_pipeline.py
"""

import os
import sys
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

# Add scripts directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Setup logging with colors
class ColorFormatter(logging.Formatter):
    COLORS = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[35m',  # Magenta
        'RESET': '\033[0m'
    }

    def format(self, record):
        color = self.COLORS.get(record.levelname, self.COLORS['RESET'])
        reset = self.COLORS['RESET']
        record.msg = f"{color}{record.msg}{reset}"
        return super().format(record)


def setup_logging():
    """Configure detailed logging for pipeline tracing."""
    # Create logs directory
    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)

    # File handler (detailed)
    log_file = log_dir / f"pipeline_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s'
    ))

    # Console handler (summary)
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(ColorFormatter(
        '%(levelname)-8s | %(message)s'
    ))

    # Root logger
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(file_handler)
    root.addHandler(console_handler)

    return log_file


# Pipeline stage loggers
logger_main = logging.getLogger("PIPELINE")
logger_claude = logging.getLogger("CLAUDE")
logger_selection = logging.getLogger("SELECTION")
logger_content = logging.getLogger("CONTENT")
logger_validation = logging.getLogger("VALIDATION")
logger_render = logging.getLogger("RENDER")


def log_section(title: str):
    """Log a section header."""
    border = "=" * 60
    logger_main.info(border)
    logger_main.info(f" {title}")
    logger_main.info(border)


def log_subsection(title: str):
    """Log a subsection header."""
    logger_main.info(f"\n--- {title} ---")


def test_full_pipeline(prompt: str, color_palette: str = "professional") -> Dict[str, Any]:
    """
    Run the complete pipeline with detailed logging.

    Returns:
        Dict with test results including success status, timings, and details
    """
    results = {
        "success": False,
        "prompt": prompt,
        "stages": {},
        "timings": {},
        "errors": [],
        "output_file": None
    }

    start_time = datetime.now()

    # ══════════════════════════════════════════════════════════════════════════════
    # STAGE 1: Environment Check
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("STAGE 1: ENVIRONMENT CHECK")

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        logger_main.error("ANTHROPIC_API_KEY not set! Claude AI features will be unavailable.")
        results["errors"].append("ANTHROPIC_API_KEY not set")
    else:
        logger_main.info(f"API Key: {api_key[:8]}...{api_key[-4:]} (configured)")

    # Import and check components
    try:
        from slide_generator import SlideGenerator
        logger_main.info("SlideGenerator: OK")
    except ImportError as e:
        logger_main.error(f"SlideGenerator import failed: {e}")
        results["errors"].append(str(e))
        return results

    try:
        from template_registry import TemplateRegistry
        logger_main.info("TemplateRegistry: OK")
    except ImportError as e:
        logger_main.warning(f"TemplateRegistry not available: {e}")

    try:
        from selection_engine import SelectionEngine, get_selection_engine
        logger_main.info("SelectionEngine: OK")
    except ImportError as e:
        logger_main.warning(f"SelectionEngine not available: {e}")

    try:
        from slide_quality_validator import SlideQualityValidator
        logger_main.info("SlideQualityValidator: OK")
    except ImportError as e:
        logger_main.warning(f"SlideQualityValidator not available: {e}")

    try:
        from claude_integration import ClaudeSlideGenerator
        logger_main.info("ClaudeSlideGenerator: OK")
    except ImportError as e:
        logger_main.warning(f"ClaudeSlideGenerator not available: {e}")

    results["stages"]["environment"] = "OK"

    # ══════════════════════════════════════════════════════════════════════════════
    # STAGE 2: Initialize Generator
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("STAGE 2: INITIALIZE GENERATOR")

    output_dir = Path(__file__).parent.parent / "learning" / "outputs" / "pipeline_tests"
    output_dir.mkdir(parents=True, exist_ok=True)

    generator = SlideGenerator(str(output_dir), api_key=api_key)

    # Log component status
    logger_main.info(f"Output directory: {output_dir}")
    logger_main.info(f"Claude AI available: {generator.claude is not None}")
    logger_main.info(f"Template Registry available: {generator.registry is not None}")
    logger_main.info(f"Selection Engine available: {generator.selection_engine is not None}")
    logger_main.info(f"Pre-validator available: {generator.pre_validator is not None}")

    if generator.registry:
        # Check learned templates
        try:
            from db_interface import get_db
            db = get_db()
            template_types = ["funnel", "timeline", "process_flow_horizontal", "comparison"]
            for tt in template_types:
                styles = db.get_template_styles(tt)
                if styles:
                    logger_main.info(f"Learned '{tt}' styles: {len(styles)}")
                else:
                    logger_main.debug(f"No learned styles for '{tt}'")
        except Exception as e:
            logger_main.warning(f"Could not check learned templates: {e}")

    results["stages"]["initialization"] = "OK"

    # ══════════════════════════════════════════════════════════════════════════════
    # STAGE 3: Prompt Analysis & Content Generation (Claude)
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("STAGE 3: PROMPT ANALYSIS & CONTENT GENERATION")

    logger_claude.info(f"Input prompt: {prompt}")
    logger_claude.info(f"Color palette: {color_palette}")

    # Detect template type
    detected_type = generator.detect_template(prompt)
    logger_selection.info(f"Detected template type: {detected_type}")

    # Get constraints from learned template
    constraints = None
    if generator.registry:
        try:
            learned_template = generator.registry.select_template(
                template_type=detected_type,
                title="",
                items=[],
                selection_mode="semantic"
            )
            if learned_template:
                logger_selection.info(f"Selected learned template: {learned_template.name}")
                logger_selection.debug(f"Template ID: {learned_template.id}")
                if hasattr(learned_template, 'layout_rules') and learned_template.layout_rules:
                    rules = learned_template.layout_rules
                    constraints = {
                        'label_max_chars': getattr(rules, 'label_max_chars', 25),
                        'max_items': getattr(rules, 'max_items', 10),
                        'description_max_chars': getattr(rules, 'description_max_chars', 50),
                    }
                    logger_selection.info(f"Constraints from template: {json.dumps(constraints)}")

                # Check for design language
                if hasattr(learned_template, 'design_language') and learned_template.design_language:
                    dl = learned_template.design_language
                    logger_selection.info(f"Design language: tone={getattr(dl, 'tone', 'N/A')}, "
                                         f"density={getattr(dl, 'density', 'N/A')}, "
                                         f"formality={getattr(dl, 'formality', 'N/A')}")
            else:
                logger_selection.info("No learned template found - using defaults")
        except Exception as e:
            logger_selection.warning(f"Could not get learned template: {e}")

    results["stages"]["template_detection"] = detected_type

    # ══════════════════════════════════════════════════════════════════════════════
    # STAGE 4: Generate Slides (Full Pipeline)
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("STAGE 4: GENERATE SLIDES (FULL PIPELINE)")

    generation_start = datetime.now()

    try:
        result = generator.generate(
            prompt=prompt,
            color_palette=color_palette,
            selection_mode="semantic"
        )
        generation_time = (datetime.now() - generation_start).total_seconds()
        results["timings"]["generation"] = generation_time

        logger_main.info(f"Generation completed in {generation_time:.2f}s")

        # Log Claude's response details
        if result.get("ai_generated"):
            logger_claude.info("Content generated by Claude AI")
            logger_claude.info(f"Title: {result.get('title', 'N/A')}")
            logger_claude.info(f"Template type: {result.get('template_type', 'N/A')}")
            logger_claude.info(f"Items: {result.get('items', [])}")
            if result.get('item_descriptions'):
                logger_claude.info(f"Descriptions: {result.get('item_descriptions', [])}")
        else:
            logger_claude.warning("Content NOT generated by Claude (fallback used)")

        # Check if it's a deck
        is_deck = result.get("is_deck", False)
        slide_count = result.get("slide_count", 1)
        logger_main.info(f"Generated {'deck' if is_deck else 'single slide'} with {slide_count} slide(s)")

        if is_deck and result.get("slides"):
            log_subsection("Deck Slides Summary")
            for i, slide in enumerate(result["slides"]):
                logger_main.info(f"  Slide {i+1}: {slide.get('title', 'Untitled')} [{slide.get('template_type', 'unknown')}]")

        results["stages"]["generation"] = "OK"
        results["output_file"] = result.get("file_path")

    except Exception as e:
        logger_main.error(f"Generation failed: {e}")
        results["errors"].append(str(e))
        results["stages"]["generation"] = "FAILED"
        return results

    # ══════════════════════════════════════════════════════════════════════════════
    # STAGE 5: Validation Results
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("STAGE 5: VALIDATION RESULTS")

    validation_results = result.get("validation_results", [])
    if validation_results:
        for v in validation_results:
            slide_idx = v.get("slide_index", "?")
            score = v.get("final_score", 0)
            passed = v.get("passed", False)
            attempts = v.get("attempts", 1)

            status = "PASSED" if passed else "FAILED"
            level = logging.INFO if passed else logging.WARNING

            logger_validation.log(level, f"Slide {slide_idx}: {score:.1f}/100 [{status}] (attempts: {attempts})")

            if v.get("issues"):
                for issue in v["issues"][:5]:
                    logger_validation.debug(f"  - {issue}")

        overall = result.get("overall_quality", 0)
        all_passed = result.get("all_slides_passed", False)

        if all_passed:
            logger_validation.info(f"Overall Quality: {overall:.1f}/100 - ALL SLIDES PASSED")
        else:
            logger_validation.warning(f"Overall Quality: {overall:.1f}/100 - SOME SLIDES FAILED")

        results["stages"]["validation"] = {
            "overall_score": overall,
            "all_passed": all_passed,
            "slide_count": len(validation_results)
        }
    else:
        logger_validation.warning("No validation results available")
        results["stages"]["validation"] = "NO_RESULTS"

    # ══════════════════════════════════════════════════════════════════════════════
    # STAGE 6: Output Verification
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("STAGE 6: OUTPUT VERIFICATION")

    output_path = result.get("file_path")
    if output_path and Path(output_path).exists():
        file_size = Path(output_path).stat().st_size
        logger_render.info(f"Output file: {output_path}")
        logger_render.info(f"File size: {file_size:,} bytes ({file_size/1024:.1f} KB)")

        # Try to open and verify the PPTX
        try:
            from pptx import Presentation
            prs = Presentation(output_path)
            actual_slides = len(prs.slides)
            logger_render.info(f"PPTX verified: {actual_slides} slides")

            # Log shape counts per slide
            for i, slide in enumerate(prs.slides):
                shape_count = len(slide.shapes)
                logger_render.debug(f"  Slide {i+1}: {shape_count} shapes")

            results["stages"]["output"] = "VERIFIED"
        except Exception as e:
            logger_render.error(f"Could not verify PPTX: {e}")
            results["stages"]["output"] = "VERIFICATION_FAILED"
    else:
        logger_render.error(f"Output file not found: {output_path}")
        results["stages"]["output"] = "FILE_NOT_FOUND"

    # ══════════════════════════════════════════════════════════════════════════════
    # SUMMARY
    # ══════════════════════════════════════════════════════════════════════════════
    log_section("PIPELINE TEST SUMMARY")

    total_time = (datetime.now() - start_time).total_seconds()
    results["timings"]["total"] = total_time

    # Determine overall success
    # Pipeline is successful if generation and output work, even without Claude
    has_critical_errors = any(e for e in results["errors"] if "ANTHROPIC_API_KEY" not in e)
    results["success"] = (
        results["stages"].get("generation") == "OK" and
        results["stages"].get("output") == "VERIFIED" and
        not has_critical_errors
    )

    # Add note about Claude availability
    if "ANTHROPIC_API_KEY not set" in str(results["errors"]):
        results["claude_available"] = False
        results["note"] = "Pipeline works but Claude AI not available - using fallback content generation"
    else:
        results["claude_available"] = True

    if results["success"]:
        if results.get("claude_available"):
            logger_main.info("PIPELINE TEST: SUCCESS (Full Claude AI pipeline)")
        else:
            logger_main.info("PIPELINE TEST: SUCCESS (Fallback mode - no Claude API key)")
    else:
        logger_main.error("PIPELINE TEST: FAILED")
        for error in results["errors"]:
            if "ANTHROPIC_API_KEY" not in error:
                logger_main.error(f"  - {error}")

    logger_main.info(f"Total time: {total_time:.2f}s")
    logger_main.info(f"Output: {results.get('output_file', 'N/A')}")

    return results


def run_multiple_tests():
    """Run multiple test prompts to verify pipeline consistency."""
    test_prompts = [
        {
            "prompt": "Create a sales funnel showing: Awareness (10,000 visitors), Interest (5,000 leads), Consideration (2,000 qualified), Intent (800 opportunities), Purchase (320 customers)",
            "expected_template": "funnel",
            "palette": "professional"
        },
        {
            "prompt": "Show a 4-step customer onboarding process: Sign Up, Profile Setup, Training, Go Live",
            "expected_template": "process_flow_horizontal",
            "palette": "vibrant"
        },
        {
            "prompt": "Create a comparison between Old Testament and New Testament: themes, timeline, key figures",
            "expected_template": "comparison",
            "palette": "professional"
        },
        {
            "prompt": "Create a comprehensive deck about machine learning: introduction, types of ML, common algorithms, real-world applications, implementation steps, and future trends",
            "expected_template": "deck",
            "palette": "tech"
        }
    ]

    log_section("RUNNING MULTIPLE PIPELINE TESTS")
    logger_main.info(f"Testing {len(test_prompts)} different prompts\n")

    all_results = []

    for i, test in enumerate(test_prompts):
        logger_main.info(f"\n{'='*60}")
        logger_main.info(f"TEST {i+1}/{len(test_prompts)}: {test['expected_template'].upper()}")
        logger_main.info(f"{'='*60}\n")

        result = test_full_pipeline(
            prompt=test["prompt"],
            color_palette=test.get("palette", "professional")
        )

        result["test_name"] = test["expected_template"]
        result["expected_template"] = test["expected_template"]
        all_results.append(result)

        logger_main.info("")

    # Final summary
    log_section("ALL TESTS SUMMARY")

    passed = sum(1 for r in all_results if r["success"])
    failed = len(all_results) - passed

    logger_main.info(f"Total: {len(all_results)} tests")
    logger_main.info(f"Passed: {passed}")
    logger_main.info(f"Failed: {failed}")

    if failed > 0:
        logger_main.warning("Failed tests:")
        for r in all_results:
            if not r["success"]:
                logger_main.warning(f"  - {r.get('test_name', 'unknown')}: {r.get('errors', [])}")

    return all_results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="InfographAI Full Pipeline Test")
    parser.add_argument("--prompt", "-p", type=str, help="Custom prompt to test")
    parser.add_argument("--palette", type=str, default="professional", help="Color palette")
    parser.add_argument("--all", "-a", action="store_true", help="Run all test prompts")
    args = parser.parse_args()

    # Setup logging
    log_file = setup_logging()
    logger_main.info(f"Log file: {log_file}")

    if args.all:
        results = run_multiple_tests()
    elif args.prompt:
        results = test_full_pipeline(args.prompt, args.palette)
    else:
        # Default test: Single funnel slide
        default_prompt = """Create a sales funnel for Q1 2026 showing:
        - Awareness: 10,000 website visitors
        - Interest: 5,000 qualified leads
        - Evaluation: 2,500 demos scheduled
        - Intent: 1,200 proposals sent
        - Purchase: 480 closed deals"""

        results = test_full_pipeline(default_prompt, "professional")

    print(f"\nLog file saved to: {log_file}")
