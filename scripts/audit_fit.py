#!/usr/bin/env python3
"""Audit: roundtrip fidelity + cross-stage fit quality for all generated variants."""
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
        if tag != 'grpSp':
            continue
        sub_groups = top_el.findall('{%s}grpSp' % NS_P)
        if len(sub_groups) >= 2:
            stages = []
            for sg in sub_groups:
                xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
                if xfrm is None: continue
                off = xfrm.find('{%s}off' % NS_A)
                ext = xfrm.find('{%s}ext' % NS_A)
                ch_off = xfrm.find('{%s}chOff' % NS_A)
                ch_ext = xfrm.find('{%s}chExt' % NS_A)
                stages.append({
                    'x': int(off.get('x')), 'y': int(off.get('y')),
                    'cx': int(ext.get('cx')), 'cy': int(ext.get('cy')),
                    'ch_x': int(ch_off.get('x')), 'ch_y': int(ch_off.get('y')),
                    'ch_cx': int(ch_ext.get('cx')), 'ch_cy': int(ch_ext.get('cy')),
                })
            return stages
    return []

# Roundtrip
print("=" * 70)
print("ROUNDTRIP: source vs 4-stage output")
print("=" * 70)
src = get_stages('data/uploadfunnel.pptx')
rt = get_stages('output/funnel_4stage_roundtrip.pptx')
all_exact = True
for i in range(min(len(src), len(rt))):
    s, r = src[i], rt[i]
    diffs = {k: r[k] - s[k] for k in ['x', 'y', 'cx', 'cy', 'ch_x', 'ch_y', 'ch_cx', 'ch_cy']}
    has_diff = any(v != 0 for v in diffs.values())
    if has_diff:
        all_exact = False
        print(f"  Stage {i+1}: DRIFT {diffs}")
    else:
        print(f"  Stage {i+1}: EXACT")
if all_exact:
    print("  ALL STAGES EXACT MATCH")

# Cross-stage continuity
for label, fname in [
    ("3-stage v3", "output/funnel_3stage_descriptor_v3.pptx"),
    ("5-stage v5", "output/funnel_5stage_descriptor_v5.pptx"),
    ("7-stage v3", "output/funnel_7stage_descriptor_v3.pptx"),
]:
    print(f"\n{'=' * 70}")
    print(f"CROSS-STAGE: {label}")
    print(f"{'=' * 70}")
    stages = get_stages(fname)

    # Check ext vs chExt
    for i, s in enumerate(stages):
        ext_eq = s['cx'] == s['ch_cx'] and s['cy'] == s['ch_cy']
        scale_x = s['cx'] / s['ch_cx'] if s['ch_cx'] > 0 else 0
        scale_y = s['cy'] / s['ch_cy'] if s['ch_cy'] > 0 else 0
        center = s['x'] + s['cx'] // 2
        mode = "IDENTITY" if ext_eq else f"SCALED x={scale_x:.4f} y={scale_y:.4f}"
        print(f"  Stage {i+1}: {s['cx']:,}x{s['cy']:,} at ({s['x']:,},{s['y']:,}) center={center:,} [{mode}]")

    for i in range(len(stages)-1):
        curr_bottom = stages[i]['y'] + stages[i]['cy']
        next_top = stages[i+1]['y']
        overlap = curr_bottom - next_top
        curr_center = stages[i]['x'] + stages[i]['cx'] // 2
        next_center = stages[i+1]['x'] + stages[i+1]['cx'] // 2
        width_step = stages[i]['cx'] - stages[i+1]['cx']
        print(f"  {i+1}->{i+2}: overlap={overlap:,} center_drift={next_center-curr_center:+d} width_step={width_step:+,d}")

    # Bottom alignment check
    last = stages[-1]
    bottom = last['y'] + last['cy']
    print(f"  Bottom: {bottom:,} (source: 5,974,634, delta={bottom-5974634:+,d})")
