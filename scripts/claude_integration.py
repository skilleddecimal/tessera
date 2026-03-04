"""
Claude AI Integration for InfographAI

Uses Claude API to intelligently parse prompts and generate slide content.
"""

import os
import json
import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False
    print("[Warning] anthropic package not installed. Run: pip install anthropic")


def _smart_truncate(text: str, max_chars: int) -> str:
    """
    Truncate to fit, ONLY at sentence boundaries to preserve complete thoughts.
    NO "…" or "..." artifacts - these trigger validator penalties.
    If no sentence boundary, fall back to word boundary (without adding periods).
    """
    if not text or len(text) <= max_chars:
        return text

    truncated = text[:max_chars]

    # First try: find last sentence boundary (period, !, or ?)
    # Must find punctuation followed by space or at end
    for punct in ['. ', '! ', '? ']:
        last_sentence = truncated.rfind(punct)
        if last_sentence > max_chars * 0.4:  # Keep at least 40% of content
            return truncated[:last_sentence + 1].strip()

    # Check for sentence ending at exact end of truncation
    if truncated and truncated[-1] in '.!?':
        return truncated.strip()

    # Fallback: word boundary without adding period (preserves natural ending)
    last_space = truncated.rfind(' ')
    if last_space > max_chars * 0.5:
        truncated = truncated[:last_space]

    # Remove trailing punctuation that looks incomplete
    return truncated.rstrip('.,;:-–—').strip()


@dataclass
class SpeakerNotes:
    """Speaker notes for presentation delivery."""
    talking_points: List[str]  # Key points to expand on verbally
    transition_to_next: Optional[str] = None  # How to transition to next slide
    anticipated_questions: Optional[List[Dict[str, str]]] = None  # Q&A prep
    key_insight: Optional[str] = None  # The "so what?" statement


@dataclass
class SlideContent:
    """Structured content for a slide."""
    title: str
    subtitle: Optional[str]
    items: List[str]
    item_descriptions: Optional[List[str]]
    template_type: str
    color_suggestion: Optional[str]
    notes: Optional[str]
    funnel_style: Optional[str] = None  # horizontal, trapezoid, numbered, paired, split
    # Oratory Excellence Fields
    speaker_notes: Optional[SpeakerNotes] = None
    narrative_purpose: Optional[str] = None  # "introduce", "explain", "conclude"
    call_to_action: Optional[str] = None


@dataclass
class DeckContent:
    """Structured content for a multi-slide deck."""
    deck_title: str
    slides: List[SlideContent]
    is_deck: bool = True  # True for multi-slide, False for single slide
    theme_suggestion: Optional[str] = None


# Template type descriptions for Claude
TEMPLATE_DESCRIPTIONS = """
Available template types:
- funnel: Narrowing stages from top to bottom (sales funnels, conversion funnels)
- pyramid: Expanding layers from top to bottom (hierarchy, Maslow's needs)
- process_flow_horizontal: Left-to-right step flow (workflows, procedures)
- timeline: Horizontal timeline with events (history, roadmap, milestones)
- cycle_diagram: Circular repeating process (PDCA, continuous improvement)
- comparison: Side-by-side comparison (pros/cons, before/after, vs)
- bullet_list: Vertical list of points (features, benefits, tips)
- hierarchy: Tree structure (org charts, classifications)
- matrix: 2x2 or grid layout (SWOT, BCG matrix)
- stats: Large numbers/metrics display (KPIs, statistics)

Funnel styles (only if template_type is "funnel"):
- horizontal: Horizontal bars with values on right (sales pipelines, lead generation)
- trapezoid: Classic V-shaped narrowing funnel (conversion funnels, customer journey)
- numbered: Right-aligned bars with step numbers (processes, workflows, phases)
- paired: Centered paired bars with circle connectors (comparisons, metrics, KPIs)
- split: Split bars with value on white portion, label on colored (totals, counts, volumes)
"""

