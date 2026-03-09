#!/usr/bin/env python3
"""Render source and output PPTX funnels as SVGs for visual comparison."""
import sys
from pptx import Presentation
from lxml import etree

NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NS_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

# Color palette for stages
STAGE_COLORS = [
    '#FF6B35',  # orange
    '#7B2D8E',  # purple
    '#2196F3',  # blue
    '#4CAF50',  # green
    '#F44336',  # red
    '#FF9800',  # amber
    '#009688',  # teal
]

CAP_COLORS = [
    '#FF8A65',  # light orange
    '#AB47BC',  # light purple
    '#64B5F6',  # light blue
    '#81C784',  # light green
    '#EF5350',  # light red
    '#FFB74D',  # light amber
    '#4DB6AC',  # light teal
]


def extract_funnel_shapes(fname):
    """Extract all shapes with their slide-space coordinates."""
    prs = Presentation(fname)
    slide = prs.slides[0]
    sp_tree = slide._element.find('{%s}cSld/{%s}spTree' % (NS_P, NS_P))

    parent = None
    for top_el in sp_tree:
        if top_el.tag.split('}')[-1] != 'grpSp':
            continue
        sgs = top_el.findall('{%s}grpSp' % NS_P)
        if len(sgs) >= 2:
            parent = top_el
            break
    if parent is None:
        return []

    # Parent transform
    p_xfrm = parent.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
    p_off = p_xfrm.find('{%s}off' % NS_A)
    p_ext = p_xfrm.find('{%s}ext' % NS_A)
    p_choff = p_xfrm.find('{%s}chOff' % NS_A)
    p_chext = p_xfrm.find('{%s}chExt' % NS_A)
    p_ox, p_oy = int(p_off.get('x')), int(p_off.get('y'))
    p_cx, p_cy = int(p_ext.get('cx')), int(p_ext.get('cy'))
    p_ch_ox, p_ch_oy = int(p_choff.get('x')), int(p_choff.get('y'))
    p_ch_cx, p_ch_cy = int(p_chext.get('cx')), int(p_chext.get('cy'))
    p_sx = p_cx / p_ch_cx if p_ch_cx else 1
    p_sy = p_cy / p_ch_cy if p_ch_cy else 1

    stages = []
    for si, sg in enumerate(parent.findall('{%s}grpSp' % NS_P)):
        xfrm = sg.find('{%s}grpSpPr/{%s}xfrm' % (NS_P, NS_A))
        if xfrm is None:
            continue
        off = xfrm.find('{%s}off' % NS_A)
        ext = xfrm.find('{%s}ext' % NS_A)
        choff = xfrm.find('{%s}chOff' % NS_A)
        chext = xfrm.find('{%s}chExt' % NS_A)
        g_ox, g_oy = int(off.get('x')), int(off.get('y'))
        g_cx, g_cy = int(ext.get('cx')), int(ext.get('cy'))
        g_ch_ox, g_ch_oy = int(choff.get('x')), int(choff.get('y'))
        g_ch_cx, g_ch_cy = int(chext.get('cx')), int(chext.get('cy'))
        g_sx = g_cx / g_ch_cx if g_ch_cx else 1
        g_sy = g_cy / g_ch_cy if g_ch_cy else 1

        children = []
        for child in sg.findall('{%s}sp' % NS_P):
            sp_pr = child.find('{%s}spPr' % NS_P)
            if sp_pr is None:
                continue
            c_xfrm = sp_pr.find('{%s}xfrm' % NS_A)
            if c_xfrm is None:
                continue
            c_off = c_xfrm.find('{%s}off' % NS_A)
            c_ext = c_xfrm.find('{%s}ext' % NS_A)
            if c_off is None or c_ext is None:
                continue

            cx_val = int(c_off.get('x'))
            cy_val = int(c_off.get('y'))
            ccx = int(c_ext.get('cx'))
            ccy = int(c_ext.get('cy'))

            # child space -> group output space
            grp_x = g_ox + (cx_val - g_ch_ox) * g_sx
            grp_y = g_oy + (cy_val - g_ch_oy) * g_sy
            grp_cx = ccx * g_sx
            grp_cy = ccy * g_sy

            # group output space -> slide space
            slide_x = p_ox + (grp_x - p_ch_ox) * p_sx
            slide_y = p_oy + (grp_y - p_ch_oy) * p_sy
            slide_cx = grp_cx * p_sx
            slide_cy = grp_cy * p_sy

            is_shell = ccx >= g_ch_cx * 0.95

            # Get freeform path if exists
            cust_geom = sp_pr.find('{%s}custGeom' % NS_A)
            path_data = None
            if cust_geom is not None:
                for path_el in cust_geom.findall('.//{%s}path' % NS_A):
                    pw = int(path_el.get('w', 0))
                    ph = int(path_el.get('h', 0))
                    if pw == 0 or ph == 0:
                        continue
                    # Build SVG path
                    svg_cmds = []
                    for cmd in path_el:
                        tag = cmd.tag.split('}')[-1]
                        if tag == 'moveTo':
                            pt = cmd.find('{%s}pt' % NS_A)
                            if pt is not None:
                                px = float(pt.get('x', 0)) / pw * slide_cx + slide_x
                                py = float(pt.get('y', 0)) / ph * slide_cy + slide_y
                                svg_cmds.append(f'M {px:.1f} {py:.1f}')
                        elif tag == 'lnTo':
                            pt = cmd.find('{%s}pt' % NS_A)
                            if pt is not None:
                                px = float(pt.get('x', 0)) / pw * slide_cx + slide_x
                                py = float(pt.get('y', 0)) / ph * slide_cy + slide_y
                                svg_cmds.append(f'L {px:.1f} {py:.1f}')
                        elif tag == 'cubicBezTo':
                            pts = cmd.findall('{%s}pt' % NS_A)
                            if len(pts) == 3:
                                coords = []
                                for pt in pts:
                                    px = float(pt.get('x', 0)) / pw * slide_cx + slide_x
                                    py = float(pt.get('y', 0)) / ph * slide_cy + slide_y
                                    coords.append(f'{px:.1f} {py:.1f}')
                                svg_cmds.append(f'C {" ".join(coords)}')
                        elif tag == 'close':
                            svg_cmds.append('Z')
                    if svg_cmds:
                        path_data = ' '.join(svg_cmds)

            nv = child.find('{%s}nvSpPr/{%s}cNvPr' % (NS_P, NS_P))
            name = nv.get('name', '') if nv is not None else ''

            # Get fill color
            fill_color = None
            solid_fill = sp_pr.find('{%s}solidFill' % NS_A)
            if solid_fill is not None:
                srgb = solid_fill.find('{%s}srgbClr' % NS_A)
                if srgb is not None:
                    fill_color = '#' + srgb.get('val', '000000')

            children.append({
                'name': name,
                'role': 'shell' if is_shell else 'cap',
                'x': slide_x, 'y': slide_y,
                'cx': slide_cx, 'cy': slide_cy,
                'path': path_data,
                'fill': fill_color,
            })

        stages.append(children)
    return stages


