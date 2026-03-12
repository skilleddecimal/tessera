#!/usr/bin/env python3
"""Render source and output funnel geometry as side-by-side SVG for visual debugging."""

from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'

EMU_TO_PX = 1 / 9525  # 1 EMU = 1/9525 px


def get_group_transform(grp):
    grp_pr = grp.find('{%s}grpSpPr' % NS_P)
    if grp_pr is None:
        return None
    xfrm = grp_pr.find('{%s}xfrm' % NS_A)
    if xfrm is None:
        return None
    off = xfrm.find('{%s}off' % NS_A)
    ext = xfrm.find('{%s}ext' % NS_A)
    ch_off = xfrm.find('{%s}chOff' % NS_A)
    ch_ext = xfrm.find('{%s}chExt' % NS_A)
    if off is None or ext is None or ch_off is None or ch_ext is None:
        return None
    return {
        'ox': int(off.get('x', 0)), 'oy': int(off.get('y', 0)),
        'cx': int(ext.get('cx', 0)), 'cy': int(ext.get('cy', 0)),
        'ch_ox': int(ch_off.get('x', 0)), 'ch_oy': int(ch_off.get('y', 0)),
        'ch_cx': int(ch_ext.get('cx', 0)), 'ch_cy': int(ch_ext.get('cy', 0)),
    }


def path_to_svg_d(path_el, child_off_x, child_off_y, child_cx, child_cy, grp_t):
    """Convert OOXML path to SVG path d string with proper coordinate transforms."""
    pw = int(path_el.get('w', 1000))
    ph = int(path_el.get('h', 1000))

    if pw == 0 or ph == 0 or grp_t['ch_cx'] == 0 or grp_t['ch_cy'] == 0:
        return ''

    # Scale: path coords -> child EMU -> group child coords -> slide EMU -> px
    sx = (child_cx / pw) * (grp_t['cx'] / grp_t['ch_cx']) * EMU_TO_PX
    sy = (child_cy / ph) * (grp_t['cy'] / grp_t['ch_cy']) * EMU_TO_PX

    # Offset
    ox = ((child_off_x - grp_t['ch_ox']) * (grp_t['cx'] / grp_t['ch_cx']) + grp_t['ox']) * EMU_TO_PX
    oy = ((child_off_y - grp_t['ch_oy']) * (grp_t['cy'] / grp_t['ch_cy']) + grp_t['oy']) * EMU_TO_PX

    d_parts = []
    for cmd in path_el:
        tag = cmd.tag.split('}')[-1] if '}' in cmd.tag else cmd.tag
        pts = cmd.findall('{%s}pt' % NS_A)

        if tag == 'moveTo' and pts:
            x = int(pts[0].get('x', 0)) * sx + ox
            y = int(pts[0].get('y', 0)) * sy + oy
            d_parts.append(f'M {x:.2f} {y:.2f}')
        elif tag == 'lnTo' and pts:
            x = int(pts[0].get('x', 0)) * sx + ox
            y = int(pts[0].get('y', 0)) * sy + oy
            d_parts.append(f'L {x:.2f} {y:.2f}')
        elif tag == 'cubicBezTo' and len(pts) >= 3:
            coords = []
            for pt in pts[:3]:
                x = int(pt.get('x', 0)) * sx + ox
                y = int(pt.get('y', 0)) * sy + oy
                coords.append(f'{x:.2f} {y:.2f}')
            d_parts.append(f'C {" ".join(coords)}')
        elif tag == 'quadBezTo' and len(pts) >= 2:
            coords = []
            for pt in pts[:2]:
                x = int(pt.get('x', 0)) * sx + ox
                y = int(pt.get('y', 0)) * sy + oy
                coords.append(f'{x:.2f} {y:.2f}')
            d_parts.append(f'Q {" ".join(coords)}')
        elif tag == 'close':
            d_parts.append('Z')

    return ' '.join(d_parts)


