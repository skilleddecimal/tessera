"""
Database initialization script for Shape Recognition & Auto-Learning System.

Creates SQLite database with tables for:
- shapes: Core shape storage (builtin, composite, freeform)
- templates: Template definitions (funnel, pipeline, etc.)
- template_styles: UNIFIED table for all styles (builtin + learned) with design language
- style_shapes: Shapes used in each template style
- learning_history: Track user choices for learning

Usage:
    python init_db.py [--reset]
    python init_db.py [--migrate]  # Migrate from old schema to unified
"""

import sqlite3
import os
import sys
from pathlib import Path
from datetime import datetime
import json

# Database path
DB_PATH = Path(__file__).parent.parent / "data" / "shapes.db"

# Schema version for migrations
SCHEMA_VERSION = 2  # Version 2 = Unified styles table


def get_connection() -> sqlite3.Connection:
    """Get a database connection with row factory."""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all database tables."""
    cursor = conn.cursor()

    # Core shape storage
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS shapes (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('builtin', 'composite', 'freeform')),
            fingerprint_json TEXT,
            svg_path TEXT,
            points_json TEXT,
            builder_config_json TEXT,
            aspect_ratio REAL,
            point_count INTEGER,
            has_gradient BOOLEAN DEFAULT 0,
            has_text BOOLEAN DEFAULT 0,
            child_count INTEGER DEFAULT 0,
            category TEXT CHECK(category IN ('geometric', 'flowchart', 'arrow', 'star', 'custom', 'connector')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Template definitions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS templates (
            id TEXT PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            description TEXT,
            file_path TEXT,
            category TEXT CHECK(category IN ('chart', 'diagram', 'infographic', 'layout', 'process', 'comparison')),
            is_builtin BOOLEAN DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # UNIFIED Template styles table - combines builtin styles and learned templates
    # This is the single source of truth for all template styles
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS template_styles (
            id TEXT PRIMARY KEY,
            template_type TEXT NOT NULL,
            style_name TEXT NOT NULL,
            config_json TEXT NOT NULL,
            design_language_json TEXT,
            source_pptx TEXT,
            source_slide INTEGER,
            confidence_score REAL DEFAULT 0.0,
            stage_count INTEGER,
            orientation TEXT,
            is_builtin BOOLEAN DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Shapes used in each template style
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS style_shapes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            style_id TEXT NOT NULL,
            shape_id TEXT NOT NULL,
            role TEXT CHECK(role IN ('background', 'bar', 'label', 'icon', 'connector', 'decoration', 'text', 'container')),
            position_json TEXT,
            z_order INTEGER DEFAULT 0,
            FOREIGN KEY (style_id) REFERENCES template_styles(id) ON DELETE CASCADE,
            FOREIGN KEY (shape_id) REFERENCES shapes(id) ON DELETE CASCADE,
            UNIQUE(style_id, shape_id, z_order)
        )
    """)

    # Learning history - tracks user choices
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS learning_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pptx_path TEXT NOT NULL,
            pptx_hash TEXT,
            slide_index INTEGER,
            suggested_template TEXT,
            suggested_confidence REAL,
            alternatives_json TEXT,
            user_choice TEXT,
            was_new_template BOOLEAN DEFAULT 0,
            shapes_extracted INTEGER DEFAULT 0,
            learned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Shape extraction cache - avoid re-extracting same PPTX
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS extraction_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pptx_path TEXT NOT NULL,
            pptx_hash TEXT NOT NULL,
            slide_index INTEGER NOT NULL,
            extraction_json TEXT NOT NULL,
            extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(pptx_hash, slide_index)
        )
    """)

    # Schema version tracking
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER PRIMARY KEY,
            migrated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Insert current schema version
    cursor.execute("""
        INSERT OR REPLACE INTO schema_version (version) VALUES (?)
    """, (SCHEMA_VERSION,))

    # Text zones - areas where text can be placed without overlapping infographics
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS text_zones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            template_id TEXT NOT NULL,
            zone_id TEXT NOT NULL,
            zone_type TEXT NOT NULL CHECK(zone_type IN ('title', 'subtitle', 'label', 'description', 'freeform')),

            -- Absolute bounds (in inches)
            x REAL NOT NULL,
            y REAL NOT NULL,
            width REAL NOT NULL,
            height REAL NOT NULL,

            -- Relative bounds (0-1 normalized)
            rel_x REAL NOT NULL,
            rel_y REAL NOT NULL,
            rel_width REAL NOT NULL,
            rel_height REAL NOT NULL,

            -- Association with infographic elements
            stage_index INTEGER,
            shape_id TEXT,

            -- Content constraints
            max_chars INTEGER DEFAULT 100,
            min_font_size INTEGER DEFAULT 10,
            max_font_size INTEGER DEFAULT 24,
            alignment TEXT DEFAULT 'left' CHECK(alignment IN ('left', 'center', 'right')),

            -- Styling (JSON for flexibility)
            style_config TEXT,

            -- Metadata
            priority INTEGER DEFAULT 5,
            source TEXT DEFAULT 'learned' CHECK(source IN ('learned', 'detected')),
            original_text TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (template_id) REFERENCES templates(id) ON DELETE CASCADE,
            UNIQUE(template_id, zone_id)
        )
    """)

    # Create indexes for fast lookups
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shapes_type ON shapes(type)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shapes_category ON shapes(category)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shapes_aspect ON shapes(aspect_ratio)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_templates_category ON templates(category)")

    # UNIFIED template_styles indexes - optimized for type + confidence queries
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_styles_type_confidence ON template_styles(template_type, confidence_score DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_styles_created ON template_styles(created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_styles_builtin ON template_styles(is_builtin)")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_style_shapes_style ON style_shapes(style_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_learning_history_pptx ON learning_history(pptx_hash)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_extraction_cache_hash ON extraction_cache(pptx_hash)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_text_zones_template ON text_zones(template_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_text_zones_type ON text_zones(zone_type)")

    conn.commit()
    print("[OK] Schema created successfully")


def seed_builtin_shapes(conn: sqlite3.Connection) -> None:
    """Seed database with built-in PowerPoint shapes - comprehensive vocabulary."""
    cursor = conn.cursor()

    builtin_shapes = [
        # ═══════════════════════════════════════════════════════════════════
        # GEOMETRIC SHAPES - Basic building blocks
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_rectangle", "Rectangle", "builtin", "geometric", 1.5, 4),
        ("builtin_rounded_rect", "Rounded Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_round_1_rect", "Round Single Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_round_2_same_rect", "Round Same Side Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_round_2_diag_rect", "Round Diagonal Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_snip_1_rect", "Snip Single Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_snip_2_same_rect", "Snip Same Side Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_snip_2_diag_rect", "Snip Diagonal Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_snip_round_rect", "Snip and Round Single Corner Rectangle", "builtin", "geometric", 1.5, None),
        ("builtin_oval", "Oval", "builtin", "geometric", 1.0, None),
        ("builtin_circle", "Circle", "builtin", "geometric", 1.0, None),
        ("builtin_isosceles_triangle", "Isosceles Triangle", "builtin", "geometric", 1.0, 3),
        ("builtin_right_triangle", "Right Triangle", "builtin", "geometric", 1.0, 3),
        ("builtin_diamond", "Diamond", "builtin", "geometric", 1.0, 4),
        ("builtin_parallelogram", "Parallelogram", "builtin", "geometric", 1.5, 4),
        ("builtin_trapezoid", "Trapezoid", "builtin", "geometric", 1.5, 4),
        ("builtin_non_isosceles_trapezoid", "Non-Isosceles Trapezoid", "builtin", "geometric", 1.5, 4),
        ("builtin_pentagon", "Pentagon", "builtin", "geometric", 1.0, 5),
        ("builtin_regular_pentagon", "Regular Pentagon", "builtin", "geometric", 1.0, 5),
        ("builtin_hexagon", "Hexagon", "builtin", "geometric", 1.15, 6),
        ("builtin_heptagon", "Heptagon", "builtin", "geometric", 1.0, 7),
        ("builtin_octagon", "Octagon", "builtin", "geometric", 1.0, 8),
        ("builtin_decagon", "Decagon", "builtin", "geometric", 1.0, 10),
        ("builtin_dodecagon", "Dodecagon", "builtin", "geometric", 1.0, 12),
        ("builtin_cross", "Cross", "builtin", "geometric", 1.0, 12),
        ("builtin_frame", "Frame", "builtin", "geometric", 1.0, None),
        ("builtin_half_frame", "Half Frame", "builtin", "geometric", 1.0, None),
        ("builtin_corner", "L-Shape / Corner", "builtin", "geometric", 1.0, None),
        ("builtin_diagonal_stripe", "Diagonal Stripe", "builtin", "geometric", 1.0, None),
        ("builtin_plaque", "Plaque", "builtin", "geometric", 1.3, None),
        ("builtin_can", "Can / Cylinder", "builtin", "geometric", 0.7, None),
        ("builtin_cube", "Cube", "builtin", "geometric", 1.0, None),
        ("builtin_bevel", "Bevel", "builtin", "geometric", 1.5, None),
        ("builtin_donut", "Donut", "builtin", "geometric", 1.0, None),
        ("builtin_pie", "Pie", "builtin", "geometric", 1.0, None),
        ("builtin_pie_wedge", "Pie Wedge", "builtin", "geometric", 1.0, None),
        ("builtin_arc", "Arc", "builtin", "geometric", 1.0, None),
        ("builtin_block_arc", "Block Arc", "builtin", "geometric", 1.0, None),
        ("builtin_chord", "Chord", "builtin", "geometric", 1.0, None),
        ("builtin_folded_corner", "Folded Corner", "builtin", "geometric", 1.2, None),
        ("builtin_no_symbol", "No Symbol / Prohibition", "builtin", "geometric", 1.0, None),
        ("builtin_funnel", "Funnel", "builtin", "geometric", 0.8, None),

        # ═══════════════════════════════════════════════════════════════════
        # STARS AND BANNERS
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_star_4", "4-Point Star", "builtin", "star", 1.0, 8),
        ("builtin_star_5", "5-Point Star", "builtin", "star", 1.0, 10),
        ("builtin_star_6", "6-Point Star", "builtin", "star", 1.0, 12),
        ("builtin_star_7", "7-Point Star", "builtin", "star", 1.0, 14),
        ("builtin_star_8", "8-Point Star", "builtin", "star", 1.0, 16),
        ("builtin_star_10", "10-Point Star", "builtin", "star", 1.0, 20),
        ("builtin_star_12", "12-Point Star", "builtin", "star", 1.0, 24),
        ("builtin_star_16", "16-Point Star", "builtin", "star", 1.0, 32),
        ("builtin_star_24", "24-Point Star", "builtin", "star", 1.0, 48),
        ("builtin_star_32", "32-Point Star", "builtin", "star", 1.0, 64),
        ("builtin_explosion_1", "Explosion 1", "builtin", "star", 1.0, None),
        ("builtin_explosion_2", "Explosion 2", "builtin", "star", 1.0, None),
        ("builtin_sun", "Sun", "builtin", "star", 1.0, None),
        ("builtin_moon", "Moon", "builtin", "star", 0.8, None),
        ("builtin_cloud", "Cloud", "builtin", "star", 1.3, None),
        ("builtin_lightning_bolt", "Lightning Bolt", "builtin", "star", 0.6, None),
        ("builtin_heart", "Heart", "builtin", "star", 1.0, None),

        # ═══════════════════════════════════════════════════════════════════
        # ARROWS - Directional indicators
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_right_arrow", "Right Arrow", "builtin", "arrow", 2.0, 7),
        ("builtin_left_arrow", "Left Arrow", "builtin", "arrow", 2.0, 7),
        ("builtin_up_arrow", "Up Arrow", "builtin", "arrow", 0.5, 7),
        ("builtin_down_arrow", "Down Arrow", "builtin", "arrow", 0.5, 7),
        ("builtin_left_right_arrow", "Left-Right Arrow", "builtin", "arrow", 2.5, 10),
        ("builtin_up_down_arrow", "Up-Down Arrow", "builtin", "arrow", 0.4, 10),
        ("builtin_quad_arrow", "Quad Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_left_right_up_arrow", "Left-Right-Up Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_left_up_arrow", "Left-Up Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_bent_up_arrow", "Bent-Up Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_bent_arrow", "Bent Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_u_turn_arrow", "U-Turn Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_curved_right_arrow", "Curved Right Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_curved_left_arrow", "Curved Left Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_curved_up_arrow", "Curved Up Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_curved_down_arrow", "Curved Down Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_striped_right_arrow", "Striped Right Arrow", "builtin", "arrow", 2.0, None),
        ("builtin_notched_right_arrow", "Notched Right Arrow", "builtin", "arrow", 2.0, 8),
        ("builtin_chevron", "Chevron", "builtin", "arrow", 1.2, 6),
        ("builtin_circular_arrow", "Circular Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_left_circular_arrow", "Left Circular Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_left_right_circular_arrow", "Left-Right Circular Arrow", "builtin", "arrow", 1.0, None),
        ("builtin_swoosh_arrow", "Swoosh Arrow", "builtin", "arrow", 2.0, None),

        # Arrow callouts
        ("builtin_right_arrow_callout", "Right Arrow Callout", "builtin", "arrow", 1.5, None),
        ("builtin_left_arrow_callout", "Left Arrow Callout", "builtin", "arrow", 1.5, None),
        ("builtin_up_arrow_callout", "Up Arrow Callout", "builtin", "arrow", 0.7, None),
        ("builtin_down_arrow_callout", "Down Arrow Callout", "builtin", "arrow", 0.7, None),
        ("builtin_left_right_arrow_callout", "Left-Right Arrow Callout", "builtin", "arrow", 2.0, None),
        ("builtin_up_down_arrow_callout", "Up-Down Arrow Callout", "builtin", "arrow", 0.5, None),
        ("builtin_quad_arrow_callout", "Quad Arrow Callout", "builtin", "arrow", 1.0, None),

        # ═══════════════════════════════════════════════════════════════════
        # FLOWCHART SHAPES
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_flowchart_process", "Process", "builtin", "flowchart", 1.5, 4),
        ("builtin_flowchart_alternate_process", "Alternate Process", "builtin", "flowchart", 1.5, None),
        ("builtin_flowchart_decision", "Decision", "builtin", "flowchart", 1.3, 4),
        ("builtin_flowchart_data", "Data / I/O", "builtin", "flowchart", 1.3, 4),
        ("builtin_flowchart_predefined_process", "Predefined Process", "builtin", "flowchart", 1.5, None),
        ("builtin_flowchart_internal_storage", "Internal Storage", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_document", "Document", "builtin", "flowchart", 1.2, None),
        ("builtin_flowchart_multidocument", "Multi-Document", "builtin", "flowchart", 1.2, None),
        ("builtin_flowchart_terminator", "Terminator", "builtin", "flowchart", 2.0, None),
        ("builtin_flowchart_preparation", "Preparation", "builtin", "flowchart", 1.5, 6),
        ("builtin_flowchart_manual_input", "Manual Input", "builtin", "flowchart", 1.5, 4),
        ("builtin_flowchart_manual_operation", "Manual Operation", "builtin", "flowchart", 1.5, 4),
        ("builtin_flowchart_connector", "Connector", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_offpage_connector", "Off-Page Connector", "builtin", "flowchart", 0.8, 5),
        ("builtin_flowchart_card", "Card", "builtin", "flowchart", 1.2, None),
        ("builtin_flowchart_punched_tape", "Punched Tape", "builtin", "flowchart", 1.2, None),
        ("builtin_flowchart_summing_junction", "Summing Junction", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_or", "Or", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_collate", "Collate", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_sort", "Sort", "builtin", "flowchart", 1.0, 4),
        ("builtin_flowchart_extract", "Extract", "builtin", "flowchart", 1.0, 3),
        ("builtin_flowchart_merge", "Merge", "builtin", "flowchart", 1.0, 3),
        ("builtin_flowchart_stored_data", "Stored Data", "builtin", "flowchart", 1.3, None),
        ("builtin_flowchart_delay", "Delay", "builtin", "flowchart", 0.8, None),
        ("builtin_flowchart_sequential_storage", "Sequential Access Storage", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_direct_storage", "Direct Access Storage", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_magnetic_disk", "Magnetic Disk", "builtin", "flowchart", 1.0, None),
        ("builtin_flowchart_display", "Display", "builtin", "flowchart", 1.3, None),

        # ═══════════════════════════════════════════════════════════════════
        # CALLOUTS - Speech bubbles and annotations
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_rectangular_callout", "Rectangular Callout", "builtin", "custom", 1.3, None),
        ("builtin_rounded_rect_callout", "Rounded Rectangular Callout", "builtin", "custom", 1.3, None),
        ("builtin_oval_callout", "Oval Callout", "builtin", "custom", 1.2, None),
        ("builtin_cloud_callout", "Cloud Callout", "builtin", "custom", 1.3, None),
        ("builtin_line_callout_1", "Line Callout 1", "builtin", "custom", 1.5, None),
        ("builtin_line_callout_2", "Line Callout 2", "builtin", "custom", 1.5, None),
        ("builtin_line_callout_3", "Line Callout 3", "builtin", "custom", 1.5, None),
        ("builtin_line_callout_4", "Line Callout 4", "builtin", "custom", 1.5, None),
        ("builtin_balloon", "Balloon", "builtin", "custom", 1.0, None),

        # ═══════════════════════════════════════════════════════════════════
        # BRACES AND BRACKETS
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_left_brace", "Left Brace", "builtin", "custom", 0.3, None),
        ("builtin_right_brace", "Right Brace", "builtin", "custom", 0.3, None),
        ("builtin_double_brace", "Double Brace", "builtin", "custom", 1.5, None),
        ("builtin_left_bracket", "Left Bracket", "builtin", "custom", 0.2, None),
        ("builtin_right_bracket", "Right Bracket", "builtin", "custom", 0.2, None),
        ("builtin_double_bracket", "Double Bracket", "builtin", "custom", 1.5, None),

        # ═══════════════════════════════════════════════════════════════════
        # RIBBONS AND BANNERS
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_up_ribbon", "Up Ribbon", "builtin", "custom", 2.0, None),
        ("builtin_down_ribbon", "Down Ribbon", "builtin", "custom", 2.0, None),
        ("builtin_curved_up_ribbon", "Curved Up Ribbon", "builtin", "custom", 2.0, None),
        ("builtin_curved_down_ribbon", "Curved Down Ribbon", "builtin", "custom", 2.0, None),
        ("builtin_left_right_ribbon", "Left-Right Ribbon", "builtin", "custom", 2.5, None),
        ("builtin_horizontal_scroll", "Horizontal Scroll", "builtin", "custom", 1.5, None),
        ("builtin_vertical_scroll", "Vertical Scroll", "builtin", "custom", 0.7, None),
        ("builtin_wave", "Wave", "builtin", "custom", 2.0, None),
        ("builtin_double_wave", "Double Wave", "builtin", "custom", 2.0, None),

        # ═══════════════════════════════════════════════════════════════════
        # EQUATION / MATH SHAPES
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_math_plus", "Plus Sign", "builtin", "custom", 1.0, None),
        ("builtin_math_minus", "Minus Sign", "builtin", "custom", 2.0, None),
        ("builtin_math_multiply", "Multiply Sign", "builtin", "custom", 1.0, None),
        ("builtin_math_divide", "Divide Sign", "builtin", "custom", 1.0, None),
        ("builtin_math_equal", "Equal Sign", "builtin", "custom", 1.5, None),
        ("builtin_math_not_equal", "Not Equal Sign", "builtin", "custom", 1.0, None),

        # ═══════════════════════════════════════════════════════════════════
        # SPECIAL SHAPES - Charts, gears, tabs
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_gear_6", "Gear (6 teeth)", "builtin", "custom", 1.0, None),
        ("builtin_gear_9", "Gear (9 teeth)", "builtin", "custom", 1.0, None),
        ("builtin_chart_plus", "Chart Plus", "builtin", "custom", 1.0, None),
        ("builtin_chart_star", "Chart Star", "builtin", "custom", 1.0, None),
        ("builtin_chart_x", "Chart X", "builtin", "custom", 1.0, None),
        ("builtin_corner_tabs", "Corner Tabs", "builtin", "custom", 1.0, None),
        ("builtin_square_tabs", "Square Tabs", "builtin", "custom", 1.0, None),
        ("builtin_plaque_tabs", "Plaque Tabs", "builtin", "custom", 1.0, None),
        ("builtin_smiley_face", "Smiley Face", "builtin", "custom", 1.0, None),
        ("builtin_tear", "Teardrop", "builtin", "custom", 0.8, None),

        # ═══════════════════════════════════════════════════════════════════
        # ACTION BUTTONS
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_action_button_custom", "Action Button: Custom", "builtin", "custom", 1.0, None),
        ("builtin_action_button_home", "Action Button: Home", "builtin", "custom", 1.0, None),
        ("builtin_action_button_help", "Action Button: Help", "builtin", "custom", 1.0, None),
        ("builtin_action_button_info", "Action Button: Information", "builtin", "custom", 1.0, None),
        ("builtin_action_button_back", "Action Button: Back", "builtin", "custom", 1.0, None),
        ("builtin_action_button_forward", "Action Button: Forward", "builtin", "custom", 1.0, None),
        ("builtin_action_button_beginning", "Action Button: Beginning", "builtin", "custom", 1.0, None),
        ("builtin_action_button_end", "Action Button: End", "builtin", "custom", 1.0, None),
        ("builtin_action_button_return", "Action Button: Return", "builtin", "custom", 1.0, None),
        ("builtin_action_button_document", "Action Button: Document", "builtin", "custom", 1.0, None),
        ("builtin_action_button_sound", "Action Button: Sound", "builtin", "custom", 1.0, None),
        ("builtin_action_button_movie", "Action Button: Movie", "builtin", "custom", 1.0, None),

        # ═══════════════════════════════════════════════════════════════════
        # CONNECTORS
        # ═══════════════════════════════════════════════════════════════════
        ("builtin_straight_connector", "Straight Connector", "builtin", "connector", 5.0, 2),
        ("builtin_elbow_connector", "Elbow Connector", "builtin", "connector", 2.0, None),
        ("builtin_curved_connector", "Curved Connector", "builtin", "connector", 2.0, None),
        ("builtin_line_inverse", "Line Inverse", "builtin", "connector", 3.0, None),
    ]

    for shape_id, name, shape_type, category, aspect_ratio, point_count in builtin_shapes:
        cursor.execute("""
            INSERT OR IGNORE INTO shapes (id, name, type, category, aspect_ratio, point_count)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (shape_id, name, shape_type, category, aspect_ratio, point_count))

    conn.commit()
    print(f"[OK] Seeded {len(builtin_shapes)} built-in shapes")


def seed_builtin_templates(conn: sqlite3.Connection) -> None:
    """Seed database with built-in templates from existing codebase."""
    cursor = conn.cursor()

    templates = [
        # From funnel.ts
        ("template_funnel", "funnel", "Funnel diagram showing progressive filtering or stages",
         "src/composer/templates/funnel.ts", "diagram", True),

        # Other potential templates
        ("template_pipeline", "pipeline", "Sequential process flow",
         "src/composer/templates/pipeline.ts", "process", True),
        ("template_comparison", "comparison", "Side-by-side comparison layout",
         "src/composer/templates/comparison.ts", "comparison", True),
        ("template_hierarchy", "hierarchy", "Organizational or tree structure",
         "src/composer/templates/hierarchy.ts", "diagram", True),
        ("template_timeline", "timeline", "Chronological sequence of events",
         "src/composer/templates/timeline.ts", "process", True),
        ("template_cycle", "cycle", "Circular process or lifecycle",
         "src/composer/templates/cycle.ts", "diagram", True),
    ]

    for template_id, name, description, file_path, category, is_builtin in templates:
        cursor.execute("""
            INSERT OR IGNORE INTO templates (id, name, description, file_path, category, is_builtin)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (template_id, name, description, file_path, category, is_builtin))

    conn.commit()
    print(f"[OK] Seeded {len(templates)} built-in templates")

    # Seed funnel template styles into UNIFIED template_styles table
    # These are the built-in styles that come with the system
    funnel_styles = [
        # (id, template_type, style_name, config_json, stage_count, orientation)
        ("style_funnel_horizontal", "funnel", "horizontal_bars",
         json.dumps({
             "type": "horizontal",
             "bars": "gradient",
             "alignment": "left",
             "function_name": "renderHorizontalFunnel"
         }), 4, "horizontal"),
        ("style_funnel_trapezoid", "funnel", "trapezoid",
         json.dumps({
             "type": "trapezoid",
             "perspective": True,
             "function_name": "renderTrapezoidFunnel"
         }), 4, "vertical"),
        ("style_funnel_numbered", "funnel", "numbered_bars",
         json.dumps({
             "type": "numbered",
             "bars": "gradient",
             "showNumbers": True,
             "function_name": "renderNumberedFunnel"
         }), 4, "horizontal"),
        ("style_funnel_paired", "funnel", "paired_bars",
         json.dumps({
             "type": "paired",
             "bars": "gradient",
             "splitLayout": True,
             "function_name": "renderPairedFunnel"
         }), 4, "horizontal"),
        ("style_funnel_split", "funnel", "split_bars",
         json.dumps({
             "type": "split",
             "leftRight": True,
             "function_name": "renderSplitFunnel"
         }), 4, "horizontal"),
    ]

    for style_id, template_type, style_name, config_json, stage_count, orientation in funnel_styles:
        cursor.execute("""
            INSERT OR IGNORE INTO template_styles (
                id, template_type, style_name, config_json,
                stage_count, orientation, is_builtin, confidence_score
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, 1.0)
        """, (style_id, template_type, style_name, config_json, stage_count, orientation))

    conn.commit()
    print(f"[OK] Seeded {len(funnel_styles)} built-in funnel styles")


def get_stats(conn: sqlite3.Connection) -> dict:
    """Get database statistics."""
    cursor = conn.cursor()
    stats = {}

    for table in ['shapes', 'templates', 'template_styles', 'style_shapes', 'learning_history', 'text_zones']:
        try:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            stats[table] = cursor.fetchone()[0]
        except sqlite3.OperationalError:
            stats[table] = 0

    # Additional stats for unified styles
    try:
        cursor.execute("SELECT COUNT(*) FROM template_styles WHERE is_builtin = 1")
        stats['builtin_styles'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM template_styles WHERE is_builtin = 0")
        stats['learned_styles'] = cursor.fetchone()[0]
    except sqlite3.OperationalError:
        pass

    return stats


def migrate_to_unified_styles(conn: sqlite3.Connection) -> bool:
    """
    Migrate from old schema (template_configs + template_styles) to unified template_styles.

    This migration:
    1. Backs up existing data from template_configs
    2. Creates new unified template_styles table
    3. Migrates learned templates from template_configs (is_builtin=0)
    4. Re-seeds builtin styles (is_builtin=1)
    5. Drops old template_configs table

    Returns:
        True if migration successful, False otherwise
    """
    cursor = conn.cursor()

    print("\n[MIGRATE] Starting migration to unified styles schema...")

    # Check if old template_configs table exists
    cursor.execute("""
        SELECT name FROM sqlite_master WHERE type='table' AND name='template_configs'
    """)
    has_old_configs = cursor.fetchone() is not None

    if not has_old_configs:
        print("[MIGRATE] No old template_configs table found - fresh install or already migrated")
        return True

    # Check current schema version
    try:
        cursor.execute("SELECT version FROM schema_version ORDER BY version DESC LIMIT 1")
        row = cursor.fetchone()
        current_version = row[0] if row else 1
    except sqlite3.OperationalError:
        current_version = 1

    if current_version >= SCHEMA_VERSION:
        print(f"[MIGRATE] Already at schema version {current_version}, no migration needed")
        return True

    print(f"[MIGRATE] Migrating from version {current_version} to {SCHEMA_VERSION}")

    try:
        # Step 1: Get all learned templates from old template_configs
        cursor.execute("""
            SELECT template_id, template_type, config_json, source_pptx,
                   source_slide, confidence_score, stage_count, orientation, created_at
            FROM template_configs
        """)
        learned_templates = cursor.fetchall()
        print(f"[MIGRATE] Found {len(learned_templates)} learned templates to migrate")

        # Step 2: Backup old template_styles if it has the old schema
        cursor.execute("PRAGMA table_info(template_styles)")
        columns = [col[1] for col in cursor.fetchall()]

        if 'template_id' in columns and 'template_type' not in columns:
            # Old schema detected - need to recreate table
            print("[MIGRATE] Old template_styles schema detected, recreating...")

            # Get old builtin styles
            cursor.execute("""
                SELECT id, style_name, config_json FROM template_styles
            """)
            old_styles = cursor.fetchall()

            # Drop old table
            cursor.execute("DROP TABLE IF EXISTS template_styles")

            # Create new unified table
            cursor.execute("""
                CREATE TABLE template_styles (
                    id TEXT PRIMARY KEY,
                    template_type TEXT NOT NULL,
                    style_name TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    design_language_json TEXT,
                    source_pptx TEXT,
                    source_slide INTEGER,
                    confidence_score REAL DEFAULT 0.0,
                    stage_count INTEGER,
                    orientation TEXT,
                    is_builtin BOOLEAN DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Create indexes
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_styles_type_confidence ON template_styles(template_type, confidence_score DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_styles_created ON template_styles(created_at DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_styles_builtin ON template_styles(is_builtin)")

        # Step 3: Migrate learned templates to unified table
        for row in learned_templates:
            template_id = row[0]
            template_type = row[1]
            config_json = row[2]
            source_pptx = row[3]
            source_slide = row[4]
            confidence = row[5]
            stage_count = row[6]
            orientation = row[7]
            created_at = row[8]

            # Extract style_name from config or generate from id
            try:
                config = json.loads(config_json)
                style_name = config.get('name', template_id)
            except:
                style_name = template_id

            cursor.execute("""
                INSERT OR REPLACE INTO template_styles (
                    id, template_type, style_name, config_json,
                    source_pptx, source_slide, confidence_score,
                    stage_count, orientation, is_builtin, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """, (
                template_id, template_type, style_name, config_json,
                source_pptx, source_slide, confidence,
                stage_count, orientation, created_at
            ))

        print(f"[MIGRATE] Migrated {len(learned_templates)} learned templates")

        # Step 4: Drop old template_configs table
        cursor.execute("DROP TABLE IF EXISTS template_configs")
        print("[MIGRATE] Dropped old template_configs table")

        # Step 5: Update schema version
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                migrated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("INSERT OR REPLACE INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,))

        conn.commit()
        print(f"[MIGRATE] Migration complete! Now at schema version {SCHEMA_VERSION}")
        return True

    except Exception as e:
        print(f"[MIGRATE] Migration failed: {e}")
        conn.rollback()
        return False


def reset_database() -> None:
    """Delete and recreate the database."""
    if DB_PATH.exists():
        os.remove(DB_PATH)
        print(f"[OK] Deleted existing database: {DB_PATH}")


def init_database(reset: bool = False, migrate: bool = False) -> None:
    """Initialize the database with schema and seed data."""
    print(f"\nInitializing database at: {DB_PATH}")
    print("-" * 50)

    # Ensure data directory exists
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    if reset:
        reset_database()

    conn = get_connection()

    try:
        # Check if we need to migrate existing database
        if migrate and DB_PATH.exists():
            migrate_to_unified_styles(conn)

        create_schema(conn)
        seed_builtin_shapes(conn)
        seed_builtin_templates(conn)

        # Print stats
        stats = get_stats(conn)
        print("-" * 50)
        print("Database statistics:")
        for table, count in stats.items():
            print(f"  {table}: {count} rows")
        print("-" * 50)
        print("[OK] Database initialization complete!")

    finally:
        conn.close()


def check_and_migrate() -> bool:
    """Check if migration is needed and perform it if so."""
    if not DB_PATH.exists():
        return False

    conn = get_connection()
    try:
        cursor = conn.cursor()

        # Check if old template_configs exists
        cursor.execute("""
            SELECT name FROM sqlite_master WHERE type='table' AND name='template_configs'
        """)
        if cursor.fetchone():
            print("[CHECK] Old schema detected - migration recommended")
            print("        Run: python init_db.py --migrate")
            return True

        # Check schema version
        try:
            cursor.execute("SELECT version FROM schema_version ORDER BY version DESC LIMIT 1")
            row = cursor.fetchone()
            if row and row[0] < SCHEMA_VERSION:
                print(f"[CHECK] Schema version {row[0]} is outdated (current: {SCHEMA_VERSION})")
                print("        Run: python init_db.py --migrate")
                return True
        except sqlite3.OperationalError:
            pass

        print("[CHECK] Database schema is up to date")
        return False

    finally:
        conn.close()


if __name__ == "__main__":
    reset = "--reset" in sys.argv
    migrate = "--migrate" in sys.argv
    check = "--check" in sys.argv

    if check:
        check_and_migrate()
    else:
        init_database(reset=reset, migrate=migrate)
