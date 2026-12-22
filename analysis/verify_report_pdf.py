"""Render final PDF pages for review and check the completed chapter inventory."""
from pathlib import Path
import ast
import hashlib
import json
import re
import unicodedata
import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from pypdf import PdfReader
import pdfplumber

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = ROOT / 'EPS_Report_LaTeX'
QA = ROOT / 'tmp' / 'pdf_review'
TOC_START = 2  # Zero-based, after the cover and Contributors.
CHAPTERS = ['Introduction', 'Planning', 'Analysis', 'Design', 'Conclusion and Future Work']
DICTIONARY = ['accounts', 'sessions', 'merchant_clients', 'policy_versions', 'escrows',
              'deliveries', 'refund_proposals', 'disputes', 'dispute_evidences',
              'payment_attempts', 'audit_trails']

def page_text(page):
    textpage = page.get_textpage()
    try:
        return unicodedata.normalize('NFC', textpage.get_text_bounded()).replace('\r', '').strip()
    finally:
        textpage.close()

def check_cover(text):
    # Compare the ordered name/ID pairs rather than just the names (two can match).
    source = PROJECT / 'source' / 'cover.py'
    tree = ast.parse(source.read_text(encoding='utf-8-sig'))
    members = next(ast.literal_eval(node.value) for node in tree.body
                   if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == 'MEMBERS' for t in node.targets))
    cover = pdfium.PdfDocument(source.with_suffix('.pdf'))
    try:
        assert len(cover) == 1 and page_text(cover[0]).split() == text.split(), 'Cover differs from source/cover.pdf'
    finally:
        cover.close()
    rows = text.split('Student ID', 1)[-1].splitlines()
    actual = [' '.join(row.split()) for row in rows if row.strip()]
    expected = [unicodedata.normalize('NFC', f'{name} {sid}') for name, sid in members]
    assert actual == expected and members, 'Cover rows differ from source/cover.py'
    assert len({sid for _, sid in members}) == len(members), 'Duplicate student ID'
    return len(members)

def full_inventory(texts):
    """Use physical pages for slices, and the numbering printed on the PDF for the ToC."""
    headings = [(i, match[1], match[2].strip()) for i, t in enumerate(texts)
                if (match := re.match(r'Chapter\s+(\d+)\s+([^\n]+)', t))]
    assert [(n, title) for _, n, title in headings] == [
        (str(i), title) for i, title in enumerate(CHAPTERS, 1)], f'Unexpected chapters: {headings}'
    starts = [i for i, _, _ in headings]
    refs = [i for i, t in enumerate(texts) if t.startswith('References\n')]
    assert len(refs) == 1 and refs[0] > starts[-1], 'Expected separate References after Chapter 5'
    starts.append(refs[0])
    first, _, analysis, design, conclusion, references = starts
    contributors = pdfium.PdfDocument(PROJECT / 'source' / 'contributors.pdf')
    try:
        assert len(contributors) == 1 and page_text(contributors[0]).split() == texts[1].split(), 'Contributors page mismatch'
    finally:
        contributors.close()
    assert first > TOC_START and texts[TOC_START].startswith('Table of Contents\n'), 'Missing table of contents'
    toc = '\n'.join(texts[TOC_START:first])
    titles = [f'{i} {title}' for i, title in enumerate(CHAPTERS, 1)] + ['References']
    for title, start in zip(titles, starts):
        assert f'{title} {start-first+1}' in toc.splitlines(), f'Missing or incorrect ToC entry: {title}'
    body = '\n'.join(texts[analysis:design])
    use_cases = re.findall(r'Use Case Code\s+([UBSAP]\d+)', body)
    assert use_cases == [f'{key}{i}' for key, count in zip('UBSAP', [8, 4, 2, 5, 3])
                         for i in range(1, count+1)], 'Chapter 3 use case inventory differs'
    for field in ['Use Case Name', 'Actor', 'Usage', 'Activation Event', 'Preconditions',
                  'Main Event Flow', 'Postconditions']:
        assert body.count(field) == len(use_cases), f'Unexpected number of {field} fields'
    design_text = '\n'.join(texts[design:conclusion])
    tables = re.findall(r'Table 4\.\d+: Fields in (\w+)', design_text)
    assert tables == DICTIONARY, f'Unexpected data dictionary: {tables}'
    # Earlier rows in the screen inventory also contain the 4.4.1.x codes.
    ui = design_text.split('4.4.1 Interface Prototype\n', 1)[-1]
    prototypes, specs = ui.split('4.4.2 Interface Specification\n', 1)
    for n, section in enumerate((prototypes, specs), 1):
        ids = re.findall(rf'(?m)^4\.4\.{n}\.(\d+)\s', section)
        assert ids == list(map(str, range(1, 18))), f'Unexpected 4.4.{n} headings: {ids}'
    screens = re.findall(r'Figure 4\.\d+:', prototypes)
    spec_tables = re.findall(r'Table 4\.\d+: Interface specification for', specs)
    assert len(screens) == len(spec_tables) == 17, 'Expected 17 prototype figures and 17 specifications'
    assert re.search(r'(?m)^\[1\]', texts[references]), 'Empty References'
    return {
        'cover_member_count': check_cover(texts[0]),
        'toc_physical_pages': first-TOC_START,
        'chapter_start_pages': {title: {'physical': start+1, 'printed': start-first+1}
                                for title, start in zip(titles, starts)},
        'full_analysis_physical_pages': design-analysis,
        'design_physical_pages': conclusion-design,
        'full_eight_field_uc_specs': len(use_cases),
        'full_analysis_figures': len(re.findall(r'Figure 3\.\d+:', body)),
        'dictionary_tables': tables, 'prototype_figures': len(screens),
        'interface_specifications': len(spec_tables),
        'blank_full_pages': [i+1 for i, t in enumerate(texts) if len(t.strip()) < 20],
        'unresolved_full_pages': [i+1 for i, t in enumerate(texts) if '??' in t or '[?]' in t],
    }

