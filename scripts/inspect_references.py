"""Record local reference provenance without redistributing PDF contents."""
import hashlib
import json
from pathlib import Path
from pypdf import PdfReader


def main():
    records = []
    for path in sorted(Path('references').glob('*.pdf')):
        reader = PdfReader(path)
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        records.append({
            'file': path.name, 'bytes': path.stat().st_size,
            'sha256': digest,
            'pages': len(reader.pages),
            'text_extraction_note': 'Font encoding may need repair for the Polish Deja PDF.',
        })
    if len(records) != 2:
        raise ValueError('Expected the two project reference PDFs in references/')
    Path('references/manifest.json').write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    print([(r['file'], r['pages']) for r in records])


if __name__ == '__main__':
    main()
