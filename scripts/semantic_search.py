#!/usr/bin/env python3
"""
Semantic Search - Phase 3: Template Discovery

Search templates by natural language query using embeddings.
Three-tier search: semantic → local-semantic → keyword fallback.

Usage:
    python semantic_search.py index <template_name>
    python semantic_search.py index --all
    python semantic_search.py search "sales funnel"
    python semantic_search.py search "4-stage process" --type funnel --min-stages 3
    python semantic_search.py status
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).parent))

from db_schema_v2 import get_db
from embedding_generator import (
    embed_text, blob_to_embedding, embedding_to_blob,
    generate_description, index_template, reindex_all,
    _detect_backend, get_backend_info,
)


# =============================================================================
# Cosine Similarity
# =============================================================================

def cosine_similarity(a: List[float], b: List[float]) -> float:
    """Compute cosine similarity between two vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


# =============================================================================
# Search Functions
# =============================================================================

def search_templates(query: str, n_results: int = 5,
                     template_type: str = None,
                     min_stages: int = None,
                     max_stages: int = None,
                     backend: str = None,
                     verbose: bool = False) -> List[dict]:
    """Search templates by natural language query.

    Uses the best available method:
      1. Semantic search via embeddings (OpenAI or local)
      2. Keyword search via SQL LIKE (fallback)

    Returns list of dicts sorted by score:
      [{"template_id", "name", "type", "stage_count", "score", "description", "method"}, ...]
    """
    db = get_db()

    if backend is None:
        backend = _detect_backend()

    # Try semantic search first
    if backend != "keyword":
        results = _semantic_search(query, n_results, template_type,
                                    min_stages, max_stages, backend, verbose)
        if results:
            return results

    # Fallback to keyword search
    return _keyword_search(query, n_results, template_type,
                           min_stages, max_stages, verbose)


def _semantic_search(query: str, n_results: int,
                     template_type: str, min_stages: int,
                     max_stages: int, backend: str,
                     verbose: bool) -> List[dict]:
    """Search using embedding similarity."""
    db = get_db()

    # Embed the query
    try:
        query_vec, model, dim = embed_text(query, backend)
    except Exception as e:
        if verbose:
            print(f"  Embedding failed: {e}")
        return []

    if not query_vec:
        return []

    # Get all templates with embeddings
    all_rows = db.get_all_embeddings()

    if not all_rows:
        if verbose:
            print("  No indexed templates found")
        return []

    results = []
    for row in all_rows:
        # Check model compatibility
        if row['embedding_model'] != model:
            if verbose:
                print(f"  Skipping {row['name']}: model mismatch "
                      f"({row['embedding_model']} != {model})")
            continue

        # Metadata pre-filter
        if template_type and row['template_type'] != template_type:
            continue
        if min_stages and row['stage_count'] < min_stages:
            continue
        if max_stages and row['stage_count'] > max_stages:
            continue

        # Compute similarity
        stored_vec = blob_to_embedding(row['embedding_blob'], row['embedding_dim'])
        score = cosine_similarity(query_vec, stored_vec)

        results.append({
            "template_id": row['id'],
            "name": row['name'],
            "type": row['template_type'],
            "stage_count": row['stage_count'],
            "score": round(score, 4),
            "description": row['search_description'],
            "method": "semantic",
        })

    # Sort by score descending
    results.sort(key=lambda x: x['score'], reverse=True)
    return results[:n_results]


