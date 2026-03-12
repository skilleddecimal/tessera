#!/usr/bin/env python3
"""Generate SVG visualization of source infographic contours."""

from pptx import Presentation
from lxml import etree

NS = {
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'
}

def extract_stages(pptx_path):
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    stages = []

    for shape in slide.shapes:
        if hasattr(shape, 'shapes') and 'Full Infographic' in shape.name:
            for child in shape.shapes:
                if 'Stage' in child.name and 'Shape' in child.name:
                    xml = child._element
                    grp_sp_pr = xml.find('p:grpSpPr', NS)
                    xfrm = grp_sp_pr.find('a:xfrm', NS)
                    off = xfrm.find('a:off', NS)
                    ext = xfrm.find('a:ext', NS)

                    stage_x = int(off.get('x'))
                    stage_y = int(off.get('y'))
                    stage_w = int(ext.get('cx'))
                    stage_h = int(ext.get('cy'))
                    stage_center = stage_x + stage_w // 2

                    for sp in xml.findall('.//p:sp', NS):
                        sp_pr = sp.find('p:spPr', NS)
                        if sp_pr is None:
                            continue

                        sp_xfrm = sp_pr.find('a:xfrm', NS)
                        if sp_xfrm is None:
                            continue
                        sp_ext = sp_xfrm.find('a:ext', NS)
                        shape_w = int(sp_ext.get('cx')) if sp_ext is not None else 0

                        path = sp_pr.find('.//a:path', NS)
                        if path is None:
                            continue

                        path_w = int(path.get('w', '1000'))
                        pts = path.findall('.//a:pt', NS)
                        if len(pts) < 4:
                            continue

                        points = [(int(pt.get('x')), int(pt.get('y'))) for pt in pts]
                        min_y = min(p[1] for p in points)
                        max_y = max(p[1] for p in points)

                        top_pts = [p for p in points if p[1] == min_y]
                        bot_pts = [p for p in points if p[1] == max_y]

                        if top_pts and bot_pts:
                            scale = shape_w / path_w if path_w else 1
                            path_center = path_w // 2

                            top_left = min(p[0] for p in top_pts)
                            top_right = max(p[0] for p in top_pts)
                            bot_left = min(p[0] for p in bot_pts)
                            bot_right = max(p[0] for p in bot_pts)

                            tl_emu = stage_center - int((path_center - top_left) * scale)
                            tr_emu = stage_center + int((top_right - path_center) * scale)
                            bl_emu = stage_center - int((path_center - bot_left) * scale)
                            br_emu = stage_center + int((bot_right - path_center) * scale)

                            stages.append({
                                'name': child.name,
                                'y_top': stage_y,
                                'y_bottom': stage_y + stage_h,
                                'top_left': tl_emu,
                                'top_right': tr_emu,
                                'bot_left': bl_emu,
                                'bot_right': br_emu
                            })
                            break

    stages.sort(key=lambda s: s['y_top'])
    return stages