def render_file(fname, colors):
    """Extract all funnel stage paths from a PPTX file."""
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    svg_paths = []
    bboxes = []

    # Check for nested group structure (source has parent group > sub-groups)
    all_groups = []

    for top_el in sp_tree:
        tag = top_el.tag.split('}')[-1]
        if tag == 'grpSp':
            t = get_group_transform(top_el)
            if t is None:
                continue
            sub_groups = top_el.findall('{%s}grpSp' % NS_P)
            children = top_el.findall('{%s}sp' % NS_P)

            if sub_groups:
                # Nested: parent group contains sub-groups (source funnel)
                for sg in sub_groups:
                    sg_t = get_group_transform(sg)
                    if sg_t is None:
                        continue
                    sg_children = sg.findall('{%s}sp' % NS_P)
                    sg_paths = sg.findall('.//{%s}path' % NS_A)
                    if len(sg_children) >= 2 and len(sg_paths) >= 2:
                        # Apply parent transform to sub-group
                        # Sub-group coords are in parent's child space
                        combined_t = {
                            'ox': int(((sg_t['ox'] - t['ch_ox']) * (t['cx'] / t['ch_cx'])) + t['ox']),
                            'oy': int(((sg_t['oy'] - t['ch_oy']) * (t['cy'] / t['ch_cy'])) + t['oy']),
                            'cx': int(sg_t['cx'] * (t['cx'] / t['ch_cx'])),
                            'cy': int(sg_t['cy'] * (t['cy'] / t['ch_cy'])),
                            'ch_ox': sg_t['ch_ox'],
                            'ch_oy': sg_t['ch_oy'],
                            'ch_cx': sg_t['ch_cx'],
                            'ch_cy': sg_t['ch_cy'],
                        }
                        all_groups.append((sg, combined_t))
            else:
                all_paths = top_el.findall('.//{%s}path' % NS_A)
                if len(children) >= 2 and len(all_paths) >= 2:
                    all_groups.append((top_el, t))

    for grp, t in all_groups:
        stage_idx = len(bboxes)
        color = colors[stage_idx % len(colors)]

        bx = t['ox'] * EMU_TO_PX
        by = t['oy'] * EMU_TO_PX
        bw = t['cx'] * EMU_TO_PX
        bh = t['cy'] * EMU_TO_PX
        bboxes.append((bx, by, bw, bh, color, f'Stage {stage_idx+1}'))

        children = grp.findall('{%s}sp' % NS_P)
        for ci, child in enumerate(children):
            sp_pr = child.find('{%s}spPr' % NS_P)
            if sp_pr is None:
                continue
            child_xfrm = sp_pr.find('{%s}xfrm' % NS_A)
            if child_xfrm is None:
                continue
            child_off = child_xfrm.find('{%s}off' % NS_A)
            child_ext = child_xfrm.find('{%s}ext' % NS_A)
            if child_off is None or child_ext is None:
                continue

            c_ox = int(child_off.get('x', 0))
            c_oy = int(child_off.get('y', 0))
            c_cx = int(child_ext.get('cx', 0))
            c_cy = int(child_ext.get('cy', 0))

            for path_el in sp_pr.findall('.//{%s}path' % NS_A):
                d = path_to_svg_d(path_el, c_ox, c_oy, c_cx, c_cy, t)
                if d:
                    svg_paths.append((d, color, f'S{stage_idx+1}C{ci}'))

    return svg_paths, bboxes


def main():
    colors_source = ['#2196F3', '#42A5F5', '#1E88E5', '#1565C0']
    colors_output = ['#E91E63', '#F06292', '#EC407A', '#D81B60', '#AD1457']

    src_paths, src_boxes = render_file('data/uploadfunnel.pptx', colors_source)
    out_paths, out_boxes = render_file('output/funnel_4stage_roundtrip.pptx', colors_output)

    slide_w = 12192000 * EMU_TO_PX
    slide_h = 6858000 * EMU_TO_PX
    margin = 20
    total_w = slide_w * 2 + margin * 3
    total_h = slide_h + margin * 4

    svg_lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {total_h:.0f}" width="{total_w*1.5:.0f}" height="{total_h*1.5:.0f}">',
        '  <style>',
        '    text { font-family: Arial, sans-serif; font-size: 12px; fill: #333; }',
        '    .title { font-size: 16px; font-weight: bold; }',
        '    .label { font-size: 9px; fill: #666; }',
        '  </style>',
        '',
        '  <!-- Background -->',
        f'  <rect x="{margin}" y="{margin*2}" width="{slide_w:.0f}" height="{slide_h:.0f}" fill="#fafafa" stroke="#ddd" rx="2"/>',
        f'  <rect x="{slide_w + margin*2}" y="{margin*2}" width="{slide_w:.0f}" height="{slide_h:.0f}" fill="#fafafa" stroke="#ddd" rx="2"/>',
        '',
        f'  <text x="{margin + slide_w/2:.0f}" y="{margin*1.5}" text-anchor="middle" class="title">SOURCE (4 stages)</text>',
        f'  <text x="{slide_w + margin*2 + slide_w/2:.0f}" y="{margin*1.5}" text-anchor="middle" class="title">OUTPUT roundtrip (4 stages)</text>',
        '',
        '  <!-- Source -->',
        f'  <g transform="translate({margin}, {margin*2})">',
    ]

    for d, color, label in src_paths:
        svg_lines.append(f'    <path d="{d}" fill="{color}" fill-opacity="0.35" stroke="{color}" stroke-width="0.8" stroke-opacity="0.7"/>')

    for bx, by, bw, bh, color, label in src_boxes:
        svg_lines.append(f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="none" stroke="{color}" stroke-width="1.2" stroke-dasharray="6,3"/>')
        svg_lines.append(f'    <text x="{bx+2:.1f}" y="{by+12:.1f}" class="label" fill="{color}">{label} ({int(bw*9525):,})</text>')

    svg_lines.append('  </g>')
    svg_lines.append('')
    svg_lines.append('  <!-- Output -->')
    svg_lines.append(f'  <g transform="translate({slide_w + margin*2}, {margin*2})">')

    for d, color, label in out_paths:
        svg_lines.append(f'    <path d="{d}" fill="{color}" fill-opacity="0.35" stroke="{color}" stroke-width="0.8" stroke-opacity="0.7"/>')

    for bx, by, bw, bh, color, label in out_boxes:
        svg_lines.append(f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="none" stroke="{color}" stroke-width="1.2" stroke-dasharray="6,3"/>')
        svg_lines.append(f'    <text x="{bx+2:.1f}" y="{by+12:.1f}" class="label" fill="{color}">{label} ({int(bw*9525):,})</text>')

    svg_lines.append('  </g>')
    svg_lines.append('</svg>')

    svg = '\n'.join(svg_lines)
    with open('output/funnel_descriptor_vs_source.svg', 'w', encoding='utf-8') as f:
        f.write(svg)

    print(f'SVG written to output/funnel_debug.svg')
    print(f'Source: {len(src_paths)} paths in {len(src_boxes)} stages')
    print(f'Output: {len(out_paths)} paths in {len(out_boxes)} stages')


if __name__ == '__main__':
    main()
