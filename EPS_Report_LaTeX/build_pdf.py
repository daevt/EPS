"""Compile the EPS report in a staging directory and export its Design chapter."""
from pathlib import Path
import argparse
import shutil
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parent

def export_design(report, output):
    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import PageLabelStyle
    reader = PdfReader(report)
    chapters = [reader.get_destination_page_number(reader.named_destinations[f'chapter.{i}'])
                for i in range(1, 6)]
    start, end = chapters[3:]
    if not (0 < chapters[0] < start < end < len(reader.pages)):
        raise ValueError('Invalid chapter destinations')
    writer = PdfWriter()
    writer.append(reader, pages=(start, end))
    writer.set_page_label(0, end - start - 1, style=PageLabelStyle.DECIMAL,
                          start=start - chapters[0] + 1)
    writer.add_metadata({'/Title': 'EPS Report - Chapter 4: Design', '/Author': 'Group 1'})
    writer.write(output)


def compile_job(engine, source, build, passes):
    if engine == 'tectonic':
        command = [engine, '-X', 'compile', '--untrusted', '--keep-logs', '--keep-intermediates',
                   '--reruns', str(passes - 1), '--outdir', str(build), source]
    else:
        command = [engine, '-interaction=nonstopmode', '-halt-on-error', '-file-line-error',
                   '-output-directory=' + str(build), source]
    for _ in range(1 if engine == 'tectonic' else passes):
        run = subprocess.run(command, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if run.returncode:
            raise RuntimeError(run.stdout.decode('utf-8', errors='replace')[-12000:])
    log = (build / Path(source).with_suffix('.log')).read_text(encoding='utf-8', errors='replace')
    errors = ('undefined references', 'undefined citations', 'Overfull', 'Missing character:',
              'Rerun to get cross-references right')
    if any(issue in log for issue in errors):
        raise RuntimeError('\n'.join(line for line in log.splitlines() if any(e in line for e in errors)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--analysis-only', action='store_true')
    parser.add_argument('--assemble-only', action='store_true', help='Extract Design from the existing full report.')
    parser.add_argument('--engine', choices=['tectonic', 'pdflatex'])
    parser.add_argument('--passes', type=int, default=4)
    args = parser.parse_args()
    if args.assemble_only:
        export_design(PROJECT / 'EPS_Report.pdf', PROJECT / 'EPS_Chapter_4_Design.pdf')
        return
    engine = args.engine or ('pdflatex' if shutil.which('pdflatex') else 'tectonic')
    if not shutil.which(engine):
        parser.error('Add pdflatex or tectonic to PATH.')
    jobs = {'EPS_Analysis': 'EPS_Analysis', 'EPS_Sequence_Diagrams': 'EPS_Sequence_Diagrams'}
    if not args.analysis_only:
        jobs['main'] = 'EPS_Report'
    with tempfile.TemporaryDirectory(dir=PROJECT, prefix='.eps-build-') as tmp:
        build = Path(tmp)
        for src in jobs:
            print(f'Compiling {src}.tex with {engine}', flush=True)
            compile_job(engine, src + '.tex', build, args.passes)
        if not args.analysis_only:
            export_design(build / 'main.pdf', build / 'EPS_Chapter_4_Design.pdf')
            jobs['EPS_Chapter_4_Design'] = 'EPS_Chapter_4_Design'
        for src, dest in jobs.items():
            for suffix in ('.pdf', '.log', '.aux', '.toc', '.out'):
                artifact = build / (src + suffix)
                if artifact.exists():
                    artifact.replace(PROJECT / (dest + suffix))
    print('PDF output saved beside main.tex.')

if __name__ == '__main__':
    main()
