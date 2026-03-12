#!/usr/bin/env python3
"""Compare before (v4) and after (v5) 5-stage outputs to quantify improvement."""
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def get_stages(fname):
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))
    for top_el in sp_tree:
        tag = top_el.tag.split('}')[-1]
        if tag != 'grpSp': continue
        sub_groups = top_el.findall('{%s}grpSp' % NS_P)
        if len(sub_groups) >= 2:
            stages = []
            for sg in sub_groups:
                xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
                if xfrm is None: continue
                off = xfrm.find('{%s}off' % NS_A)
                ext = xfrm.find('{%s}ext' % NS_A)
                ch_ext = xfrm.find('{%s}chExt' % NS_A)
                stages.append({
                    'x': int(off.get('x')), 'y': int(off.get('y')),
                    'cx': int(ext.get('cx')), 'cy': int(ext.get('cy')),
                    'ch_cx': int(ch_ext.get('cx')), 'ch_cy': int(ch_ext.get('cy')),
                })
            return stages
    return []

print("BEFORE/AFTER COMPARISON: 5-stage output")
print("=" * 70)
before = get_stages('output/funnel_5stage_descriptor_v4.pptx')
after = get_stages('output/funnel_5stage_descriptor_v5.pptx')

print(f"\n{'Stage':<8} {'Metric':<12} {'Before (v4)':>12} {'After (v5)':>12} {'Delta':>8} {'Improvement':>12}")
print("-" * 70)

for i in range(min(len(before), len(after))):
    b, a = before[i], after[i]
    for key, label in [('x', 'x'), ('y', 'y'), ('cx', 'width'), ('cy', 'height')]:
        d = a[key] - b[key]
        if d != 0:
            print(f"  {i+1:<6} {label:<12} {b[key]:>12,} {a[key]:>12,} {d:>+8,}")

    # Check ext/chExt mode
    b_mode = "IDENTITY" if b['cx'] == b['ch_cx'] else "SCALED"
    a_mode = "IDENTITY" if a['cx'] == a['ch_cx'] else "SCALED"
    if b_mode != a_mode:
        print(f"  {i+1:<6} {'mode':<12} {b_mode:>12} {a_mode:>12} {'changed':>8}")

# Center drift comparison
print(f"\n{'Transition':<12} {'Before center_drift':>20} {'After center_drift':>20}")
print("-" * 55)
for i in range(min(len(before), len(after)) - 1):
    b_c1 = before[i]['x'] + before[i]['cx'] // 2
    b_c2 = before[i+1]['x'] + before[i+1]['cx'] // 2
    a_c1 = after[i]['x'] + after[i]['cx'] // 2
    a_c2 = after[i+1]['x'] + after[i+1]['cx'] // 2
    print(f"  {i+1}->{i+2:<7} {b_c2-b_c1:>+20d} {a_c2-a_c1:>+20d}")

# Bottom alignment
b_bot = before[-1]['y'] + before[-1]['cy']
a_bot = after[-1]['y'] + after[-1]['cy']
print(f"\nBottom: before={b_bot:,} after={a_bot:,} (source=5,974,634)")
print(f"  Before delta: {b_bot-5974634:+,d}")
print(f"  After delta:  {a_bot-5974634:+,d}")