def generate_svg(stages, output_path):
    # Calculate bounds
    min_x = min(min(s['top_left'], s['bot_left']) for s in stages)
    max_x = max(max(s['top_right'], s['bot_right']) for s in stages)
    min_y = min(s['y_top'] for s in stages)
    max_y = max(s['y_bottom'] for s in stages)

    padding = 300000
    min_x -= padding
    max_x += padding
    min_y -= padding
    max_y += padding

    width_emu = max_x - min_x
    height_emu = max_y - min_y

    svg_width = 800
    scale = svg_width / width_emu
    svg_height = int(height_emu * scale)

    def to_x(emu):
        return (emu - min_x) * scale

    def to_y(emu):
        return (emu - min_y) * scale

    colors = ['#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4']

    svg_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_width}" height="{svg_height}">',
        '  <rect width="100%" height="100%" fill="#1a1a2e"/>',
        f'  <text x="{svg_width//2}" y="35" fill="white" font-family="Arial" font-size="18" text-anchor="middle" font-weight="bold">Source Infographic Contours</text>',
        f'  <text x="{svg_width//2}" y="55" fill="#888" font-family="Arial" font-size="12" text-anchor="middle">(as detected by the tool)</text>',
    ]

    # Draw envelope
    env_x, env_y = 3930650, 1821734
    env_w, env_h = 4327525, 4152900
    svg_lines.append(f'  <rect x="{to_x(env_x):.1f}" y="{to_y(env_y):.1f}" width="{env_w*scale:.1f}" height="{env_h*scale:.1f}" fill="none" stroke="white" stroke-width="2" stroke-dasharray="8,4"/>')
    svg_lines.append(f'  <text x="{to_x(env_x)+5}" y="{to_y(env_y)-8}" fill="white" font-family="Arial" font-size="11">Envelope Boundary</text>')

    # Draw stages
    for i, s in enumerate(stages):
        x1, x2 = to_x(s['top_left']), to_x(s['top_right'])
        x3, x4 = to_x(s['bot_right']), to_x(s['bot_left'])
        y1, y2 = to_y(s['y_top']), to_y(s['y_bottom'])

        points = f"{x1:.1f},{y1:.1f} {x2:.1f},{y1:.1f} {x3:.1f},{y2:.1f} {x4:.1f},{y2:.1f}"
        svg_lines.append(f'  <polygon points="{points}" fill="{colors[i]}" fill-opacity="0.5" stroke="{colors[i]}" stroke-width="3"/>')

        cx = (x1 + x2 + x3 + x4) / 4
        cy = (y1 + y2) / 2
        svg_lines.append(f'  <text x="{cx:.1f}" y="{cy:.1f}" fill="white" font-family="Arial" font-size="16" text-anchor="middle" dominant-baseline="middle" font-weight="bold">Stage {i+1}</text>')

        # Add width labels
        top_w = s['top_right'] - s['top_left']
        bot_w = s['bot_right'] - s['bot_left']
        svg_lines.append(f'  <text x="{(x1+x2)/2:.1f}" y="{y1-5:.1f}" fill="{colors[i]}" font-family="Arial" font-size="9" text-anchor="middle">top: {top_w:,}</text>')
        svg_lines.append(f'  <text x="{(x3+x4)/2:.1f}" y="{y2+12:.1f}" fill="{colors[i]}" font-family="Arial" font-size="9" text-anchor="middle">bot: {bot_w:,}</text>')

    # Dimension lines
    top_y_svg = to_y(stages[0]['y_top']) - 30
    svg_lines.append(f'  <line x1="{to_x(stages[0]["top_left"]):.1f}" y1="{top_y_svg}" x2="{to_x(stages[0]["top_right"]):.1f}" y2="{top_y_svg}" stroke="#FFD700" stroke-width="2"/>')
    svg_lines.append(f'  <text x="{(to_x(stages[0]["top_left"])+to_x(stages[0]["top_right"]))/2:.1f}" y="{top_y_svg-8}" fill="#FFD700" font-family="Arial" font-size="12" text-anchor="middle">First Width: 4,327,524 EMU</text>')

    bot_y_svg = to_y(stages[-1]['y_bottom']) + 40
    svg_lines.append(f'  <line x1="{to_x(stages[-1]["bot_left"]):.1f}" y1="{bot_y_svg}" x2="{to_x(stages[-1]["bot_right"]):.1f}" y2="{bot_y_svg}" stroke="#FFD700" stroke-width="2"/>')
    svg_lines.append(f'  <text x="{(to_x(stages[-1]["bot_left"])+to_x(stages[-1]["bot_right"]))/2:.1f}" y="{bot_y_svg+15}" fill="#FFD700" font-family="Arial" font-size="12" text-anchor="middle">Last Width: 2,396,681 EMU</text>')

    # Legend
    legend_y = svg_height - 100
    svg_lines.append(f'  <text x="20" y="{legend_y}" fill="white" font-family="Arial" font-size="12" font-weight="bold">Legend:</text>')
    for i, color in enumerate(colors):
        svg_lines.append(f'  <rect x="20" y="{legend_y + 15 + i*20}" width="15" height="15" fill="{color}"/>')
        svg_lines.append(f'  <text x="42" y="{legend_y + 27 + i*20}" fill="white" font-family="Arial" font-size="11">Stage {i+1}</text>')

    # Note
    svg_lines.append(f'  <text x="{svg_width-20}" y="{svg_height-15}" fill="#666" font-family="Arial" font-size="10" text-anchor="end">Overlapping regions show vertical overlap between stages</text>')

    svg_lines.append('</svg>')

    with open(output_path, 'w') as f:
        f.write('\n'.join(svg_lines))

    return '\n'.join(svg_lines)


if __name__ == '__main__':
    stages = extract_stages('data/uploadfunnel.pptx')
    svg = generate_svg(stages, 'output/source_contours.svg')
    print('SVG saved to output/source_contours.svg')
    print()
    print(svg)
