"""Ingest a PPTX then generate roundtrip, N-minus, and N-plus slides."""

import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pptx import Presentation

from detect import detect_slide_genome
from learn import learn_template
from generate import generate_slide
from generate.contract import GenerationContract, StageContent


def run(pptx_path: str, out_dir: str = r'D:\Infotrain\Upload\generation_output'):
    os.makedirs(out_dir, exist_ok=True)
    stem = Path(pptx_path).stem

    with open(pptx_path, 'rb') as f:
        pptx_bytes = f.read()

    # --- Detect ---
    prs = Presentation(pptx_path)
    slide = prs.slides[0]
    sp_tree = slide.shapes._spTree
    w, h = prs.slide_width, prs.slide_height

    print(f"Detecting {stem}...")
    result = detect_slide_genome(sp_tree, w, h, pptx_path=pptx_path, slide=slide)
    det = result.detection
    n = len(det.stages)
    print(f"  Detected {n} stages, pattern={det.pattern_type}, "
          f"confidence={result.adjusted_confidence:.1%}")

    if n < 2:
        print("  SKIP: < 2 stages")
        return

    # --- Learn ---
    print("Learning...")
    spec = learn_template(det, det.all_elements, w, h, enriched=result)
    print(f"  Learned: {spec.source_stage_count} stages, "
          f"{len(spec.progressions)} progressions, "
          f"{len(spec.companions)} companions, "
          f"{len(spec.connectors)} connectors, "
          f"{len(spec.fixed)} fixed")

    # --- Generate ---
    targets = {
        "rt": n,          # roundtrip
        "nm": max(2, n - 1),  # N-minus
        "np": n + 2,      # N-plus
    }

    for label, target_n in targets.items():
        print(f"\nGenerating {label} (N={target_n})...")
        contract = GenerationContract(
            stage_count=target_n,
            stages=[StageContent(index=i) for i in range(target_n)],
        )
        try:
            out_bytes = generate_slide(spec, contract, pptx_bytes)
            out_path = os.path.join(out_dir, f"{stem}_{label}_N{target_n}.pptx")
            with open(out_path, 'wb') as f:
                f.write(out_bytes)
            print(f"  Saved: {out_path} ({len(out_bytes):,} bytes)")
        except Exception as e:
            print(f"  FAILED: {e}")

    print("\nDone.")


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python scripts/ingest_and_generate.py <pptx_path>")
        sys.exit(1)
    run(sys.argv[1])
