#!/usr/bin/env python3
"""Deep fit analysis: compare source child shapes and cross-stage transitions."""
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def analyze_file(fname):
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    parent = None
    for top_el in sp_tree:
        tag = top_el.tag.split('}')[-1]
        if tag == 'grpSp':
            sgs = top_el.findall('{%s}grpSp' % NS_P)
            if len(sgs) >= 2:
                parent = top_el
                break
    if parent is None:
        return []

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

        if pt['ch_cx'] > 0 and pt['ch_cy'] > 0:
            slide_x = pt['ox'] + (gt['ox'] - pt['ch_ox']) * (pt['cx'] / pt['ch_cx'])
            slide_y = pt['oy'] + (gt['oy'] - pt['ch_oy']) * (pt['cy'] / pt['ch_cy'])
            slide_cx = gt['cx'] * (pt['cx'] / pt['ch_cx'])
            slide_cy = gt['cy'] * (pt['cy'] / pt['ch_cy'])
        else:
            slide_x, slide_y, slide_cx, slide_cy = gt['ox'], gt['oy'], gt['cx'], gt['cy']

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

            cx_val = int(c_off.get('x'))
            cy_val = int(c_off.get('y'))
            ccx = int(c_ext.get('cx'))
            ccy = int(c_ext.get('cy'))

            is_shell = ccx >= gt['ch_cx'] * 0.95

            if gt['ch_cx'] > 0 and gt['ch_cy'] > 0:
                grp_x = gt['ox'] + (cx_val - gt['ch_ox']) * (gt['cx'] / gt['ch_cx'])
                grp_y = gt['oy'] + (cy_val - gt['ch_oy']) * (gt['cy'] / gt['ch_cy'])
                grp_cx = ccx * (gt['cx'] / gt['ch_cx'])
                grp_cy = ccy * (gt['cy'] / gt['ch_cy'])

                if pt['ch_cx'] > 0:
                    s_x = pt['ox'] + (grp_x - pt['ch_ox']) * (pt['cx'] / pt['ch_cx'])
                    s_y = pt['oy'] + (grp_y - pt['ch_oy']) * (pt['cy'] / pt['ch_cy'])
                    s_cx = grp_cx * (pt['cx'] / pt['ch_cx'])
                    s_cy = grp_cy * (pt['cy'] / pt['ch_cy'])
                else:
                    s_x, s_y, s_cx, s_cy = grp_x, grp_y, grp_cx, grp_cy
            else:
                s_x, s_y, s_cx, s_cy = cx_val, cy_val, ccx, ccy

            path_info = None
            cust_geom = sp_pr.find('{%s}custGeom' % NS_A)
            if cust_geom is not None:
                for path_el in cust_geom.findall('.//{%s}path' % NS_A):
                    pw = int(path_el.get('w', 0))
                    ph = int(path_el.get('h', 0))
                    if pw == 0 or ph == 0: continue

                    pts = []
                    for cmd in path_el:
                        for pt_el in cmd.findall('{%s}pt' % NS_A):
                            pts.append((int(pt_el.get('x', 0)), int(pt_el.get('y', 0))))

                    if pts:
                        top_pts = [p for p in pts if p[1] < ph * 0.05]
                        bot_pts = [p for p in pts if p[1] > ph * 0.95]

                        top_w = (max(p[0] for p in top_pts) - min(p[0] for p in top_pts)) if top_pts else 0
                        bot_w = (max(p[0] for p in bot_pts) - min(p[0] for p in bot_pts)) if bot_pts else 0

                        scale_chain = (ccx / pw) * (gt['cx'] / gt['ch_cx']) * (pt['cx'] / pt['ch_cx']) if pw > 0 else 0
                        top_w_emu = top_w * scale_chain
                        bot_w_emu = bot_w * scale_chain

                        path_info = {
                            'pw': pw, 'ph': ph,
                            'top_w': top_w, 'bot_w': bot_w,
                            'top_w_emu': top_w_emu, 'bot_w_emu': bot_w_emu,
                            'n_pts': len(pts),
                        }

            children.append({
                'name': name, 'role': 'shell' if is_shell else 'cap',
                'raw_x': cx_val, 'raw_y': cy_val, 'raw_cx': ccx, 'raw_cy': ccy,
                'slide_x': s_x, 'slide_y': s_y, 'slide_cx': s_cx, 'slide_cy': s_cy,
                'path': path_info,
            })

        stages.append({
            'gt': gt, 'slide_x': slide_x, 'slide_y': slide_y,
            'slide_cx': slide_cx, 'slide_cy': slide_cy,
            'children': children,
        })

    return stages

