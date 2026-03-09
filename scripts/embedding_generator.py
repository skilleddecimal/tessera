#!/usr/bin/env python3
"""
Embedding Generator - Phase 3: Semantic Search

Generates rich text descriptions from template metadata and creates
vector embeddings for similarity search.

Supports three embedding backends (auto-detected):
  1. OpenAI text-embedding-3-small (requires OPENAI_API_KEY)
  2. sentence-transformers all-MiniLM-L6-v2 (local, no API key)
  3. None (keyword fallback only)
"""

import json
import os
import struct
import sys
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).parent))

from db_schema_v2 import get_db, Template


# =============================================================================
# Embedding Backends
# =============================================================================

_OPENAI_MODEL = "text-embedding-3-small"
_OPENAI_DIM = 1536

_LOCAL_MODEL_NAME = "all-MiniLM-L6-v2"
_LOCAL_DIM = 384

_local_model = None  # Lazy-loaded


def _detect_backend() -> str:
    """Detect the best available embedding backend.

    Returns: 'openai', 'local', or 'keyword'
    """
    if os.environ.get("OPENAI_API_KEY"):
        try:
            import openai  # noqa: F401
            return "openai"
        except ImportError:
            pass

    try:
        import sentence_transformers  # noqa: F401
        return "local"
    except ImportError:
        pass

    return "keyword"


def get_backend_info(backend: str = None) -> dict:
    """Get info about the active embedding backend."""
    if backend is None:
        backend = _detect_backend()

    info = {
        "openai": {"name": "OpenAI", "model": _OPENAI_MODEL, "dim": _OPENAI_DIM,
                    "requires": "OPENAI_API_KEY env var + openai package"},
        "local":  {"name": "Local (sentence-transformers)", "model": _LOCAL_MODEL_NAME,
                    "dim": _LOCAL_DIM, "requires": "sentence-transformers package"},
        "keyword": {"name": "Keyword fallback", "model": "none", "dim": 0,
                     "requires": "nothing (no semantic search)"},
    }
    result = info.get(backend, info["keyword"])
    result["backend"] = backend
    return result


# =============================================================================
# Embedding Functions
# =============================================================================

def embed_text(text: str, backend: str = None) -> Tuple[List[float], str, int]:
    """Embed text using the best available backend.

    Returns: (embedding_vector, model_name, dimension)
    """
    if backend is None:
        backend = _detect_backend()

    if backend == "openai":
        return _embed_openai(text)
    elif backend == "local":
        return _embed_local(text)
    else:
        return [], "none", 0


def _embed_openai(text: str) -> Tuple[List[float], str, int]:
    """Embed using OpenAI API."""
    import openai

    client = openai.OpenAI()
    response = client.embeddings.create(
        model=_OPENAI_MODEL,
        input=text
    )
    vec = response.data[0].embedding
    return vec, _OPENAI_MODEL, len(vec)


def _embed_local(text: str) -> Tuple[List[float], str, int]:
    """Embed using local sentence-transformers model."""
    global _local_model

    if _local_model is None:
        from sentence_transformers import SentenceTransformer
        _local_model = SentenceTransformer(_LOCAL_MODEL_NAME)

    vec = _local_model.encode(text, normalize_embeddings=True).tolist()
    return vec, _LOCAL_MODEL_NAME, len(vec)


# =============================================================================
# Serialization (float list <-> bytes blob)
# =============================================================================

def embedding_to_blob(vec: List[float]) -> bytes:
    """Serialize embedding vector to bytes for SQLite BLOB storage."""
    return struct.pack(f'{len(vec)}f', *vec)


def blob_to_embedding(blob: bytes, dim: int) -> List[float]:
    """Deserialize embedding vector from SQLite BLOB."""
    if not blob or dim == 0:
        return []
    return list(struct.unpack(f'{dim}f', blob))


# =============================================================================
# Description Generator
# =============================================================================

