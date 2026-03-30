"""Layer 4: Offline Rule Mining — batch analyze disagreements to surface patterns.

Run periodically or on-demand to:
1. Analyze all stored disagreements
2. Find common structural patterns where vision corrects rules
3. Suggest new candidate generation strategies
4. Graduate patterns into learned rules

Usage:
    python -m detect.rule_miner --db infographai.db
    python -m detect.rule_miner --db infographai.db --auto-resolve
    python -m detect.rule_miner --db infographai.db --graduate
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

from .feedback import (
    auto_resolve_by_vision_quality,
    check_graduated_rules,
    ensure_feedback_tables,
)
from .gating import ensure_accuracy_table


# ---------------------------------------------------------------------------
#  Mining: analyze disagreement patterns
# ---------------------------------------------------------------------------

def mine_patterns(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Analyze all disagreements to find common correction patterns.

    Returns a list of pattern summaries sorted by frequency.
    """
    ensure_feedback_tables(conn)

    rows = conn.execute("""
        SELECT structural_context, signal_type, rules_value, vision_value,
               resolution
        FROM disagreements
        ORDER BY created_at
    """).fetchall()

    if not rows:
        return []

    # Group by (signal_type, structural context fingerprint)
    patterns: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
        'count': 0,
        'resolved': 0,
        'vision_correct': 0,
        'rules_correct': 0,
        'signal_types': Counter(),
        'example_contexts': [],
        'corrections': [],
    })

    for row in rows:
        ctx = json.loads(row['structural_context'])
        fp = _coarse_fingerprint(ctx)
        signal = row['signal_type']
        key = f'{signal}|{fp}'

        p = patterns[key]
        p['count'] += 1
        p['signal_types'][signal] += 1
        if row['resolution'] == 'vision_correct':
            p['vision_correct'] += 1
            p['resolved'] += 1
        elif row['resolution'] == 'rules_correct':
            p['rules_correct'] += 1
            p['resolved'] += 1
        elif row['resolution'] != 'pending':
            p['resolved'] += 1

        if len(p['example_contexts']) < 3:
            p['example_contexts'].append(ctx)
        p['corrections'].append({
            'rules': row['rules_value'],
            'vision': row['vision_value'],
        })

    # Convert to list and compute statistics
    results = []
    for key, p in patterns.items():
        accuracy = (p['vision_correct'] / p['resolved']
                    if p['resolved'] > 0 else 0.0)
        results.append({
            'pattern_key': key,
            'count': p['count'],
            'resolved': p['resolved'],
            'vision_accuracy': accuracy,
            'signal_types': dict(p['signal_types']),
            'example_context': p['example_contexts'][0] if p['example_contexts'] else {},
            'suggestion': _suggest_improvement(key, p, accuracy),
        })

    results.sort(key=lambda x: x['count'], reverse=True)
    return results


def _coarse_fingerprint(ctx: Dict[str, Any]) -> str:
    """Create a coarse fingerprint for pattern matching.

    More lenient than the feedback module's fingerprint — groups
    structurally similar situations for mining purposes.
    """
    parts = [
        f'groups={"yes" if ctx.get("group_count", 0) > 0 else "no"}',
        f'sigs={"yes" if ctx.get("path_signature_count", 0) > 0 else "no"}',
        f'prog={"yes" if ctx.get("has_size_progression", False) else "no"}',
        f'depth={min(ctx.get("nesting_depth", 0), 3)}',
    ]
    return '|'.join(parts)


def _suggest_improvement(key: str, pattern: Dict, accuracy: float) -> str:
    """Generate a human-readable improvement suggestion."""
    signal = key.split('|')[0]
    ctx = pattern['example_contexts'][0] if pattern['example_contexts'] else {}
    count = pattern['count']

    if signal == 'stage_count' and accuracy > 0.7:
        if ctx.get('group_count', 0) > 0:
            return (f'Rules miscounts stages in grouped layouts ({count}x). '
                    f'Group-based candidate generation (Strategy F) should help.')
        return (f'Rules miscounts stages ({count}x). '
                f'Consider adjusting candidate scoring weights.')

    if signal == 'pattern_type' and accuracy > 0.7:
        return (f'Rules misidentifies pattern type ({count}x). '
                f'Pattern scoring may need recalibration.')

    if signal == 'missed_elements' and accuracy > 0.7:
        if ctx.get('has_size_progression'):
            return (f'Rules misses elements in size-progressive layouts ({count}x). '
                    f'Size progression scoring (Layer 1) should help.')
        return f'Rules misses elements ({count}x). Review candidate generation thresholds.'

    if count >= 5 and accuracy > 0.7:
        return f'Pattern recurs {count}x with {accuracy:.0%} vision accuracy. Ready for graduation.'

    return f'Observed {count}x, accuracy={accuracy:.0%}. Needs more data.'


