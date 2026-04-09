import sys, zipfile, os
sys.stdout.reconfigure(encoding='utf-8')
from lxml import etree

NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
NS_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

# Check a few diverse files
files = [
    r'D:\Infotrain\Upload\t1.pptx',
    r'D:\Infotrain\Upload\f1.pptx',
    r'D:\Infotrain\Upload\circular_test.pptx',
    r'D:\Infotrain\Upload\Pyramid1.pptx',
]

for fpath in files:
    stem = os.path.basename(fpath)
    print(f'\n{"=" * 70}')
    print(f'  {stem}')
    print(f'{"=" * 70}')

    with zipfile.ZipFile(fpath) as zf:
        # Find master via slide -> layout -> master chain
        slide_rels = etree.parse(zf.open('ppt/slides/_rels/slide1.xml.rels'))
        layout_target = None
        for rel in slide_rels.iter():
            if rel.tag.split('}')[-1] == 'Relationship' and 'slideLayout' in rel.get('Type', ''):
                layout_target = 'ppt/' + rel.get('Target', '').replace('../', '')
                break

        layout_rels_path = layout_target.replace('slideLayouts/', 'slideLayouts/_rels/') + '.rels'
        layout_rels = etree.parse(zf.open(layout_rels_path))
        master_target = None
        for rel in layout_rels.iter():
            if rel.tag.split('}')[-1] == 'Relationship' and 'slideMaster' in rel.get('Type', ''):
                master_target = 'ppt/' + rel.get('Target', '').replace('../', '')
                break

        print(f'\n  Layout: {layout_target}')
        print(f'  Master: {master_target}')

        # 1. MASTER XML - full structure
        master = etree.parse(zf.open(master_target))
        master_root = master.getroot()

        # a. clrMap - color mapping overrides
        clr_map = master_root.find(f'.//{{{NS_P}}}clrMap')
        if clr_map is not None:
            print(f'\n  Color Map: {dict(clr_map.attrib)}')

        # b. Background
        bg = master_root.find(f'.//{{{NS_P}}}bg')
        if bg is not None:
            bg_fill = 'unknown'
            for child in bg.iter():
                ltag = child.tag.split('}')[-1]
                if ltag in ('solidFill', 'gradFill', 'blipFill', 'pattFill', 'noFill'):
                    bg_fill = ltag
                    break
            print(f'\n  Master Background: {bg_fill}')

        # c. Shapes on master
        master_sp_tree = master.find(f'.//{{{NS_P}}}spTree')
        print(f'\n  Master Shapes:')
        if master_sp_tree is not None:
            for child in master_sp_tree:
                tag = child.tag.split('}')[-1]
                if tag in ('nvGrpSpPr', 'grpSpPr'):
                    continue
                name = ''
                ph_type = None
                ph_idx = None
                text = ''
                has_xfrm = False
                for el in child.iter():
                    ltag = el.tag.split('}')[-1]
                    if ltag == 'cNvPr':
                        name = el.get('name', '')
                    if ltag == 'ph':
                        ph_type = el.get('type', 'body')
                        ph_idx = el.get('idx')
                    if ltag == 't' and el.text:
                        text += el.text
                    if ltag == 'xfrm':
                        has_xfrm = True
                text = text.strip()[:50]
                is_ph = ph_type is not None
                print(f'    {tag:15s} {name:30s} placeholder={is_ph} ({ph_type},{ph_idx})  text={text!r}')

        # d. Text styles (title/body defaults)
        txStyles = master_root.find(f'.//{{{NS_P}}}txStyles')
        if txStyles is not None:
            print(f'\n  Text Styles:')
            for child in txStyles:
                ltag = child.tag.split('}')[-1]
                # Get default font info
                fonts = []
                sizes = []
                for el in child.iter():
                    etag = el.tag.split('}')[-1]
                    if etag == 'latin':
                        fonts.append(el.get('typeface', ''))
                    if etag == 'defRPr':
                        sz = el.get('sz')
                        if sz:
                            sizes.append(f'{int(sz)/100}pt')
                print(f'    {ltag}: fonts={fonts[:3]} sizes={sizes[:3]}')

        # e. Theme reference
        master_rels_path = master_target.replace('slideMasters/', 'slideMasters/_rels/') + '.rels'
        if master_rels_path in zf.namelist():
            master_rels = etree.parse(zf.open(master_rels_path))
            for rel in master_rels.iter():
                if rel.tag.split('}')[-1] == 'Relationship':
                    rtype = rel.get('Type', '').split('/')[-1]
                    if rtype in ('theme', 'image'):
                        print(f'\n  Master rel: {rtype} -> {rel.get("Target")}')

        # f. Theme XML - fonts
        for name in zf.namelist():
            if 'theme/theme1.xml' in name:
                theme = etree.parse(zf.open(name))
                # Major/minor fonts
                for font_scheme in theme.iter():
                    ltag = font_scheme.tag.split('}')[-1]
                    if ltag == 'majorFont':
                        latin = font_scheme.find(f'{{{NS_A}}}latin')
                        if latin is not None:
                            print(f'\n  Theme Major Font: {latin.get("typeface")}')
                    if ltag == 'minorFont':
                        latin = font_scheme.find(f'{{{NS_A}}}latin')
                        if latin is not None:
                            print(f'  Theme Minor Font: {latin.get("typeface")}')
                    if ltag == 'fmtScheme':
                        print(f'  Theme Format Scheme: {font_scheme.get("name", "")}')
                break

        # g. Layout shapes (non-placeholder)
        layout_xml = etree.parse(zf.open(layout_target))
        layout_sp_tree = layout_xml.find(f'.//{{{NS_P}}}spTree')
        layout_root = layout_xml.getroot()
        show_master = layout_root.get('showMasterSp', '1')

        print(f'\n  Layout showMasterSp={show_master}')
        print(f'  Layout Shapes:')
        if layout_sp_tree is not None:
            for child in layout_sp_tree:
                tag = child.tag.split('}')[-1]
                if tag in ('nvGrpSpPr', 'grpSpPr'):
                    continue
                name = ''
                ph_type = None
                for el in child.iter():
                    ltag = el.tag.split('}')[-1]
                    if ltag == 'cNvPr':
                        name = el.get('name', '')
                    if ltag == 'ph':
                        ph_type = el.get('type', 'body')
                print(f'    {tag:15s} {name:30s} placeholder={ph_type is not None} ({ph_type})')

        # h. Slide showMasterSp
        slide_xml = etree.parse(zf.open('ppt/slides/slide1.xml'))
        cSld = slide_xml.find(f'{{{NS_P}}}cSld')
        slide_root = slide_xml.getroot()
        slide_show_master = slide_root.get('showMasterSp', '1')
        print(f'\n  Slide showMasterSp={slide_show_master}')
