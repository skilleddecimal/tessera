"""Analyze text management in generated slides."""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu

prs = Presentation(r'D:\Infotrain\infographai\output\generated\Jesus_Mission_A_Biblical_Per_20260302_155957.pptx')

for slide_num, slide in enumerate(prs.slides, 1):
    print(f'\n{"="*60}')
    print(f'SLIDE {slide_num}')
    print("="*60)

    for shape in slide.shapes:
        if hasattr(shape, 'text_frame'):
            tf = shape.text_frame
            text = tf.text.strip()
            if text:
                # Shape dimensions
                w = shape.width / Inches(1)
                h = shape.height / Inches(1)
                left = shape.left / Inches(1)
                top = shape.top / Inches(1)

                # Text properties
                word_wrap = tf.word_wrap
                auto_size = tf.auto_size

                print(f'\nShape at ({left:.2f}, {top:.2f}) - {w:.2f}x{h:.2f} in')
                print(f'  word_wrap={word_wrap}, auto_size={auto_size}')

                # Display text (truncated)
                if len(text) > 80:
                    print(f'  Text: "{text[:80]}..."')
                else:
                    print(f'  Text: "{text}"')

                # Check font sizes and estimate fit
                total_chars = len(text)
                for para in tf.paragraphs:
                    for run in para.runs:
                        if run.font.size:
                            font_pt = run.font.size.pt
                            # Rough estimate: chars per inch at given font size
                            chars_per_inch = 72 / font_pt * 1.5
                            max_chars_per_line = int(w * chars_per_inch)
                            lines_needed = (total_chars / max_chars_per_line) if max_chars_per_line > 0 else 1
                            line_height = font_pt / 72 * 1.2  # 1.2 line spacing
                            height_needed = lines_needed * line_height

                            fit_status = "OK" if height_needed <= h else "OVERFLOW"
                            print(f'  Font: {font_pt:.1f}pt | ~{max_chars_per_line} chars/line | needs ~{height_needed:.2f}in height [{fit_status}]')
                            break
                    break
