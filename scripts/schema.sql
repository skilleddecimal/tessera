-- End-to-End Template Learning & Generation System
-- Database Schema v1.0

-- Templates (one per annotated PPTX)
CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    template_type TEXT,           -- funnel, timeline, comparison, etc.
    description TEXT,             -- AI-generated description for search
    slide_width INTEGER,          -- EMU
    slide_height INTEGER,         -- EMU
    stage_count INTEGER,
    layout_orientation TEXT,      -- vertical, horizontal, circular
    source_pptx_path TEXT,        -- Original file path (for reference only)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Elements (all shapes from template, parsed by naming convention)
CREATE TABLE IF NOT EXISTS elements (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,

    -- Naming convention parsed fields
    item_keyword TEXT,            -- Stage, Step, Card, etc.
    item_index INTEGER,           -- 1, 2, 3, etc.
    element_type TEXT,            -- Shape, Label, Value, Icon, etc.
    sub_type TEXT,                -- Title, Description, Icon, etc.
    modifier TEXT,                -- Decorative, Primary, Featured, etc.
    full_name TEXT NOT NULL,      -- Original shape name

    -- Element classification
    category TEXT,                -- content, visual, structural, decorative, contextual
    zone_type TEXT,               -- title, label, value, description, etc.
    content_type TEXT,            -- text, number, image, shape
    is_repeating BOOLEAN DEFAULT FALSE,  -- True if part of Stage N pattern

    -- Geometry (in EMU)
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    rotation REAL DEFAULT 0,

    -- Center coordinates (calculated, for alignment checks)
    center_x INTEGER,
    center_y INTEGER,

    -- Visual properties
    fill_color TEXT,              -- Hex color or gradient spec
    stroke_color TEXT,
    stroke_width REAL,
    opacity REAL DEFAULT 1.0,

    -- Raw XML (for perfect reconstruction)
    xml_blob TEXT NOT NULL,       -- Full OOXML element as string

    -- Hierarchy
    parent_element_id TEXT REFERENCES elements(id),
    z_order INTEGER DEFAULT 0,    -- Stacking order

    -- Text content (for content elements)
    placeholder_text TEXT,        -- Original text (e.g., "Awareness")
    font_family TEXT,
    font_size REAL,
    font_color TEXT,
    text_align TEXT,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Stage patterns (learned relationships between stages)
CREATE TABLE IF NOT EXISTS stage_patterns (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
    pattern_type TEXT,            -- geometry_progression, color_sequence, connector_style

    -- Reference geometry (first stage)
    base_x REAL,                  -- First stage X position (inches)
    base_y REAL,                  -- First stage Y position (inches)
    base_width REAL,              -- First stage width (inches)
    base_height REAL,             -- First stage height (inches)

    -- Geometry progression (for scaling)
    width_ratio REAL,             -- Each stage width relative to previous (e.g., 0.85)
    height_ratio REAL DEFAULT 1.0,
    x_delta REAL,                 -- Horizontal shift per stage (inches)
    y_delta REAL,                 -- Vertical shift per stage (inches)

    -- Spacing
    gap_between_stages REAL,      -- Gap between stages (inches)

    -- Color progression
    color_palette TEXT,           -- JSON array of colors

    -- Connector info
    connector_element_ids TEXT,   -- JSON array of connector element IDs

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Layout zones (WHERE element types should be placed)
CREATE TABLE IF NOT EXISTS layout_zones (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,

    zone_name TEXT NOT NULL,      -- 'stage_shapes', 'callouts_left', 'callouts_right', 'icons'
    zone_type TEXT,               -- 'center', 'left', 'right', 'relative'

    -- Absolute positioning
    anchor_x TEXT,                -- 'slide_center', 'slide_left', 'slide_right', 'percentage'
    anchor_x_value REAL,          -- e.g., 6.67 for center, or 0.5 for percentage

    -- Bounds (inches)
    min_x REAL,
    max_x REAL,
    min_y REAL,
    max_y REAL,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Alignment rules (HOW elements relate to each other)
CREATE TABLE IF NOT EXISTS alignment_rules (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,

    rule_type TEXT NOT NULL,      -- 'center_on', 'align_to_edge', 'offset_from', 'alternate_sides'

    source_element_pattern TEXT,  -- Regex: 'Stage \d+ Icon'
    target_element_pattern TEXT,  -- Regex: 'Stage \d+ Shape'

    -- For alignment
    alignment_axis TEXT,          -- 'x', 'y', 'both'
    edge TEXT,                    -- 'left', 'right', 'top', 'bottom', 'center'

    -- For offsets
    offset_x REAL,
    offset_y REAL,

    -- For alternation
    alternation_pattern TEXT,     -- 'odd_right_even_left'

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Element relationships (direct links between specific elements)
CREATE TABLE IF NOT EXISTS element_relationships (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,

    source_element_id TEXT NOT NULL REFERENCES elements(id),
    target_element_id TEXT NOT NULL REFERENCES elements(id),

    relationship_type TEXT NOT NULL,  -- 'centered_on', 'left_of', 'right_of', 'connected_to'

    -- Offsets
    offset_x REAL,
    offset_y REAL,

    -- For connectors
    source_anchor TEXT,           -- 'center', 'left', 'right'
    target_anchor TEXT,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Content zones (where user content goes)
CREATE TABLE IF NOT EXISTS content_zones (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
    element_id TEXT REFERENCES elements(id),

    zone_name TEXT NOT NULL,      -- title, stage_1_label, stage_1_value, etc.
    zone_type TEXT,               -- text, number, image, date
    is_required BOOLEAN DEFAULT FALSE,
    default_content TEXT,         -- Placeholder content

    -- Constraints
    max_length INTEGER,           -- For text
    format_hint TEXT,             -- e.g., "$X.XM", "XX%"

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Template tags (for search/filtering)
CREATE TABLE IF NOT EXISTS template_tags (
    template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,            -- sales, funnel, timeline, comparison, etc.
    confidence REAL DEFAULT 1.0,  -- How confident we are in this tag
    PRIMARY KEY (template_id, tag)
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_elements_template ON elements(template_id);
CREATE INDEX IF NOT EXISTS idx_elements_item ON elements(item_keyword, item_index);
CREATE INDEX IF NOT EXISTS idx_elements_type ON elements(element_type);
CREATE INDEX IF NOT EXISTS idx_elements_repeating ON elements(is_repeating);
CREATE INDEX IF NOT EXISTS idx_stage_patterns_template ON stage_patterns(template_id);
CREATE INDEX IF NOT EXISTS idx_content_zones_template ON content_zones(template_id);
CREATE INDEX IF NOT EXISTS idx_alignment_rules_template ON alignment_rules(template_id);
