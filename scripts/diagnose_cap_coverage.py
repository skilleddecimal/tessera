#!/usr/bin/env python3
"""Diagnose: compare cap VISUAL coverage in source vs output.
Focus on how much of the cap's freeform path is filled vs padding."""
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def get_cap_details(fname):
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
    if not parent:
        return

    results = []
    for si, sg in enumerate(parent.findall('{%s}grpSp' % NS_P)):
        xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if xfrm is None: continue
        ext = xfrm.find('{%s}ext' % NS_A)
        chext = xfrm.find('{%s}chExt' % NS_A)
        g_cx = int(ext.get('cx'))
        g_cy = int(ext.get('cy'))
        ch_cx = int(chext.get('cx'))
        ch_cy = int(chext.get('cy'))
        sx = g_cx / ch_cx if ch_cx > 0 else 1
        sy = g_cy / ch_cy if ch_cy > 0 else 1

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
            c_ext = c_xfrm.find('{%s}ext' % NS_A)
            c_off = c_xfrm.find('{%s}off' % NS_A)
            if c_ext is None: continue

            ccx = int(c_ext.get('cx'))
            ccy = int(c_ext.get('cy'))

            # Check if cap
            if ccx >= ch_cx * 0.95:
                continue  # shell, skip

            # Get path details
            cust_geom = sp_pr.find('{%s}custGeom' % NS_A)
            if cust_geom is None:
                continue

            for path_el in cust_geom.findall('.//{%s}path' % NS_A):
                pw = int(path_el.get('w', 0))
                ph = int(path_el.get('h', 0))
                if pw == 0 or ph == 0: continue

                pts = []
                for cmd in path_el:
                    for pt_el in cmd.findall('{%s}pt' % NS_A):
                        pts.append((int(pt_el.get('x', 0)), int(pt_el.get('y', 0))))

                if not pts:
                    continue

                min_y = min(p[1] for p in pts)
                max_y = max(p[1] for p in pts)
                min_x = min(p[0] for p in pts)
                max_x = max(p[0] for p in pts)

                # Path fill ratio: how much of the path's bounding box is used
                y_fill = (max_y - min_y) / ph if ph > 0 else 0
                x_fill = (max_x - min_x) / pw if pw > 0 else 0

                # Top padding: distance from path top to first vertex
                top_pad_frac = min_y / ph if ph > 0 else 0
                bot_pad_frac = (ph - max_y) / ph if ph > 0 else 0

                # Rendered dimensions
                rendered_cx = ccx * sx
                rendered_cy = ccy * sy

                results.append({
                    'stage': si + 1, 'name': name,
                    'child_cx': ccx, 'child_cy': ccy,
                    'rendered_cx': rendered_cx, 'rendered_cy': rendered_cy,
                    'sx': sx, 'sy': sy,
                    'pw': pw, 'ph': ph,
                    'path_min_y': min_y, 'path_max_y': max_y,
                    'y_fill': y_fill, 'x_fill': x_fill,
                    'top_pad_frac': top_pad_frac, 'bot_pad_frac': bot_pad_frac,
                    'top_pad_emu': top_pad_frac * rendered_cy,
                    'bot_pad_emu': bot_pad_frac * rendered_cy,
                })

    return results


print("=" * 90)
print("SOURCE CAP DETAILS")
print("=" * 90)
src = get_cap_details('data/uploadfunnel.pptx')
for c in src:
    print(f"  Stage {c['stage']} {c['name']:20s}  child={c['child_cx']:,}x{c['child_cy']:,}"
          f"  rendered={c['rendered_cx']:,.0f}x{c['rendered_cy']:,.0f}"
          f"  sy={c['sy']:.4f}")
    print(f"    path={c['pw']}x{c['ph']}  y_fill={c['y_fill']:.3f}  x_fill={c['x_fill']:.3f}"
          f"  top_pad={c['top_pad_frac']:.3f} ({c['top_pad_emu']:,.0f} EMU)"
          f"  bot_pad={c['bot_pad_frac']:.3f} ({c['bot_pad_emu']:,.0f} EMU)")

print(f"\n{'=' * 90}")
print("OUTPUT 5-STAGE CAP DETAILS")
print("=" * 90)
out = get_cap_details('output/funnel_5stage_descriptor_v5.pptx')
for c in out:
    print(f"  Stage {c['stage']} {c['name']:20s}  child={c['child_cx']:,}x{c['child_cy']:,}"
          f"  rendered={c['rendered_cx']:,.0f}x{c['rendered_cy']:,.0f}"
          f"  sy={c['sy']:.4f}")
    print(f"    path={c['pw']}x{c['ph']}  y_fill={c['y_fill']:.3f}  x_fill={c['x_fill']:.3f}"
          f"  top_pad={c['top_pad_frac']:.3f} ({c['top_pad_emu']:,.0f} EMU)"
          f"  bot_pad={c['bot_pad_frac']:.3f} ({c['bot_pad_emu']:,.0f} EMU)")

# Key comparison
print(f"\n{'=' * 90}")
print("KEY: CAP PADDING IN ABSOLUTE EMU (what creates visible gaps)")
print("=" * 90)
print(f"{'File':<10} {'Stage':<8} {'Name':<22} {'Top pad EMU':>12} {'Bot pad EMU':>12} {'Rendered cy':>12} {'sy':>8}")
for label, caps in [("SOURCE", src), ("OUTPUT", out)]:
    for c in caps:
        print(f"{label:<10} {c['stage']:<8} {c['name']:<22} {c['top_pad_emu']:>12,.0f} {c['bot_pad_emu']:>12,.0f} {c['rendered_cy']:>12,.0f} {c['sy']:>8.4f}")
