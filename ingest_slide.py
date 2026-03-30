"""Full pipeline: detect + vision (gated) + DB + feedback + SVG with detailed readout."""

import sys
import zipfile
import os
import json
from lxml import etree

from detect import detect_slide
from detect.report import render_svg, text_report
from detect.vision import validate_with_vision, vision_report
from detect.types import EnrichedDetectionResult
from detect.db import (get_db, store_detection, db_summary,
                       load_slide_summary, load_elements, load_stages,
                       load_vision_hints)
from detect.gating import VisionGate, record_detection_outcome
from detect.feedback import log_disagreements


def ingest(pptx_path: str, db_path: str = 'infographai.db',
           out_dir: str = r'D:\Infotrain\Upload\detection_output',
           force_vision: bool = False):
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(pptx_path))[0]

    # --- Parse slide ---
    with zipfile.ZipFile(pptx_path) as z:
        slide_xml = z.read('ppt/slides/slide1.xml')
        tree = etree.fromstring(slide_xml)
        prs_xml = z.read('ppt/presentation.xml')
        prs_tree = etree.fromstring(prs_xml)

    ns = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}
    sp_tree = tree.find('.//p:cSld/p:spTree', ns)
    sld_sz = prs_tree.find(
        './/{http://schemas.openxmlformats.org/presentationml/2006/main}sldSz')
    slide_w = int(sld_sz.get('cx', 12192000))
    slide_h = int(sld_sz.get('cy', 6858000))

    scale = 1300.0 / slide_w

    # ====================================================================
    # SECTION 1: RULES ENGINE
    # ====================================================================
    print('=' * 70)
    print('  SECTION 1: RULES ENGINE OUTPUT')
    print('=' * 70)
    result = detect_slide(sp_tree, slide_w, slide_h)
    print(text_report(result, slide_w, slide_h))

    print('Stage elements (SVG coords):')
    for i, stage_els in enumerate(result.stages):
        for el in stage_els:
            x, y = int(el.bbox.x * scale), int(el.bbox.y * scale)
            w, h = int(el.bbox.cx * scale), int(el.bbox.cy * scale)
            geom = el.metadata.get('preset_geom', 'custom')
            name = el.metadata.get('name', '')
            fill = el.metadata.get('fill_type', '?')
            print(f'  S{i+1}: {el.tag}({geom}) "{name}" '
                  f'fill={fill} at ({x},{y}) size ({w},{h})')

    print()
    print('Companion elements:')
    for comp in result.companions:
        el = comp.element
        x, y = int(el.bbox.x * scale), int(el.bbox.y * scale)
        w, h = int(el.bbox.cx * scale), int(el.bbox.cy * scale)
        geom = el.metadata.get('preset_geom', 'custom')
        name = el.metadata.get('name', '')
        print(f'  C->S{comp.anchor_stage+1}: {el.tag}({geom}) "{name}" '
              f'at ({x},{y}) size ({w},{h}) '
              f'offset=({comp.offset_x:.2f},{comp.offset_y:.2f})')

    print()
    print(f'Fixed elements: {len(result.fixed)}')
    for el in result.fixed:
        x, y = int(el.bbox.x * scale), int(el.bbox.y * scale)
        w, h = int(el.bbox.cx * scale), int(el.bbox.cy * scale)
        geom = el.metadata.get('preset_geom', 'custom')
        name = el.metadata.get('name', '')
        fill = el.metadata.get('fill_type', '?')
        print(f'  F: {el.tag}({geom}) "{name}" '
              f'fill={fill} at ({x},{y}) size ({w},{h})')

    # ====================================================================
    # SECTION 2: VISION (with adaptive gating — Layer 3)
    # ====================================================================
    print()
    print('=' * 70)
    print('  SECTION 2: VISION ENRICHMENT')
    print('=' * 70)

    gate = VisionGate(db_path)
    vision_level = gate.decide(result) if not force_vision else 'full'
    thresholds = gate.thresholds_for(result.pattern_type)
    print(f'Vision gating: level={vision_level} '
          f'(confidence={result.confidence:.1%}, '
          f'thresholds: skip>={thresholds["high"]:.0%}, '
          f'full<{thresholds["low"]:.0%})')
    print()

    if vision_level == 'skip':
        print('SKIPPED: Rules confidence high enough — vision not needed.')
        enriched = EnrichedDetectionResult.without_vision(result)
    else:
        enriched = validate_with_vision(pptx_path, result)
        print(vision_report(enriched))

    # ====================================================================
    # SECTION 3: CONFLICTS & RESOLUTION
    # ====================================================================
    print()
    print('=' * 70)
    print('  SECTION 3: CONFLICTS & RESOLUTION')
    print('=' * 70)
    print(f'Rules confidence:    {result.confidence:.1%}')
    print(f'Adjusted confidence: {enriched.adjusted_confidence:.1%}')
    print(f'Delta:               '
          f'{enriched.adjusted_confidence - result.confidence:+.1%}')
    print()

    if enriched.agreements:
        print('AGREEMENTS (confidence boosted):')
        for a in enriched.agreements:
            print(f'  [+] {a}')
    print()

    if enriched.disagreements:
        print('DISAGREEMENTS (confidence penalized):')
        for d in enriched.disagreements:
            print(f'  [-] {d}')
    print()

    if enriched.role_changes:
        print('ROLE CORRECTIONS APPLIED:')
        for rc in enriched.role_changes:
            print(f'  {rc["element_desc"]}: '
                  f'{rc["from_role"]} -> {rc["to_role"]} '
                  f'({rc["reason"]})')
    else:
        print('ROLE CORRECTIONS: None '
              '(Option C: disagreements logged as advisory, '
              'not auto-corrected)')
    print()

    print(f'Rules stage order:  '
          f'{list(range(len(result.stages)))} (document order)')
    print(f'Vision stage order: {enriched.stage_order} (flow-corrected)')

    # ====================================================================
    # SECTION 4: DATABASE + FEEDBACK (Layers 2-3)
    # ====================================================================
    print()
    print('=' * 70)
    print('  SECTION 4: DATABASE + FEEDBACK')
    print('=' * 70)
    conn = get_db(db_path)
    slide_id = store_detection(
        conn, pptx_path, 0, slide_w, slide_h, enriched)
    print(f'Stored as slide_id={slide_id}')
    print()
    print(db_summary(conn))
    print()

    # Layer 2: Log disagreements for feedback loop
    if enriched.disagreements:
        n_logged = log_disagreements(conn, slide_id, pptx_path, enriched)
        print(f'Feedback: logged {n_logged} disagreements for future learning')
    else:
        print('Feedback: no disagreements to log')

    # Layer 3: Record detection outcome for accuracy tracking
    if vision_level != 'skip':
        record_detection_outcome(conn, enriched)
        print('Accuracy: recorded detection outcome for adaptive gating')
    print()

    # Element counts by role
    els = load_elements(conn, slide_id)
    roles = {}
    for e in els:
        roles[e['role']] = roles.get(e['role'], 0) + 1
    print(f'Elements by role: {roles}')

    # Vision hints
    hints = load_vision_hints(conn, slide_id)
    if hints:
        print('Vision hints:')
        print(f'  Hierarchy:    {hints.visual_hierarchy}')
        print(f'  Spacing:      {hints.spacing_intent}')
        print(f'  Envelope:     {hints.envelope}')
        print(f'  Min/Max:      {hints.min_stages}-{hints.max_stages}')
        print(f'  Sequential:   {hints.sequential_content}')
        print(f'  Color:        {hints.color_progression}')
        print(f'  Symmetry:     {hints.symmetry}')
        print(f'  Overlap:      {hints.overlap_intent}')
        dz = [z.get('content_type', '?') for z in hints.design_zones]
        print(f'  Design zones: {dz}')
        print(f'  Stage comp:   {len(hints.stage_composition)} stages')
        for sc in hints.stage_composition:
            comps = sc.get('components', [])
            roles_str = ', '.join(
                f'{c["role"]}({c.get("relative_position", "?")})'
                for c in comps)
            print(f'    Stage {sc["stage_n"]}: [{roles_str}]')
    else:
        print('Vision hints: none (vision was skipped)')

    # Stage membership from DB
    stages = load_stages(conn, slide_id)
    print(f'Stages in DB: {len(stages)}')
    for i, st in enumerate(stages):
        descs = [f'{e["tag"]}({e["preset_geom"]})' for e in st]
        print(f'  S{i+1}: {descs}')

    conn.close()

    # ====================================================================
    # SECTION 5: SVG
    # ====================================================================
    print()
    print('=' * 70)
    print('  SECTION 5: SVG OVERLAY')
    print('=' * 70)
    svg = render_svg(result, slide_w, slide_h)
    svg_path = os.path.join(out_dir, f'{stem}_slide1.svg')
    with open(svg_path, 'w', encoding='utf-8') as f:
        f.write(svg)
    print(f'SVG saved: {svg_path}')
    print()

    print('SVG LEGEND:')
    print('  COLOR              MEANING          BORDER')
    print('  ---------------    --------------   ----------')
    print('  Red (#FF6B6B)      Stage 1 (S1)     Solid')
    print('  Teal (#4ECDC4)     Stage 2 (S2)     Solid')
    print('  Blue (#45B7D1)     Stage 3 (S3)     Solid')
    print('  (more colors for S4+)')
    print('  Same color+dashed  Companion (C)    Dashed + anchor line')
    print('  Grey (#999999)     Fixed element    Solid, faint')
    print('  Orange (#FF8C00)   Connector (X)    Dotted')
    print()

    print('WHAT TO VERIFY:')
    print(f'  1. {len(result.stages)} solid colored rectangles = stages')
    print(f'  2. {len(result.companions)} dashed rectangles with "C" '
          f'= companions, each with anchor line')
    print(f'  3. {len(result.fixed)} grey rectangles = '
          f'fixed/unclassified elements')
    print(f'  4. Bottom text shows counts and pattern')
    print()

    # Known issues from vision
    v = enriched.vision_raw
    missed = v.get('missed_elements', [])
    misclass = v.get('misclassified_elements', [])
    if missed or misclass:
        print('KNOWN ISSUES (from vision):')
        if missed:
            print('  Rules MISSED these '
                  '(should be stages but appear grey/fixed):')
            for m in missed:
                print(f'    - {m.get("description", "?")} '
                      f'[{m.get("role", "?")}]')
        if misclass:
            print('  Rules MISCLASSIFIED these:')
            for m in misclass:
                print(f'    - {m.get("description", "?")}: '
                      f'rules={m.get("rules_classification", "?")} '
                      f'-> should be '
                      f'{m.get("correct_classification", "?")}')
    elif vision_level != 'skip':
        print('Vision found no issues with rules detection.')
    else:
        print('(Vision was skipped — no issue analysis available)')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python ingest_slide.py <pptx_path> [--force-vision]')
        sys.exit(1)
    force = '--force-vision' in sys.argv
    ingest(sys.argv[1], force_vision=force)