# Analyze source
print("=" * 80)
print("SOURCE TEMPLATE: data/uploadfunnel.pptx")
print("=" * 80)
src_stages = analyze_file('data/uploadfunnel.pptx')

for i, st in enumerate(src_stages):
    gt = st['gt']
    print(f"\n--- Stage {i+1} ---")
    print(f"  Group: off=({gt['ox']:,}, {gt['oy']:,}) ext=({gt['cx']:,}x{gt['cy']:,})")
    print(f"         chOff=({gt['ch_ox']:,}, {gt['ch_oy']:,}) chExt=({gt['ch_cx']:,}x{gt['ch_cy']:,})")
    ext_match_x = "IDENTITY" if gt['cx'] == gt['ch_cx'] else f"SCALED {gt['cx']/gt['ch_cx']:.6f}"
    ext_match_y = "IDENTITY" if gt['cy'] == gt['ch_cy'] else f"SCALED {gt['cy']/gt['ch_cy']:.6f}"
    print(f"  ext/chExt: X={ext_match_x}, Y={ext_match_y}")

    for c in st['children']:
        print(f"  [{c['role']:5s}] {c['name']:20s} raw=({c['raw_x']:,},{c['raw_y']:,}) {c['raw_cx']:,}x{c['raw_cy']:,}")
        if c['path']:
            p = c['path']
            print(f"          path: {p['pw']}x{p['ph']} [{p['n_pts']} pts] top_w={p['top_w']} bot_w={p['bot_w']}")
            print(f"          EMU: top_w={p['top_w_emu']:,.1f} bot_w={p['bot_w_emu']:,.1f}")

# Cross-stage analysis
print(f"\n{'=' * 80}")
print("CROSS-STAGE TRANSITIONS (source)")
print("=" * 80)
for i in range(len(src_stages) - 1):
    curr = src_stages[i]
    nxt = src_stages[i+1]

    curr_shells = [c for c in curr['children'] if c['role'] == 'shell']
    next_shells = [c for c in nxt['children'] if c['role'] == 'shell']
    curr_caps = [c for c in curr['children'] if c['role'] == 'cap']

    if curr_shells and next_shells:
        curr_shell = max(curr_shells, key=lambda c: c['slide_cx'])
        next_shell = max(next_shells, key=lambda c: c['slide_cx'])

        curr_bottom = curr_shell['slide_y'] + curr_shell['slide_cy']
        next_top = next_shell['slide_y']
        y_gap = next_top - curr_bottom

        print(f"\n  Stage {i+1} -> Stage {i+2}:")
        print(f"    Shell: bottom={curr_bottom:,.1f}  next_top={next_top:,.1f}  gap={y_gap:+,.1f} EMU")

        if curr_shell['path'] and next_shell['path']:
            shell_bot_w = curr_shell['path']['bot_w_emu']
            next_top_w = next_shell['path']['top_w_emu']
            print(f"    Shell bot width: {shell_bot_w:,.1f}  Next top width: {next_top_w:,.1f}  delta={next_top_w - shell_bot_w:+,.1f}")

        if curr_caps:
            cap = max(curr_caps, key=lambda c: c['slide_cx'])
            cap_left = cap['slide_x']
            cap_right = cap['slide_x'] + cap['slide_cx']
            next_left = next_shell['slide_x']
            next_right = next_shell['slide_x'] + next_shell['slide_cx']
            overshoot_l = next_left - cap_left
            overshoot_r = cap_right - next_right
            print(f"    Cap width: {cap['slide_cx']:,.1f}  Next shell width: {next_shell['slide_cx']:,.1f}")
            print(f"    Cap overshoot: L={overshoot_l:+,.1f}  R={overshoot_r:+,.1f} EMU")