def check_links(path, texts=None, toc_pages=0):
    reader = PdfReader(path)
    destinations = reader.named_destinations
    pages = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages, 1)}
    count, invalid = 0, []
    toc_links = {}
    urls = []
    for index, page in enumerate(reader.pages, 1):
        for reference in page.get('/Annots', []):
            annotation = reference.get_object()
            action = annotation['/A'] if '/A' in annotation else {}
            if action.get('/S') == '/URI':
                urls.append(str(action.get('/URI', '')))
                continue
            dest = annotation.get('/Dest')
            if dest is None and action.get('/S') == '/GoTo':
                dest = action.get('/D')
            if dest is None and annotation.get('/Subtype') != '/Link':
                continue
            count += 1
            target = None
            if isinstance(dest, str) and dest in destinations:
                target = reader.get_destination_page_number(destinations[dest]) + 1
            elif isinstance(dest, list) and dest:
                target = pages.get(getattr(dest[0], 'idnum', None))
            if not target or not 1 <= target <= len(reader.pages):
                invalid.append({'page': index, 'destination': str(dest)})
            elif TOC_START < index <= toc_pages + TOC_START:
                toc_links[str(dest)] = target
    if toc_pages:
        # Verify printed page numbers and PDF viewer labels, including rotated figures.
        labels = reader.page_labels
        first = toc_pages + TOC_START
        for i, t in enumerate(texts[TOC_START:], TOC_START):
            label = labels[i]
            assert re.search(r'(?<!\d)' + re.escape(label) + r'$', t), f'Wrong footer on physical page {i+1}'
            if i >= first:
                assert label == str(i-first+1), f'Wrong Arabic page label at physical page {i+1}'
            else:
                assert re.fullmatch('[ivxlcdm]+', label), f'Wrong ToC page label: {label}'
        toc = '\n'.join(texts[TOC_START:first])
        for key, number in re.findall(r'(?m)^(\d+(?:\.\d+)*) .+? (\d+)$', toc):
            kind = ('chapter', 'section', 'subsection', 'subsubsection')[key.count('.')]
            assert toc_links.get(f'{kind}.{key}') == first + int(number), f'Broken ToC link: {key}'
        ref_page = int(re.search(r'(?m)^References (\d+)$', toc)[1])
        assert first + ref_page in toc_links.values(), 'Missing References link in ToC'
        expected = re.findall(r'\\url\{([^}]+)\}', (PROJECT/'sections/references.tex').read_text(encoding='utf-8'))
        assert expected and set(expected) <= set(urls), 'Missing external reference links'
    return {'internal_link_count': count, 'invalid_targets': invalid,
            'toc_destinations': len(toc_links), 'external_url_count': len(urls)}

