#!/usr/bin/env python3
"""Test Phase 14: Polar parametric vertex transform for radial templates.

Generates scaled PPTX files for visual verification.
"""
import sys
import os
sys.path.insert(0, 'scripts')
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auto_scaler import AutoScaler

OUTPUT_DIR = 'output2/phase14_polar'
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Template configs: (file, name, stage_counts)
TEMPLATES = [
    ('data/upload_circular.pptx', 'circular', [3, 4, 5, 7]),
    ('data/upload_circular1.pptx', 'circular1', [3, 4, 5]),
    ('data/uploadchevron.pptx', 'chevron', [5, 10]),
    ('data/uploadfunnel.pptx', 'hollow_funnel', [3, 5]),
    ('data/uploadfunnel1.pptx', 'funnel1', [3, 5]),
]

results = []
for fpath, name, counts in TEMPLATES:
    if not os.path.exists(fpath):
        print(f"SKIP {name}: {fpath} not found")
        continue

    print(f"\n{'='*60}")
    print(f"Template: {name} ({fpath})")
    print(f"{'='*60}")

    for count in counts:
        out_path = os.path.join(OUTPUT_DIR, f'{name}_{count}stages.pptx')
        try:
            scaler = AutoScaler(fpath)
            scaler.verbose = True
            scaler.scale_by_descriptor(count, out_path)
            print(f"  {count} stages -> {out_path} OK")
            results.append((name, count, 'OK'))
        except Exception as e:
            import traceback
            print(f"  {count} stages -> FAIL: {e}")
            traceback.print_exc()
            results.append((name, count, str(e)))

print(f"\n{'='*60}")
print("RESULTS SUMMARY")
print(f"{'='*60}")
for name, count, status in results:
    marker = 'PASS' if status == 'OK' else 'FAIL'
    print(f"  [{marker}] {name} {count}: {status}")