def generate_description(template: Template, elements: list = None) -> str:
    """Generate a rich text description from template metadata for embedding.

    Combines structural info, use cases, visual characteristics, and
    element analysis into a search-friendly paragraph.
    """
    parts = []

    # Template identity
    parts.append(f"{template.template_type} template named '{template.name}'")
    parts.append(f"with {template.stage_count} stages")

    # Scaling range
    if template.min_stages and template.max_stages:
        parts.append(f"(supports {template.min_stages} to {template.max_stages} stages)")

    # Orientation
    if template.orientation:
        parts.append(f"in {template.orientation} orientation")

    # Use cases
    if template.use_cases:
        parts.append(f"Use cases: {', '.join(template.use_cases)}")

    # Tags
    if template.tags:
        parts.append(f"Tags: {', '.join(template.tags)}")

    # Industry
    if template.industry and template.industry != ['general']:
        parts.append(f"Industries: {', '.join(template.industry)}")

    # Visual characteristics
    colors = template.color_palette[:5] if template.color_palette else []
    if colors:
        parts.append(f"Color palette: {', '.join(f'#{c}' for c in colors)}")

    if template.title_font:
        parts.append(f"Typography: {template.title_font}")

    # Element analysis (if elements provided)
    if elements:
        elem_types = set()
        for e in elements:
            if e.parent_id is None and e.element_category != 'structural':
                name = e.semantic_name.lower()
                if 'callout' in name:
                    elem_types.add('callouts')
                elif 'connector' in name:
                    elem_types.add('connectors')
                elif 'title' in name:
                    elem_types.add('title')
                elif 'icon' in name:
                    elem_types.add('icons')
                elif 'label' in name:
                    elem_types.add('labels')

        if elem_types:
            parts.append(f"Features: {', '.join(sorted(elem_types))}")

        has_text = any(e.has_text for e in elements if e.parent_id is None)
        if has_text:
            parts.append("Contains editable text placeholders")

    # Template type-specific enrichment
    type_keywords = {
        'funnel': 'sales funnel, conversion pipeline, marketing funnel, lead generation, customer journey, filtering process, narrowing stages',
        'timeline': 'timeline, milestones, chronological, project phases, history, roadmap, progress tracker',
        'comparison': 'comparison, versus, side by side, pros cons, options, alternatives',
        'process': 'process flow, workflow, steps, procedure, sequential, how-to',
        'cycle': 'cycle, circular, recurring, loop, iterative, continuous',
        'hierarchy': 'hierarchy, organizational, tree, levels, ranking, structure',
        'pyramid': 'pyramid, levels, hierarchy, importance, priority, layered',
    }
    extra = type_keywords.get(template.template_type, '')
    if extra:
        parts.append(f"Related concepts: {extra}")

    # User-provided description
    if template.description:
        parts.append(template.description)

    return '. '.join(parts) + '.'


# =============================================================================
# Index Operations
# =============================================================================

def index_template(template_id: str, backend: str = None,
                   verbose: bool = False) -> bool:
    """Generate description + embedding for a template and store in DB.

    Returns True if embedding was generated, False if keyword-only.
    """
    db = get_db()
    template = db.get_template(template_id)
    if not template:
        raise ValueError(f"Template not found: {template_id}")

    elements = db.get_elements(template_id)

    # Generate rich description
    desc = generate_description(template, elements)

    if verbose:
        print(f"  Description ({len(desc)} chars):")
        print(f"    {desc[:200]}...")

    if backend is None:
        backend = _detect_backend()

    # Generate embedding
    vec, model, dim = embed_text(desc, backend)

    if vec:
        blob = embedding_to_blob(vec)
        db.update_embedding(template_id, desc, blob, model, dim)
        if verbose:
            print(f"  Embedded with {model} ({dim} dims, {len(blob)} bytes)")
        return True
    else:
        # Store description only (keyword search fallback)
        db.update_embedding(template_id, desc, None, "none", 0)
        if verbose:
            print("  No embedding backend available — keyword fallback only")
        return False


def reindex_all(backend: str = None, verbose: bool = False) -> dict:
    """Reindex all templates with fresh descriptions and embeddings."""
    db = get_db()
    templates = db.list_templates()

    stats = {"total": len(templates), "embedded": 0, "keyword_only": 0, "errors": 0}

    for t in templates:
        try:
            if index_template(t.id, backend=backend, verbose=verbose):
                stats["embedded"] += 1
            else:
                stats["keyword_only"] += 1
        except Exception as e:
            stats["errors"] += 1
            if verbose:
                print(f"  ERROR indexing {t.name}: {e}")

    return stats