# Text limits per template type for deck generation
# These are approximate limits - shape-specific constraints are more precise
TEMPLATE_TEXT_LIMITS = """
TEXT LIMITS BY TEMPLATE TYPE (character counts):
- title slide: title max 60 chars, subtitle max 80 chars
- bullet_list: items max 90 chars each, max 8 items
- comparison: headers max 40 chars, items max 50 chars, max 8 items (4 per side)
- timeline: labels max 16 chars, descriptions max 24 chars, max 6 items
- funnel: labels max 35 chars (decreasing for narrow stages), max 6 items
- pyramid: labels max 35 chars, max 5 items
- process_flow_horizontal: labels max 20 chars, max 6 items
- cycle_diagram: labels max 15 chars, max 6 items
- hierarchy: labels max 20 chars, max 7 items
- stats: stat values max 10 chars, labels max 40 chars, max 4 items

IMPORTANT: Keep text concise to fit shapes. Abbreviate if needed.
"""

# Minimum item counts per template type (to avoid "too few items" penalty)
TEMPLATE_MIN_ITEMS = {
    "comparison": 6,  # 3 per side minimum
    "bullet_list": 3,
    "timeline": 3,
    "process_flow_horizontal": 3,
    "cycle_diagram": 3,
    "stats": 2,
    "funnel": 3,
    "pyramid": 3,
    "hierarchy": 3,
    "title": 0,  # Title slides don't need items
}