def main():
    QA.mkdir(parents=True, exist_ok=True)
    analysis = pdfium.PdfDocument(PROJECT / 'EPS_Analysis.pdf')
    sequence = pdfium.PdfDocument(PROJECT / 'EPS_Sequence_Diagrams.pdf')
    full = pdfium.PdfDocument(PROJECT / 'EPS_Report.pdf')
    full_texts = [page_text(page) for page in full]
    inventory = full_inventory(full_texts)
    texts = []
    thumbnails = []
    for i in range(len(analysis)):
        page = analysis[i]
        texts.append(page_text(page))
        image = page.render(scale=0.60).to_pil().convert('RGB')
        image.thumbnail((235, 335))
        tile = Image.new('RGB', (255, 365), 'white')
        tile.paste(image, ((255-image.width)//2, 5))
        ImageDraw.Draw(tile).text((10, 344), f'Analysis PDF page {i+1}', fill='black')
        thumbnails.append(tile)
        if i in {0, 2, 10, 18, 20, 29, 40, len(analysis)-1} or any(k in texts[-1] for k in ['3.2 Use case Details', '3.3 Activity Diagram', '3.4 Sequence Diagram', '3.5 Non-functional Requirements']):
            page.render(scale=1.5).to_pil().save(QA / f'analysis-page-{i+1:03d}.png')
        page.close()
    for start in range(0, len(thumbnails), 20):
        sheet = Image.new('RGB', (255*5,365*4), '#dfe4eb')
        for j, tile in enumerate(thumbnails[start:start+20]):
            sheet.paste(tile, ((j%5)*255,(j//5)*365))
        sheet.save(QA / f'contact-{start//20+1:02d}.png')
    joined = '\n'.join(texts)
    aux = (PROJECT / 'EPS_Analysis.aux').read_text(encoding='utf-8',errors='replace')
    labels = re.findall(r'\\newlabel\{(fig:[^}]+)\}', aux)
    manifest = json.loads((HERE / 'Report_Structure_Validation.json').read_text())
    caption_maps={}
    for name in ['EPS_Report','EPS_Analysis','EPS_Sequence_Diagrams']:
        aux_text=(PROJECT/(name+'.aux')).read_text(encoding='utf-8',errors='replace')
        caption_maps[name]=dict(re.findall(r'\\newlabel\{(fig:sequence-[^}]+)\}\{\{([^}]+)',aux_text))
    standalone_first=page_text(sequence[0])
    b3_proof=json.loads((HERE/'sequence_trials/repair_round1/report_page_B3_measurement.json').read_text(encoding='utf-8'))
    def find_caption_page(page_texts, label_number):
        target='figure'+re.sub(r'[^0-9]','',label_number)+'b3fundescrow'
        hits=[]
        for index,txt in enumerate(page_texts):
            normalized=re.sub(r'[^a-z0-9]','',txt.lower())
            if target in normalized: hits.append(index)
        assert len(hits)==1, f'Expected exactly one B3 caption {target}, found {hits}'
        return hits[0]
    views=json.loads((HERE/'sequence_models.json').read_text(encoding='utf-8-sig'))['diagrams']
    expected_report_figures=manifest['report_figure_count']
    # Render contact sheets for all three deliverables and preserve the B3 proof page from each.
    extra_review = {}
    logs = {}
    for name, doc, page_texts in [('EPS_Report', full, full_texts), ('EPS_Analysis', analysis, texts),
                                  ('EPS_Sequence_Diagrams', sequence, [page_text(pg) for pg in sequence])]:
        log = (PROJECT / (name+'.log')).read_text(encoding='utf-8', errors='replace')
        logs[name] = {
            'unresolved': bool(re.search(r'undefined (references|citations)|undefined on input line|'
                                         r'(?:Reference|Citation) .* undefined', log, re.I)),
            'overfull': log.count('Overfull'), 'missing_glyphs': log.count('Missing character:'),
        }
        tiles=[]
        for i in range(len(doc)):
            page=doc[i]
            im=page.render(scale=0.34).to_pil().convert('RGB'); im.thumbnail((170,245))
            tile=Image.new('RGB',(185,265),'white'); tile.paste(im,((185-im.width)//2,3)); ImageDraw.Draw(tile).text((5,249),f'{name} {i+1}',fill='black'); tiles.append(tile)
            page.close()
        for start in range(0,len(tiles),20):
            sheet=Image.new('RGB',(925,1060),'#dfe4eb')
            for j,tile in enumerate(tiles[start:start+20]): sheet.paste(tile,((j%5)*185,(j//5)*265))
            sheet.save(QA/f'{name}-contact-{start//20+1:02d}.png')
        label_number=caption_maps[name]['fig:sequence-b3']
        b3page=find_caption_page(page_texts,label_number)
        doc[b3page].render(scale=1.5).to_pil().save(QA/f'{name}-B3-page-{b3page+1:03d}.png')
        with pdfplumber.open(PROJECT/(name+'.pdf')) as pdf:
            pg=pdf.pages[b3page]
            # Legend wording can change independently of the accepted B3 body layout.
            proof_sizes = [7.802, 9.103, 10.403]
            actual_counts={f'{size:.3f}':sum(round(c['size'],3)==size for c in pg.chars) for size in proof_sizes}
            expected_counts=b3_proof['body_glyph_size_counts_pt']
            category_sizes=b3_proof['diagram_non_chrome_text_sizes_pt']
            category_min=min(float(size) for size in category_sizes)
            category_count_matches=all(actual_counts[size]==expected_counts[size] for size in actual_counts)
            extra_review[name]={'b3_physical_page':b3page+1,'b3_diagram_body_min_font_pt':category_min,
                'native_14px_body_glyph_count':actual_counts['9.103'],'accepted_proof_body_and_header_counts_match':category_count_matches,
                'b3_outside_page_chars':sum(c['x0']<0 or c['x1']>pg.width or c['top']<0 or c['bottom']>pg.height for c in pg.chars)}
    report = {
        **inventory,
        'analysis_physical_pages':len(analysis), 'full_report_physical_pages':len(full),
        'expected_total_page_relation':inventory['full_analysis_physical_pages'] == len(analysis),
        'figure_labels':len(set(labels)), 'expected_figures':expected_report_figures, 'sequence_physical_pages':len(sequence), 'shared_sequence_source':(PROJECT/'sections/sequence.tex').is_file(), 'visual_review':extra_review,
        'eight_field_uc_specs':joined.count('Activation Event'),
        'unresolved_latex_references':any(v['unresolved'] for v in logs.values()),
        'overfull_boxes':sum(v['overfull'] for v in logs.values()),
        'missing_glyphs':sum(v['missing_glyphs'] for v in logs.values()),
        'blank_analysis_pages':[i+1 for i,t in enumerate(texts) if len(t.strip())<20],
        'navigation':{'EPS_Analysis.pdf': check_links(PROJECT/'EPS_Analysis.pdf'),
                      'EPS_Report.pdf': check_links(PROJECT/'EPS_Report.pdf', full_texts, inventory['toc_physical_pages']),
                      'EPS_Sequence_Diagrams.pdf': check_links(PROJECT/'EPS_Sequence_Diagrams.pdf')},
        'pdf_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [PROJECT/'EPS_Report.pdf',PROJECT/'EPS_Analysis.pdf',PROJECT/'EPS_Sequence_Diagrams.pdf']},
        'cover_pdf_sha256':hashlib.sha256((PROJECT/'source/cover.pdf').read_bytes()).hexdigest(),
        'sequence_figure_labels':caption_maps['EPS_Analysis'], 'sequence_caption_maps_match':caption_maps['EPS_Report']==caption_maps['EPS_Analysis']==caption_maps['EPS_Sequence_Diagrams'], 'standalone_starts_at_section_3_4':('3.4 Sequence Diagram' in standalone_first),
        'build_log_warnings':logs,
        'review_note':'Contact sheets and selected full pages saved for human visual inspection. Artifact checks are not EPS software tests.'}
    for doc in (analysis, sequence, full):
        doc.close()
    assert report['expected_total_page_relation']
    assert not report['blank_full_pages'] and not report['unresolved_full_pages']
    assert report['figure_labels']==report['expected_figures']==report['full_analysis_figures']
    assert report['shared_sequence_source'] and report['sequence_physical_pages']==len(views)
    assert len(report['sequence_figure_labels'])==len(views)
    assert report['sequence_caption_maps_match'] and report['standalone_starts_at_section_3_4']
    assert all(v['b3_diagram_body_min_font_pt']>=9.0 and v['native_14px_body_glyph_count']==b3_proof['body_glyph_size_counts_pt']['9.103'] and v['accepted_proof_body_and_header_counts_match'] and v['b3_outside_page_chars']==0 for v in extra_review.values())
    assert all(not v['unresolved'] and not v['overfull'] and not v['missing_glyphs'] for v in report['build_log_warnings'].values())
    assert report['eight_field_uc_specs']==22
    assert not report['unresolved_latex_references']
    assert not report['overfull_boxes'] and not report['missing_glyphs']
    assert not report['blank_analysis_pages']
    assert all(not r['invalid_targets'] for r in report['navigation'].values())
    (HERE / 'PDF_Validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k != 'pdf_hashes'},indent=2))

if __name__ == '__main__':
    main()