def render_svg(stages, title, offset_x=0, scale=0.001):
    """Render stages as SVG elements."""
    elements = []
    elements.append(f'<text x="{offset_x + 200}" y="30" font-size="16" font-weight="bold">{title} ({len(stages)} stages)</text>')

    for si, children in enumerate(stages):
        color = STAGE_COLORS[si % len(STAGE_COLORS)]
        cap_color = CAP_COLORS[si % len(CAP_COLORS)]

        for child in children:
            x = child['x'] * scale + offset_x
            y = child['y'] * scale + 40
            w = child['cx'] * scale
            h = child['cy'] * scale
            fill = color if child['role'] == 'shell' else cap_color
            opacity = 0.7 if child['role'] == 'shell' else 0.5

            if child['path']:
                # Transform path to SVG coordinates
                path_data = child['path']
                # Scale and offset
                # Re-extract from raw path using scale
                cust_path = child['path']
                # The path was already computed in slide space, just scale
                parts = cust_path.split()
                new_parts = []
                i = 0
                while i < len(parts):
                    token = parts[i]
                    if token in ('M', 'L'):
                        px = float(parts[i+1]) * scale + offset_x
                        py = float(parts[i+2]) * scale + 40
                        new_parts.append(f'{token} {px:.2f} {py:.2f}')
                        i += 3
                    elif token == 'C':
                        coords = []
                        for j in range(3):
                            px = float(parts[i+1+j*2]) * scale + offset_x
                            py = float(parts[i+2+j*2]) * scale + 40
                            coords.append(f'{px:.2f} {py:.2f}')
                        new_parts.append(f'C {" ".join(coords)}')
                        i += 7
                    elif token == 'Z':
                        new_parts.append('Z')
                        i += 1
                    else:
                        i += 1
                scaled_path = ' '.join(new_parts)
                elements.append(f'<path d="{scaled_path}" fill="{fill}" opacity="{opacity}" stroke="black" stroke-width="0.3"/>')
            else:
                elements.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}" opacity="{opacity}" stroke="black" stroke-width="0.3"/>')

    return elements


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else 'data/uploadfunnel.pptx'
    output = sys.argv[2] if len(sys.argv) > 2 else 'output/funnel_5stage_descriptor_v6.pptx'
    svg_out = sys.argv[3] if len(sys.argv) > 3 else 'output/comparison.svg'

    src_stages = extract_funnel_shapes(source)
    out_stages = extract_funnel_shapes(output)

    scale = 0.00075  # EMU to SVG pixels
    svg_width = 12192000 * scale * 2 + 100
    svg_height = 6858000 * scale + 80

    elements = []
    elements.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_width:.0f}" height="{svg_height:.0f}">')
    elements.append(f'<rect width="100%" height="100%" fill="white"/>')

    # Source on left
    elements.extend(render_svg(src_stages, f'SOURCE ({source})', offset_x=0, scale=scale))

    # Output on right
    right_offset = 12192000 * scale + 50
    elements.extend(render_svg(out_stages, f'OUTPUT ({output})', offset_x=right_offset, scale=scale))

    # Divider
    elements.append(f'<line x1="{right_offset - 25}" y1="0" x2="{right_offset - 25}" y2="{svg_height}" stroke="gray" stroke-width="1" stroke-dasharray="5,5"/>')

    elements.append('</svg>')

    with open(svg_out, 'w') as f:
        f.write('\n'.join(elements))
    print(f'SVG written to {svg_out}')


if __name__ == '__main__':
    main()
