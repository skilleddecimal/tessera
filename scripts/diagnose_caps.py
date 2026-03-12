#!/usr/bin/env python3
"""Diagnose cap fitting: extract every child shape's rendered position at transitions."""
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def analyze(fname):
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    # Find funnel parent group
    parent = None
    for top_el in sp_tree:
        tag = top_el.tag.split('}')[-1]
        if tag == 'grpSp':
            sgs = top_el.findall('{%s}grpSp' % NS_P)
            if len(sgs) >= 2:
                parent = top_el
                break
    if parent is None:
        print("No parent group found")
        return

    # Parent transform
    p_xfrm = parent.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
    p_off = p_xfrm.find('{%s}off' % NS_A)
    p_ext = p_xfrm.find('{%s}ext' % NS_A)
    p_choff = p_xfrm.find('{%s}chOff' % NS_A)
    p_chext = p_xfrm.find('{%s}chExt' % NS_A)
    pt = {
        'ox': int(p_off.get('x')), 'oy': int(p_off.get('y')),
        'cx': int(p_ext.get('cx')), 'cy': int(p_ext.get('cy')),
        'ch_ox': int(p_choff.get('x')), 'ch_oy': int(p_choff.get('y')),
        'ch_cx': int(p_chext.get('cx')), 'ch_cy': int(p_chext.get('cy')),
    }
    p_sx = pt['cx'] / pt['ch_cx'] if pt['ch_cx'] > 0 else 1
    p_sy = pt['cy'] / pt['ch_cy'] if pt['ch_cy'] > 0 else 1

    stages = []
    for sg in parent.findall('{%s}grpSp' % NS_P):
        xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if xfrm is None: continue
        off = xfrm.find('{%s}off' % NS_A)
        ext = xfrm.find('{%s}ext' % NS_A)
        choff = xfrm.find('{%s}chOff' % NS_A)
        chext = xfrm.find('{%s}chExt' % NS_A)

        gt = {
            'ox': int(off.get('x')), 'oy': int(off.get('y')),
            'cx': int(ext.get('cx')), 'cy': int(ext.get('cy')),
            'ch_ox': int(choff.get('x')), 'ch_oy': int(choff.get('y')),
            'ch_cx': int(chext.get('cx')), 'ch_cy': int(chext.get('cy')),
        }
        g_sx = gt['cx'] / gt['ch_cx'] if gt['ch_cx'] > 0 else 1
        g_sy = gt['cy'] / gt['ch_cy'] if gt['ch_cy'] > 0 else 1

        children = []
        for child in sg.findall('{%s}sp' % NS_P):
            nv = child.find('{%s}nvSpPr' % NS_P)
            name = ''
            if nv is not None:
                cnv = nv.find('{%s}cNvPr' % NS_P)
                if cnv is not None:
                    name = cnv.get('name', '')

            sp_pr = child.find('{%s}spPr' % NS_P)
            if sp_pr is None: continue
            c_xfrm = sp_pr.find('{%s}xfrm' % NS_A)
            if c_xfrm is None: continue
            c_off = c_xfrm.find('{%s}off' % NS_A)
            c_ext = c_xfrm.find('{%s}ext' % NS_A)
            if c_off is None or c_ext is None: continue

            # Child coords (in group's child space)
            cx_val = int(c_off.get('x'))
            cy_val = int(c_off.get('y'))
            ccx = int(c_ext.get('cx'))
            ccy = int(c_ext.get('cy'))

            # Convert to slide space through group transform then parent transform
            # Step 1: child space -> group output space (= parent child space)
            grp_x = gt['ox'] + (cx_val - gt['ch_ox']) * g_sx
            grp_y = gt['oy'] + (cy_val - gt['ch_oy']) * g_sy
            grp_cx = ccx * g_sx
            grp_cy = ccy * g_sy

            # Step 2: parent child space -> slide space
            slide_x = pt['ox'] + (grp_x - pt['ch_ox']) * p_sx
            slide_y = pt['oy'] + (grp_y - pt['ch_oy']) * p_sy
            slide_cx = grp_cx * p_sx
            slide_cy = grp_cy * p_sy

            is_shell = ccx >= gt['ch_cx'] * 0.95

            children.append({
                'name': name, 'role': 'shell' if is_shell else 'cap',
                'child_x': cx_val, 'child_y': cy_val, 'child_cx': ccx, 'child_cy': ccy,
                'slide_x': slide_x, 'slide_y': slide_y,
                'slide_cx': slide_cx, 'slide_cy': slide_cy,
                'slide_right': slide_x + slide_cx,
                'slide_bottom': slide_y + slide_cy,
            })

        stages.append({
            'gt': gt, 'g_sx': g_sx, 'g_sy': g_sy,
            'slide_x': pt['ox'] + (gt['ox'] - pt['ch_ox']) * p_sx,
            'slide_y': pt['oy'] + (gt['oy'] - pt['ch_oy']) * p_sy,
            'slide_cx': gt['cx'] * p_sx,
            'slide_cy': gt['cy'] * p_sy,
            'children': children,
        })

    return stages


