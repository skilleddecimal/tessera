#!/usr/bin/env python3
"""Diagnose why _get_shell_bottom_width() returns None for some stages."""
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def diagnose(fname):
    print(f"\n{'='*80}")
    print(f"  {fname}")
    print(f"{'='*80}")
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    # Find the main funnel group (parent with nested grpSp children)
    parent = None
    for top_el in sp_tree:
        if top_el.tag.split('}')[-1] == 'grpSp':
            sgs = top_el.findall('{%s}grpSp' % NS_P)
            if len(sgs) >= 2:
                parent = top_el
                break
    if not parent:
        print("  No parent group found!")
        return

    p_xfrm = parent.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
    pcx = int(p_xfrm.find('{%s}ext' % NS_A).get('cx'))

    stage_groups = parent.findall('{%s}grpSp' % NS_P)
    print(f"  Found {len(stage_groups)} stage groups")

    for si, sg in enumerate(stage_groups):
        xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if xfrm is None:
            print(f"\n  Stage {si+1}: NO xfrm")
            continue

        ext = xfrm.find('{%s}ext' % NS_A)
        ch_ext = xfrm.find('{%s}chExt' % NS_A)
        grp_cx = int(ext.get('cx')) if ext is not None else 0
        grp_cy = int(ext.get('cy')) if ext is not None else 0
        ch_cx = int(ch_ext.get('cx')) if ch_ext is not None else 0
        ch_cy = int(ch_ext.get('cy')) if ch_ext is not None else 0

        print(f"\n  Stage {si+1}: grp ext=({grp_cx}, {grp_cy}) chExt=({ch_cx}, {ch_cy})")

        shapes = sg.findall('{%s}sp' % NS_P)
        print(f"    {len(shapes)} shapes in this group")

        for child in shapes:
            sp_pr = child.find('{%s}spPr' % NS_P)
            if sp_pr is None: continue
            child_xfrm = sp_pr.find('{%s}xfrm' % NS_A)
            if child_xfrm is None: continue
            child_ext = child_xfrm.find('{%s}ext' % NS_A)
            if child_ext is None: continue

            c_cx = int(child_ext.get('cx', 0))
            c_cy = int(child_ext.get('cy', 0))

            nv = child.find('{%s}nvSpPr/{%s}cNvPr' % (NS_P, NS_P))
            name = nv.get('name', '') if nv is not None else ''

            # Classify: shell if width >= 95% of group child extent
            is_shell = c_cx >= ch_cx * 0.95
            role = 'SHELL' if is_shell else 'cap'

            # Check for custom geometry
            cust_geom = sp_pr.find('{%s}custGeom' % NS_A)
            has_geom = cust_geom is not None

            bottom_width = None
            bottom_pts_count = 0
            path_info = ""

            if has_geom:
                for path_el in cust_geom.findall('.//{%s}path' % NS_A):
                    pw = int(path_el.get('w', 0))
                    ph = int(path_el.get('h', 0))
                    path_info = f"path({pw}x{ph})"

                    if pw == 0 or ph == 0: continue

                    # Check ALL vertices and their Y positions
                    all_pts = []
                    for cmd in path_el:
                        for pt in cmd.findall('{%s}pt' % NS_A):
                            px = int(pt.get('x', 0))
                            py = int(pt.get('y', 0))
                            all_pts.append((px, py))

                    if all_pts:
                        max_y = max(p[1] for p in all_pts)
                        min_y = min(p[1] for p in all_pts)

                        # Bottom points at various thresholds
                        for threshold in [0.85, 0.75, 0.60]:
                            bottom_xs = [p[0] for p in all_pts if p[1] > ph * threshold]
                            if len(bottom_xs) >= 2:
                                bw = max(bottom_xs) - min(bottom_xs)
                                rendered_bw = round(c_cx * bw / pw) if pw > 0 else 0
                                if threshold == 0.85:
                                    bottom_width = rendered_bw
                                    bottom_pts_count = len(bottom_xs)
                                if threshold == 0.85 or (threshold != 0.85 and bottom_pts_count < 2):
                                    pass  # Just collect info

                        # Show Y distribution
                        y_vals = sorted(set(p[1] for p in all_pts))
                        y_pcts = [f"{y/ph*100:.0f}%" for y in y_vals] if ph > 0 else []

                        bottom_85 = [p for p in all_pts if p[1] > ph * 0.85]
                        bottom_75 = [p for p in all_pts if p[1] > ph * 0.75]

                        print(f"    [{role:5s}] {name:20s} cx={c_cx:>10,} cy={c_cy:>8,} "
                              f"geom={path_info} pts={len(all_pts)} "
                              f"y_range=[{min_y}..{max_y}] "
                              f"bottom85={len(bottom_85)}pts bottom75={len(bottom_75)}pts "
                              f"bottom_cx={bottom_width}")
                    else:
                        print(f"    [{role:5s}] {name:20s} cx={c_cx:>10,} cy={c_cy:>8,} "
                              f"geom={path_info} NO POINTS")
            else:
                print(f"    [{role:5s}] {name:20s} cx={c_cx:>10,} cy={c_cy:>8,} NO custGeom")


import glob
for f in sorted(glob.glob('output/funnel_*stage_seam.pptx')):
    diagnose(f)