# Common words to filter out when extracting title keywords
COMMON_WORDS = {'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'for', 'on', 'with', 'is', 'are', 'vs', 'versus', 'by', 'at', 'from', 'as'}


def _extract_title_keywords(title: str) -> List[str]:
    """Extract meaningful keywords from a title for content alignment."""
    if not title:
        return []
    words = re.findall(r'\b\w+\b', title.lower())
    keywords = [w for w in words if w not in COMMON_WORDS and len(w) > 2]
    return keywords[:5]  # Return top 5 keywords


class ClaudeSlideGenerator:
    """Uses Claude to generate intelligent slide content."""

    def __init__(self, api_key: str = None):
        if not ANTHROPIC_AVAILABLE:
            raise ImportError("anthropic package required. Install with: pip install anthropic")

        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY not found. Set it as environment variable or pass to constructor.")

        self.client = anthropic.Anthropic(api_key=self.api_key)
        self.model = "claude-sonnet-4-20250514"

    def generate_content(self, prompt: str, color_palette: str = "professional") -> SlideContent:
        """Generate slide content from a natural language prompt."""

        system_prompt = f"""You are a presentation design expert. Given a user's request, generate structured content for a PowerPoint slide.

{TEMPLATE_DESCRIPTIONS}

Respond ONLY with valid JSON in this exact format:
{{
    "title": "Main slide title",
    "subtitle": "Optional subtitle or null",
    "items": ["Item 1", "Item 2", "Item 3"],
    "item_descriptions": ["Brief description 1", "Brief description 2", "Brief description 3"],
    "template_type": "one of the template types listed above",
    "funnel_style": "horizontal/trapezoid/numbered/paired/split or null (only if template_type is funnel)",
    "color_suggestion": "warm/cool/professional/blue/green or null",
    "notes": "Any additional context or null"
}}

Guidelines:
- Generate 3-8 items depending on the content type
- Keep item labels concise (2-4 words each)
- Item descriptions should be one sentence max or numeric values like "1,500", "85%", "$2.5M"
- Choose the most appropriate template_type for the content
- Title should be clear and professional
- If the user mentions specific items, use those exactly
- If vague, generate relevant, professional content for the topic

Funnel style selection (when template_type is "funnel"):
- horizontal: Best for sales pipelines with lead counts (e.g., "5,000 leads", "2,500 qualified")
- trapezoid: Best for conversion funnels showing percentages (e.g., "100%", "75%", "45%")
- numbered: Best for sequential processes with distinct phases (e.g., "Phase 1", "Stage 2")
- paired: Best for side-by-side comparisons with metrics (e.g., "85% retention")
- split: Best for volume/count data with clear numbers (e.g., "10,000 users", "5,000 active")
Always select a funnel_style when template_type is "funnel" - DO NOT leave it null."""

        user_message = f"Create slide content for: {prompt}"

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_message}
                ]
            )

            # Extract the response text
            response_text = response.content[0].text.strip()

            # Parse JSON from response
            # Handle potential markdown code blocks
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0].strip()
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0].strip()

            data = json.loads(response_text)

            return SlideContent(
                title=data.get("title", "Untitled"),
                subtitle=data.get("subtitle"),
                items=data.get("items", []),
                item_descriptions=data.get("item_descriptions"),
                template_type=data.get("template_type", "process_flow_horizontal"),
                color_suggestion=data.get("color_suggestion"),
                notes=data.get("notes"),
                funnel_style=data.get("funnel_style")
            )

        except json.JSONDecodeError as e:
            print(f"[Claude] JSON parse error: {e}")
            print(f"[Claude] Response was: {response_text}")
            # Fallback to basic content
            return self._fallback_content(prompt)
        except Exception as e:
            print(f"[Claude] API error: {e}")
            return self._fallback_content(prompt)

    def _fallback_content(self, prompt: str) -> SlideContent:
        """Fallback content if Claude fails."""
        # Extract basic title from prompt
        words = prompt.split()[:6]
        title = " ".join(w.capitalize() for w in words if len(w) > 2)

        return SlideContent(
            title=title or "Presentation",
            subtitle=None,
            items=["Point 1", "Point 2", "Point 3", "Point 4"],
            item_descriptions=None,
            template_type="bullet_list",
            color_suggestion="professional",
            notes="Generated with fallback due to API error"
        )

    def generate_content_with_constraints(
        self,
        prompt: str,
        constraints: Dict[str, Any] = None,
        color_palette: str = "professional",
        template_constraints: Any = None  # TemplateConstraints object
    ) -> SlideContent:
        """
        Generate slide content respecting learned template constraints.

        Args:
            prompt: User's request
            constraints: Dict with label_max_chars, max_items, description_max_chars, etc.
            color_palette: Color scheme suggestion
            template_constraints: TemplateConstraints with per-shape limits (takes precedence)

        Returns:
            SlideContent with text fitting the constraints
        """
        # Build constraint guidance for Claude
        constraint_prompt = ""

        # Use shape-specific constraints if available (preferred)
        if template_constraints:
            shape_limits = template_constraints.to_claude_format()
            constraint_prompt = f"""
SHAPE-SPECIFIC TEXT LIMITS (calculated from actual template geometry):
{shape_limits}

CRITICAL RULES:
- Each item maps to its numbered shape: items[0] -> stage_1 limits, items[1] -> stage_2 limits
- Count characters carefully - text exceeding these limits WILL overflow or be truncated
- Use concise language: abbreviations, short phrases, key terms
- If a shape allows "max 18 chars (1 line)", use exactly that or less

EXAMPLES:
- For "stage_1_label: max 18 chars", use "Lead Gen" not "Lead Generation Process"
- For "stage_2_description: max 40 chars", use "Convert prospects to leads" not longer text
"""
        # Fall back to legacy aggregated constraints
        elif constraints:
            label_max = constraints.get('label_max_chars', 25)
            desc_max = constraints.get('description_max_chars', 15)
            max_items = constraints.get('max_items', 7)
            title_max = constraints.get('title_max_chars', 40)

            # Build data type guidance if provided
            data_type_guidance = ""
            data_types = constraints.get('data_types', {})
            if data_types:
                data_type_guidance = "\nDATA TYPE REQUIREMENTS (use these formats for shape content):\n"
                for shape_role, allowed_types in data_types.items():
                    type_desc = ", ".join(allowed_types)
                    data_type_guidance += f"- {shape_role}: Use {type_desc} format\n"

                data_type_guidance += """
DATA TYPE FORMATS:
- year: Just 4 digits (e.g., "2024")
- percentage: Number with % symbol (e.g., "85%", "12.5%")
- currency: Dollar format (e.g., "$1,234", "$2.5M")
- number: Formatted integers (e.g., "1,500", "500K", "2M")
- date: Date format (e.g., "03/15/2024")
- short_label: 1-3 concise words
- title: Brief heading (5-8 words max)
- description: Explanatory text
- free_text: Any appropriate text
"""

            constraint_prompt = f"""
TEXT CONSTRAINTS (MUST FOLLOW - learned from template design):
- Item labels: MAX {label_max} characters each
- Item descriptions/values: MAX {desc_max} characters each
- Title: MAX {title_max} characters
- Number of items: MAX {max_items}
{data_type_guidance}
IMPORTANT: You MUST respect these character limits. Count characters carefully.
- If a label would exceed {label_max} chars, use abbreviations or shorter phrases
- If a value would exceed {desc_max} chars, use shorter formats (e.g., "85%" not "85 percent")
- Keep labels punchy and professional (1-3 words ideal)
"""

        # Build quality requirements based on template type
        template_type_hint = constraints.get('template_type', '') if constraints else ''
        min_items = TEMPLATE_MIN_ITEMS.get(template_type_hint, 3)
        max_items = constraints.get('max_items', 7) if constraints else 7

        # Extract keywords from prompt for content alignment
        title_keywords = _extract_title_keywords(prompt)
        keyword_instruction = ""
        if title_keywords:
            keyword_instruction = f"""
CONTENT ALIGNMENT (IMPORTANT for quality validation):
- The topic keywords are: {', '.join(title_keywords)}
- You MUST use at least 2-3 of these keywords in your items or descriptions
- This ensures items relate to the slide title"""

        system_prompt = f"""You are a presentation design expert with expertise in public speaking and oratory. Generate structured content for a PowerPoint slide that supports effective delivery.

{constraint_prompt}
{TEMPLATE_DESCRIPTIONS}
{keyword_instruction}

Respond ONLY with valid JSON in this exact format:
{{
    "title": "Main slide title",
    "subtitle": "Optional subtitle or null",
    "items": ["Item 1", "Item 2", "Item 3"],
    "item_descriptions": ["Brief description 1", "Brief description 2", "Brief description 3"],
    "template_type": "one of the template types listed above",
    "funnel_style": "horizontal/trapezoid/numbered/paired/split or null (only if template_type is funnel)",
    "color_suggestion": "warm/cool/professional/blue/green or null",
    "notes": "Any additional context or null",
    "speaker_notes": {{
        "talking_points": ["Key point to expand on verbally 1", "Key point 2", "Key point 3"],
        "transition_to_next": "How to transition to the next slide",
        "key_insight": "The 'so what?' - main takeaway in one sentence",
        "anticipated_questions": [{{"question": "Likely Q1?", "answer": "Prepared answer"}}]
    }},
    "narrative_purpose": "introduce/explain/conclude/compare/demonstrate",
    "call_to_action": "What the audience should do after this slide or null"
}}

ORATORY EXCELLENCE REQUIREMENTS:
1. **Title**: Action-oriented, 4-8 words with clear takeaway
   - BAD: "Our Solution"
   - GOOD: "Reduce Downtime 47% with Automated Monitoring"

2. **Item Labels**: Concise but meaningful (8-25 chars)
   - BAD: "Feature 1"
   - GOOD: "Real-time Analytics"

3. **Item Descriptions**: Specific impact statements (30-60 chars)
   - BAD: "Description here"
   - GOOD: "Identifies threats within 50ms, enabling instant response"

4. **Speaker Notes**: Help the presenter deliver effectively
   - 3-5 talking points that EXPAND on visual content (not repeat it)
   - Transition sentence to smoothly move to next topic
   - Key insight: The "so what?" that audiences should remember

5. **Narrative Purpose**: How this slide fits in the presentation flow

QUALITY REQUIREMENTS:
- Generate EXACTLY {min_items}-{max_items} items (minimum {min_items} required)
- Each description must be 15-40 characters (SHORT, complete sentences)
- Keep item labels CONCISE but meaningful (2-5 words)

TITLE-CONTENT ALIGNMENT (CRITICAL - causes penalty if violated):
- Your items MUST contain words from your slide title
- For example, if your title is "Key Benefits of Cloud":
  - GOOD: "Cloud scalability", "Cloud cost savings"
  - BAD: "Lower costs", "Easy scaling" (no title words)
- Include at least 2-3 words from your title in items/descriptions

Guidelines:
- Item labels MUST be SHORT (8-15 characters max). Use abbreviations:
  - "Old Testament" → "OT" or "Old Test."
  - "New Testament" → "NT" or "New Test."
  - "Development" → "Dev"
  - "Management" → "Mgmt"
- Item descriptions should be complete sentences or clear numeric values
- Choose the most appropriate template_type for the content
- Title should be clear and professional
- ALWAYS abbreviate long words to fit shape constraints

Funnel style selection (when template_type is "funnel"):
- horizontal: Best for sales pipelines with lead counts
- trapezoid: Best for conversion funnels showing percentages
- numbered: Best for sequential processes with distinct phases
- paired: Best for side-by-side comparisons with metrics
- split: Best for volume/count data with clear numbers"""

        user_message = f"Create slide content for: {prompt}"

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_message}
                ]
            )

            response_text = response.content[0].text.strip()

            # Parse JSON from response
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0].strip()
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0].strip()

            data = json.loads(response_text)

            # Validate and truncate if Claude didn't respect limits
            items = data.get("items", [])
            descriptions = data.get("item_descriptions", [])

            if constraints:
                label_max = constraints.get('label_max_chars', 25)
                desc_max = constraints.get('description_max_chars', 15)
                max_items = constraints.get('max_items', 7)

                # Truncate items to max count
                if len(items) > max_items:
                    items = items[:max_items]
                    if descriptions:
                        descriptions = descriptions[:max_items]

                # Smart truncate labels (no "…" artifacts)
                items = [_smart_truncate(item, label_max) for item in items]

                # Smart truncate descriptions (no "…" artifacts)
                if descriptions:
                    descriptions = [
                        _smart_truncate(desc, desc_max) if desc else desc
                        for desc in descriptions
                    ]

            # Truncate title if it exceeds limit
            title = data.get("title", "Untitled")
            if constraints:
                title_max = constraints.get('title_max_chars', 50)
                title = _smart_truncate(title, title_max)

            # Parse speaker notes if provided
            speaker_notes = None
            speaker_notes_data = data.get("speaker_notes")
            if speaker_notes_data and isinstance(speaker_notes_data, dict):
                speaker_notes = SpeakerNotes(
                    talking_points=speaker_notes_data.get("talking_points", []),
                    transition_to_next=speaker_notes_data.get("transition_to_next"),
                    key_insight=speaker_notes_data.get("key_insight"),
                    anticipated_questions=speaker_notes_data.get("anticipated_questions")
                )

            return SlideContent(
                title=title,
                subtitle=data.get("subtitle"),
                items=items,
                item_descriptions=descriptions if descriptions else None,
                template_type=data.get("template_type", "process_flow_horizontal"),
                color_suggestion=data.get("color_suggestion"),
                notes=data.get("notes"),
                funnel_style=data.get("funnel_style"),
                speaker_notes=speaker_notes,
                narrative_purpose=data.get("narrative_purpose"),
                call_to_action=data.get("call_to_action")
            )

        except json.JSONDecodeError as e:
            print(f"[Claude] JSON parse error: {e}")
            return self._fallback_content(prompt)
        except Exception as e:
            print(f"[Claude] API error: {e}")
            return self._fallback_content(prompt)

    def generate_deck_or_slide(
        self,
        prompt: str,
        color_palette: str = "professional",
        constraints: Dict[str, Any] = None,
        template_constraints: Any = None  # Shape-specific TemplateConstraints
    ) -> DeckContent:
        """
        Intelligently determine if user wants a single slide or full deck,
        and generate appropriate content.

        Args:
            prompt: User's request for slide/deck content
            color_palette: Color scheme suggestion
            constraints: Optional text constraints from learned template
                         (label_max_chars, description_max_chars, max_items, title_max_chars)
            template_constraints: Shape-specific TemplateConstraints object
        """
        # Build constraint instructions if provided
        constraint_instructions = ""

        # Prefer shape-specific constraints if available
        if template_constraints and hasattr(template_constraints, 'to_claude_format'):
            shape_limits = template_constraints.to_claude_format()
            constraint_instructions = f"""

SHAPE-SPECIFIC TEXT LIMITS (calculated from actual shape geometry - MUST follow):
{shape_limits}

CRITICAL: Each numbered item maps to its shape. items[0] -> stage_1, items[1] -> stage_2, etc.
Count characters EXACTLY - text exceeding these limits WILL overflow or be truncated.
Use concise, impactful words. Abbreviate if needed (e.g., "Development" -> "Dev").
"""

        # Fall back to legacy constraints if no shape-specific ones
        elif constraints:
            label_max = constraints.get('label_max_chars', 25)
            desc_max = constraints.get('description_max_chars', 15)
            max_items = constraints.get('max_items', 7)
            title_max = constraints.get('title_max_chars', 40)

            # Build data type guidance if provided
            data_type_guidance = ""
            data_types = constraints.get('data_types', {})
            if data_types:
                data_type_guidance = "\nDATA TYPE FORMATS (use these for shape content):\n"
                for shape_role, allowed_types in data_types.items():
                    type_desc = ", ".join(allowed_types)
                    data_type_guidance += f"- {shape_role}: {type_desc}\n"

            constraint_instructions = f"""

CRITICAL TEXT CONSTRAINTS (from learned template design - MUST follow):
- Item labels/names: MAX {label_max} characters each (abbreviate if needed)
- Item descriptions/values: MAX {desc_max} characters each
- Slide title: MAX {title_max} characters
- Number of items per slide: MAX {max_items}
{data_type_guidance}
These limits ensure text fits perfectly in the template shapes. DO NOT exceed them.
Use concise, impactful words. Abbreviate common words if needed (e.g., "Development" → "Dev").
"""

        system_prompt = f"""You are a presentation design expert. Analyze the user's request and determine:
1. Whether they want a SINGLE slide or a FULL DECK (multiple slides)
2. Generate appropriate structured content

SINGLE SLIDE indicators:
- "Create a slide about..."
- "Make a funnel showing..."
- "Show a process diagram of..."
- Requests for ONE specific visualization

FULL DECK indicators:
- "Create a deck/presentation about..."
- "Make slides about..." (plural)
- Requests for multiple types of content (flowcharts AND graphs AND infographics)
- Topics that naturally need multiple slides (e.g., "life of a butterfly in detail")
- Keywords: "deck", "presentation", "slides", "comprehensive", "detailed", "in detail"

{TEMPLATE_DESCRIPTIONS}

{TEMPLATE_TEXT_LIMITS}

Respond ONLY with valid JSON in this exact format:

For SINGLE SLIDE:
{{
    "is_deck": false,
    "deck_title": null,
    "slides": [
        {{
            "title": "Slide title",
            "subtitle": "Optional subtitle or null",
            "items": ["Item 1", "Item 2", "Item 3"],
            "item_descriptions": ["Description 1", "Description 2", "Description 3"],
            "template_type": "template_type",
            "funnel_style": "style or null",
            "color_suggestion": "color or null"
        }}
    ]
}}

For FULL DECK (generate 3-8 slides based on content needs):
{{
    "is_deck": true,
    "deck_title": "Overall presentation title",
    "theme_suggestion": "professional/warm/cool/corporate",
    "slides": [
        {{
            "title": "Slide 1 Title",
            "subtitle": "Optional subtitle",
            "items": ["Item 1", "Item 2"],
            "item_descriptions": ["Desc 1", "Desc 2"],
            "template_type": "appropriate_type",
            "funnel_style": null,
            "color_suggestion": null
        }},
        {{
            "title": "Slide 2 Title",
            ...
        }}
    ]
}}

Guidelines for FULL DECK:
- Start with a title slide (template_type: "title")
- Include varied template types appropriate for content:
  - Use "process_flow_horizontal" for step-by-step sequences
  - Use "cycle_diagram" for cyclical processes
  - Use "timeline" for chronological events
  - Use "comparison" for contrasts
  - Use "stats" for key metrics/numbers
  - Use "bullet_list" for features/key points
  - Use "hierarchy" for classifications
- End with a summary or conclusion slide
- Each slide should have 3-6 items
- Generate enough slides to cover the topic comprehensively (typically 4-8 slides)

LABEL LENGTH (CRITICAL - long labels get truncated and penalized):
- Item labels MUST be SHORT (8-15 characters). Use abbreviations:
  - "Old Testament" → "OT" or "Old Test."
  - "New Testament" → "NT" or "New Test."
  - "Development" → "Dev", "Management" → "Mgmt"
- Never use full long words when abbreviations are common

TEMPLATE-SPECIFIC CONTENT REQUIREMENTS:
- timeline: Each item MUST have a time period label AND a meaningful description (milestone, event, achievement). Never just dates or weeks alone without detail.
- cycle_diagram: Each node should have a clear action/phase name AND a brief description of what happens at that stage.
- process_flow_horizontal: Each step should have a clear action verb title AND what the step accomplishes.
- stats: Each stat must have a metric label AND the actual value/number with context.
- bullet_list: Each bullet should be a complete thought, not just a single word.
- comparison: Include specific differentiating features, not just category names.

CONTENT DEPTH REQUIREMENTS (CRITICAL):
- Every slide MUST have substantive content, not just labels or placeholders
- item_descriptions MUST ALWAYS be populated with meaningful detail for every item
- Minimum 3-6 items per slide, each with a description
- Avoid generic phrases like "Point 1" or "Step A" - be specific
- Each description should add value beyond the label (don't just repeat the label)

DESCRIPTION LENGTH REQUIREMENTS (VERY IMPORTANT):
- Each description MUST be a SHORT, COMPLETE sentence (15-40 characters ideal)
- DO NOT write long descriptions that will be cut off
- Write concise, standalone statements that end properly
- BAD: "God's covenant with Abraham and his descendants for..." (too long, gets cut off)
- GOOD: "God's promise to Abraham." (short, complete, meaningful)
- BAD: "The process of salvation through faith in..." (too long)
- GOOD: "Salvation comes through faith." (short, complete)

CONTENT ALIGNMENT (CRITICAL for quality validation - causes 5 point penalty if violated):
- Items and descriptions MUST contain words from your slide title
- For example, if title is "Key Benefits of Cloud Computing":
  - GOOD items: "Scalability benefits", "Cost reduction benefits", "Cloud flexibility"
  - BAD items: "Lower costs", "Easy scaling", "More storage" (no title words used)
- ALWAYS include at least 2 words from the title in your combined items and descriptions
- This is checked automatically and penalized if violated
{constraint_instructions}"""

        # Extract keywords from prompt for content alignment
        title_keywords = _extract_title_keywords(prompt)
        keyword_hint = ""
        if title_keywords:
            keyword_hint = f" Topic keywords: {', '.join(title_keywords)}"

        user_message = f"Create presentation content for: {prompt}{keyword_hint}"

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=4096,  # More tokens for full decks
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_message}
                ]
            )

            response_text = response.content[0].text.strip()

            # Parse JSON from response
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0].strip()
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0].strip()

            data = json.loads(response_text)

            # Get constraint limits for truncation
            label_max = constraints.get('label_max_chars', 25) if constraints else 25
            desc_max = constraints.get('description_max_chars', 50) if constraints else 50
            title_max = constraints.get('title_max_chars', 50) if constraints else 50
            max_items = constraints.get('max_items', 7) if constraints else 7

            # Convert to DeckContent with smart truncation (no "…" artifacts)
            slides = []
            for slide_data in data.get("slides", []):
                # Smart truncate title
                title = slide_data.get("title", "Untitled")
                title = _smart_truncate(title, title_max)

                # Get and smart truncate items
                items = slide_data.get("items", [])
                if len(items) > max_items:
                    items = items[:max_items]
                items = [_smart_truncate(item, label_max) for item in items]

                # Get and smart truncate descriptions
                descriptions = slide_data.get("item_descriptions")
                if descriptions:
                    if len(descriptions) > max_items:
                        descriptions = descriptions[:max_items]
                    descriptions = [
                        _smart_truncate(desc, desc_max) if desc else desc
                        for desc in descriptions
                    ]

                slides.append(SlideContent(
                    title=title,
                    subtitle=slide_data.get("subtitle"),
                    items=items,
                    item_descriptions=descriptions,
                    template_type=slide_data.get("template_type", "bullet_list"),
                    color_suggestion=slide_data.get("color_suggestion"),
                    notes=slide_data.get("notes"),
                    funnel_style=slide_data.get("funnel_style")
                ))

            return DeckContent(
                deck_title=data.get("deck_title") or slides[0].title if slides else "Presentation",
                slides=slides,
                is_deck=data.get("is_deck", len(slides) > 1),
                theme_suggestion=data.get("theme_suggestion")
            )

        except json.JSONDecodeError as e:
            print(f"[Claude] JSON parse error: {e}")
            print(f"[Claude] Response was: {response_text}")
            return self._fallback_deck_content(prompt)
        except Exception as e:
            print(f"[Claude] API error: {e}")
            return self._fallback_deck_content(prompt)

    def _fallback_deck_content(self, prompt: str) -> DeckContent:
        """Fallback deck content if Claude fails."""
        # Extract basic title from prompt
        words = prompt.split()[:6]
        title = " ".join(w.capitalize() for w in words if len(w) > 2)

        return DeckContent(
            deck_title=title or "Presentation",
            slides=[SlideContent(
                title=title or "Presentation",
                subtitle=None,
                items=["Point 1", "Point 2", "Point 3", "Point 4"],
                item_descriptions=None,
                template_type="bullet_list",
                color_suggestion="professional",
                notes="Generated with fallback due to API error"
            )],
            is_deck=False,
            theme_suggestion="professional"
        )

    def enhance_content(self, existing_items: List[str], context: str) -> List[str]:
        """Enhance existing items with better descriptions."""

        system_prompt = """You are a presentation expert. Given a list of items and context,
improve the item labels to be more professional and descriptive while keeping them concise (2-4 words each).

Respond with a JSON array of improved items only, like: ["Improved Item 1", "Improved Item 2"]"""

        user_message = f"Context: {context}\nItems to improve: {json.dumps(existing_items)}"

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=512,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_message}
                ]
            )

            response_text = response.content[0].text.strip()

            # Parse JSON array
            if "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0].strip()
                if response_text.startswith("json"):
                    response_text = response_text[4:].strip()

            enhanced = json.loads(response_text)
            return enhanced if isinstance(enhanced, list) else existing_items

        except Exception as e:
            print(f"[Claude] Enhancement error: {e}")
            return existing_items


def get_claude_generator(api_key: str = None) -> Optional[ClaudeSlideGenerator]:
    """Get a Claude generator instance, or None if not available."""
    try:
        return ClaudeSlideGenerator(api_key)
    except (ImportError, ValueError) as e:
        print(f"[Claude] Not available: {e}")
        return None


# Convenience function
def generate_slide_content(prompt: str, api_key: str = None) -> Optional[SlideContent]:
    """Generate slide content using Claude."""
    generator = get_claude_generator(api_key)
    if generator:
        return generator.generate_content(prompt)
    return None