def _keyword_search(query: str, n_results: int,
                    template_type: str, min_stages: int,
                    max_stages: int, verbose: bool) -> List[dict]:
    """Fallback keyword search using SQL LIKE on descriptions and metadata."""
    import sqlite3
    db = get_db()

    conn = sqlite3.connect(db.db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Build WHERE clauses
    conditions = []
    params = []

    # Search in multiple text fields
    query_words = query.lower().split()
    for word in query_words:
        conditions.append(
            "(LOWER(search_description) LIKE ? OR LOWER(description) LIKE ? "
            "OR LOWER(tags) LIKE ? OR LOWER(use_cases) LIKE ? OR LOWER(name) LIKE ?)"
        )
        pattern = f"%{word}%"
        params.extend([pattern] * 5)

    if template_type:
        conditions.append("template_type = ?")
        params.append(template_type)
    if min_stages:
        conditions.append("stage_count >= ?")
        params.append(min_stages)
    if max_stages:
        conditions.append("stage_count <= ?")
        params.append(max_stages)

    where = " AND ".join(conditions) if conditions else "1=1"

    sql = f"""
        SELECT id, name, template_type, stage_count,
               search_description, description, tags, use_cases
        FROM templates
        WHERE {where}
        LIMIT ?
    """
    params.append(n_results)

    cursor.execute(sql, params)
    rows = cursor.fetchall()
    conn.close()

    results = []
    for row in rows:
        # Score based on word match count
        text = ' '.join([
            row['search_description'] or '',
            row['description'] or '',
            row['tags'] or '',
            row['use_cases'] or '',
            row['name'] or '',
        ]).lower()

        matches = sum(1 for w in query_words if w in text)
        score = matches / len(query_words) if query_words else 0

        results.append({
            "template_id": row['id'],
            "name": row['name'],
            "type": row['template_type'],
            "stage_count": row['stage_count'],
            "score": round(score, 4),
            "description": row['search_description'] or row['description'] or '',
            "method": "keyword",
        })

    results.sort(key=lambda x: x['score'], reverse=True)
    return results


# =============================================================================
# Status
# =============================================================================

def show_status():
    """Show search system status."""
    db = get_db()
    templates = db.list_templates()
    backend = _detect_backend()
    info = get_backend_info(backend)

    print(f"\nSemantic Search Status")
    print(f"{'=' * 50}")
    print(f"  Backend: {info['name']}")
    print(f"  Model: {info['model']}")
    print(f"  Dimension: {info['dim']}")
    print(f"  Requires: {info['requires']}")
    print()

    total = len(templates)
    indexed = sum(1 for t in templates if t.embedding_dim > 0)
    keyword_only = sum(1 for t in templates
                       if t.search_description and t.embedding_dim == 0)
    not_indexed = total - indexed - keyword_only

    print(f"  Templates: {total}")
    print(f"  Indexed (embeddings): {indexed}")
    print(f"  Keyword-only: {keyword_only}")
    print(f"  Not indexed: {not_indexed}")

    if templates:
        print(f"\n  {'Name':<25} {'Type':<10} {'Stages':<8} {'Model':<25} {'Dim'}")
        print(f"  {'-' * 75}")
        for t in templates:
            model = t.embedding_model or '(none)'
            dim = t.embedding_dim or '-'
            print(f"  {t.name:<25} {t.template_type:<10} {t.stage_count:<8} "
                  f"{model:<25} {dim}")


# =============================================================================
# CLI
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Semantic Search - Phase 3: Template Discovery"
    )
    sub = parser.add_subparsers(dest='command')

    # index
    idx_p = sub.add_parser('index', help='Index template(s) for search')
    idx_p.add_argument('name', nargs='?', help='Template name to index')
    idx_p.add_argument('--all', action='store_true', help='Reindex all templates')
    idx_p.add_argument('--backend', choices=['openai', 'local', 'keyword'],
                       help='Force specific backend')
    idx_p.add_argument('--verbose', '-v', action='store_true')

    # search
    search_p = sub.add_parser('search', help='Search templates')
    search_p.add_argument('query', help='Natural language search query')
    search_p.add_argument('--top', '-n', type=int, default=5,
                          help='Number of results')
    search_p.add_argument('--type', '-t', help='Filter by template type')
    search_p.add_argument('--min-stages', type=int, help='Minimum stage count')
    search_p.add_argument('--max-stages', type=int, help='Maximum stage count')
    search_p.add_argument('--backend', choices=['openai', 'local', 'keyword'],
                          help='Force specific backend')
    search_p.add_argument('--verbose', '-v', action='store_true')

    # status
    sub.add_parser('status', help='Show search system status')

    args = parser.parse_args()

    if args.command == 'index':
        if args.all:
            print("Reindexing all templates...")
            stats = reindex_all(backend=args.backend, verbose=args.verbose)
            print(f"\nDone: {stats['embedded']} embedded, "
                  f"{stats['keyword_only']} keyword-only, "
                  f"{stats['errors']} errors")
        elif args.name:
            db = get_db()
            template = db.get_template_by_name(args.name)
            if not template:
                print(f"Template not found: {args.name}")
                sys.exit(1)
            print(f"Indexing: {template.name}")
            result = index_template(template.id, backend=args.backend,
                                    verbose=args.verbose)
            print(f"  Result: {'embedded' if result else 'keyword-only'}")
        else:
            print("Specify a template name or --all")
            sys.exit(1)

    elif args.command == 'search':
        results = search_templates(
            args.query,
            n_results=args.top,
            template_type=args.type,
            min_stages=args.min_stages,
            max_stages=args.max_stages,
            backend=args.backend,
            verbose=args.verbose,
        )
        if not results:
            print("No results found.")
            return

        backend = args.backend or _detect_backend()
        print(f"\nSearch: \"{args.query}\" ({get_backend_info(backend)['name']})")
        print(f"{'=' * 70}")
        for i, r in enumerate(results, 1):
            print(f"\n  {i}. {r['name']} (score: {r['score']:.4f}, "
                  f"method: {r['method']})")
            print(f"     Type: {r['type']}, Stages: {r['stage_count']}")
            desc = r['description']
            if len(desc) > 120:
                desc = desc[:120] + '...'
            print(f"     {desc}")

    elif args.command == 'status':
        show_status()

    else:
        parser.print_help()


if __name__ == '__main__':
    main()