# ---------------------------------------------------------------------------
#  Summary report
# ---------------------------------------------------------------------------

def mining_report(conn: sqlite3.Connection) -> str:
    """Generate a comprehensive mining report."""
    ensure_feedback_tables(conn)

    # Overall stats
    total = conn.execute('SELECT COUNT(*) FROM disagreements').fetchone()[0]
    pending = conn.execute(
        "SELECT COUNT(*) FROM disagreements WHERE resolution='pending'"
    ).fetchone()[0]
    vision_correct = conn.execute(
        "SELECT COUNT(*) FROM disagreements WHERE resolution='vision_correct'"
    ).fetchone()[0]
    rules_correct = conn.execute(
        "SELECT COUNT(*) FROM disagreements WHERE resolution='rules_correct'"
    ).fetchone()[0]

    lines = [
        '=' * 60,
        'RULE MINING REPORT',
        '=' * 60,
        f'Total disagreements:  {total}',
        f'Pending resolution:   {pending}',
        f'Vision was right:     {vision_correct}',
        f'Rules was right:      {rules_correct}',
        '',
    ]

    # Pattern analysis
    patterns = mine_patterns(conn)
    if patterns:
        lines.append(f'Discovered {len(patterns)} recurring patterns:')
        lines.append('')
        for p in patterns[:10]:
            lines.append(f'  [{p["count"]}x] {p["pattern_key"]}')
            lines.append(f'    Vision accuracy: {p["vision_accuracy"]:.0%} '
                         f'({p["resolved"]} resolved)')
            lines.append(f'    Suggestion: {p["suggestion"]}')
            lines.append('')
    else:
        lines.append('No recurring patterns found yet.')
        lines.append('')

    # Graduated rules
    try:
        learned = conn.execute(
            'SELECT * FROM learned_rules WHERE active=1 ORDER BY confidence DESC'
        ).fetchall()
        if learned:
            lines.append(f'Active learned rules: {len(learned)}')
            for r in learned:
                lines.append(f'  [{r["rule_name"]}] '
                             f'accuracy={r["accuracy"]:.0%}, '
                             f'samples={r["sample_count"]}, '
                             f'confidence={r["confidence"]:.2f}')
            lines.append('')
    except Exception:
        pass

    # Accuracy by pattern
    try:
        ensure_accuracy_table(conn)
        acc_rows = conn.execute(
            'SELECT * FROM accuracy_by_pattern ORDER BY total_count DESC'
        ).fetchall()
        if acc_rows:
            lines.append('Rules accuracy by pattern type:')
            for r in acc_rows:
                lines.append(f'  {r["pattern_type"]}: '
                             f'{r["rules_accuracy"]:.0%} '
                             f'({r["total_count"]} slides)')
            lines.append('')
    except Exception:
        pass

    lines.append('=' * 60)
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
#  CLI entry point
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Rule mining for detection system')
    parser.add_argument('--db', default='infographai.db', help='Database path')
    parser.add_argument('--auto-resolve', action='store_true',
                        help='Auto-resolve pending disagreements by vision quality')
    parser.add_argument('--graduate', action='store_true',
                        help='Check and graduate recurring patterns into rules')
    parser.add_argument('--report', action='store_true', default=True,
                        help='Print mining report')
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    ensure_feedback_tables(conn)

    if args.auto_resolve:
        n = auto_resolve_by_vision_quality(conn)
        print(f'Auto-resolved {n} disagreements')

    if args.graduate:
        graduated = check_graduated_rules(conn)
        if graduated:
            print(f'Graduated {len(graduated)} new rules:')
            for g in graduated:
                print(f'  {g["rule_name"]}: accuracy={g["accuracy"]:.0%}, '
                      f'samples={g["sample_count"]}')
        else:
            print('No patterns ready for graduation.')

    if args.report:
        print(mining_report(conn))

    conn.close()


if __name__ == '__main__':
    main()