def print_analysis(label, fname):
    print(f"\n{'='*80}")
    print(f"  {label}: {fname}")
    print(f"{'='*80}")
    stages = analyze(fname)
    if not stages:
        return

    for i, st in enumerate(stages):
        print(f"\n--- Stage {i+1} (group slide: y={st['slide_y']:,.1f}..{st['slide_y']+st['slide_cy']:,.1f}, cx={st['slide_cx']:,.1f}) ---")
        print(f"    ext/chExt: sx={st['g_sx']:.6f} sy={st['g_sy']:.6f}")

        for c in st['children']:
            role_tag = f"[{c['role']:5s}]"
            print(f"  {role_tag} {c['name']:20s}"
                  f"  slide: x={c['slide_x']:>12,.1f}  y={c['slide_y']:>12,.1f}"
                  f"  cx={c['slide_cx']:>10,.1f}  cy={c['slide_cy']:>10,.1f}"
                  f"  bottom={c['slide_bottom']:>12,.1f}")

    # Transition analysis
    print(f"\n{'='*80}")
    print(f"  TRANSITION ANALYSIS")
    print(f"{'='*80}")

    for i in range(len(stages) - 1):
        curr = stages[i]
        nxt = stages[i + 1]

        curr_shells = [c for c in curr['children'] if c['role'] == 'shell']
        curr_caps = [c for c in curr['children'] if c['role'] == 'cap']
        next_shells = [c for c in nxt['children'] if c['role'] == 'shell']

        print(f"\n  Stage {i+1} -> Stage {i+2}:")

        # Shell-to-shell vertical continuity
        if curr_shells and next_shells:
            for cs in curr_shells:
                for ns in next_shells:
                    if cs['slide_cx'] > curr['slide_cx'] * 0.9 and ns['slide_cx'] > nxt['slide_cx'] * 0.9:
                        gap = ns['slide_y'] - cs['slide_bottom']
                        print(f"    Shell vertical: {cs['name']} bottom={cs['slide_bottom']:,.1f} -> {ns['name']} top={ns['slide_y']:,.1f}  gap={gap:+,.1f}")

        # Cap vs next stage shell width
        if curr_caps and next_shells:
            widest_cap = max(curr_caps, key=lambda c: c['slide_cx'])
            widest_shell = max(next_shells, key=lambda c: c['slide_cx'])
            cap_left = widest_cap['slide_x']
            cap_right = widest_cap['slide_right']
            shell_left = widest_shell['slide_x']
            shell_right = widest_shell['slide_right']
            print(f"    Cap: {widest_cap['name']} x=[{cap_left:,.1f}..{cap_right:,.1f}] cx={widest_cap['slide_cx']:,.1f}")
            print(f"    Next shell: {widest_shell['name']} x=[{shell_left:,.1f}..{shell_right:,.1f}] cx={widest_shell['slide_cx']:,.1f}")
            print(f"    Overshoot: L={shell_left-cap_left:+,.1f}  R={cap_right-shell_right:+,.1f}")

            # Cap vertical position vs next stage
            for cap in curr_caps:
                for ns in next_shells:
                    if cap['slide_cx'] > 0.5 * widest_cap['slide_cx']:
                        v_overlap = cap['slide_bottom'] - ns['slide_y']
                        print(f"    Cap-shell V: {cap['name']} bottom={cap['slide_bottom']:,.1f} vs {ns['name']} top={ns['slide_y']:,.1f}  overlap={v_overlap:+,.1f}")

    # Also check the VERY TOP (lid top) and VERY BOTTOM
    print(f"\n  EDGES:")
    first_stage = stages[0]
    for c in first_stage['children']:
        print(f"    Lid child: {c['name']:20s} top={c['slide_y']:,.1f}  bottom={c['slide_bottom']:,.1f}")

    last_stage = stages[-1]
    for c in last_stage['children']:
        print(f"    Last child: {c['name']:20s} top={c['slide_y']:,.1f}  bottom={c['slide_bottom']:,.1f}")


# Compare source and 5-stage output
print_analysis("SOURCE (4 stages)", "data/uploadfunnel.pptx")
print_analysis("OUTPUT (5 stages, v5)", "output/funnel_5stage_descriptor_v5.pptx")
