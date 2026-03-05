"""Test script for the slide quality validation system."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from slide_generator import SlideGenerator
from pathlib import Path

def test_validation():
    print("=" * 60)
    print("TESTING SLIDE QUALITY VALIDATION SYSTEM")
    print("=" * 60)

    # Check for API key
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("\nWARNING: ANTHROPIC_API_KEY not set!")
        print("Deck generation with validation requires Claude AI.")
        print("Set the environment variable and try again.")
        print("\nFalling back to single slide generation (no validation)...\n")

    # Initialize generator
    generator = SlideGenerator()

    # Check if Claude is available
    if generator.claude:
        print("[OK] Claude AI is configured and available")
    else:
        print("[!] Claude AI not available - will use rule-based fallback")

    # Cybersecurity consulting prompt
    prompt = """Create a deck that talks about consulting in cybersecurity.
    The deck should cover: introduction to cybersecurity consulting,
    key services offered, threat landscape overview,
    implementation methodology, case studies, and next steps."""

    print(f"\nPrompt: {prompt[:100]}...")
    print("\nGenerating deck with quality validation...\n")

    # Generate deck
    result = generator.generate(
        prompt=prompt,
        output_filename="test_validation_deck"
    )

    # Display results
    print("\n" + "=" * 60)
    print("GENERATION RESULTS")
    print("=" * 60)

    print(f"\nDeck Title: {result.get('title', 'N/A')}")
    print(f"Total Slides: {result.get('total_slides', 'N/A')}")
    print(f"Output File: {result.get('file_path', 'N/A')}")

    # Validation results
    if 'validation_results' in result and result['validation_results']:
        print("\n" + "-" * 40)
        print("VALIDATION RESULTS PER SLIDE")
        print("-" * 40)

        for v in result['validation_results']:
            status = "PASSED" if v.get('passed', False) else "FAILED"
            print(f"\nSlide {v.get('slide_index', '?')}:")
            print(f"  Score: {v.get('final_score', 0):.1f}/100 [{status}]")
            print(f"  Attempts: {v.get('attempts', 1)}")
            if v.get('issues'):
                print(f"  Issues: {', '.join(v['issues'][:3])}")

        print("\n" + "-" * 40)
        print("OVERALL QUALITY SUMMARY")
        print("-" * 40)
        print(f"Overall Quality Score: {result.get('overall_quality', 0):.1f}/100")
        print(f"All Slides Passed: {result.get('all_slides_passed', False)}")
    else:
        print("\nNo validation results found in response.")
        print("(Validator may not have run or may be unavailable)")

    print("\n" + "=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)

    return result


def test_validator_standalone():
    """Test the validator with mock content (no Claude needed)."""
    print("=" * 60)
    print("TESTING VALIDATOR STANDALONE (No Claude Required)")
    print("=" * 60)

    from slide_quality_validator import SlideQualityValidator, ValidationResult
    from slide_generator import SlideContent

    validator = SlideQualityValidator(quality_threshold=90.0)

    # Test 1: Good content
    print("\n--- Test 1: Good Quality Content ---")
    good_content = SlideContent(
        title="Cybersecurity Consulting Services",
        subtitle="Protecting Your Digital Assets",
        items=["Risk Assessment", "Security Audits", "Incident Response", "Compliance Support"],
        item_descriptions=[
            "Comprehensive evaluation of your security posture",
            "Deep-dive analysis of systems and vulnerabilities",
            "24/7 monitoring and rapid response capabilities",
            "Meeting regulatory requirements across industries"
        ],
        template_type="bullet_list"
    )
    result1 = validator.validate(good_content)
    print(f"Overall Score: {result1.overall_score:.1f}/100")
    print(f"Passed: {result1.passed}")
    print(f"Issues: {result1.issues[:3] if result1.issues else 'None'}")

    # Test 2: Bad content with placeholders
    print("\n--- Test 2: Bad Content (Placeholders) ---")
    bad_content = SlideContent(
        title="Title",
        subtitle="",
        items=["Point 1", "Item 2", "Step A"],
        item_descriptions=["", "", ""],
        template_type="bullet_list"
    )
    result2 = validator.validate(bad_content)
    print(f"Overall Score: {result2.overall_score:.1f}/100")
    print(f"Passed: {result2.passed}")
    print(f"Issues: {result2.issues}")

    # Test 3: Truncated content
    print("\n--- Test 3: Truncated Content ---")
    truncated_content = SlideContent(
        title="Implementation Methodology for Enterprise...",
        subtitle="",
        items=["Assessment Phase", "Planning and Design...", "Execution"],
        item_descriptions=[
            "Evaluate current state...",
            "Develop comprehensive strategy...",
            "Execute the implementation plan"
        ],
        template_type="process_flow_horizontal"
    )
    result3 = validator.validate(truncated_content)
    print(f"Overall Score: {result3.overall_score:.1f}/100")
    print(f"Passed: {result3.passed}")
    print(f"Issues: {result3.issues}")

    # Test 4: Too few items
    print("\n--- Test 4: Too Few Items ---")
    few_items = SlideContent(
        title="Key Services",
        subtitle="",
        items=["Consulting"],
        item_descriptions=["We provide consulting services"],
        template_type="funnel"
    )
    result4 = validator.validate(few_items)
    print(f"Overall Score: {result4.overall_score:.1f}/100")
    print(f"Passed: {result4.passed}")
    print(f"Issues: {result4.issues}")

    print("\n" + "=" * 60)
    print("STANDALONE VALIDATOR TESTS COMPLETE")
    print("=" * 60)

    return [result1, result2, result3, result4]


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--standalone":
        test_validator_standalone()
    else:
        test_validation()
