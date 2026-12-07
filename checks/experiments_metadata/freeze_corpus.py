"""Freeze curated, PDF-verified bibliography before running retrieval experiments."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
SEEDS = {
 1: (2, ['Vincent Walstra','Pauline van Romondt Vis','Thomas van der Molen','Wieke Blijleven','Anne Roeters']),
 2: (2, ['Sarah Hardus','Franziska de Koning','Roelof Schellingerhout']),
 3: (1, ['Alice de Boer','Inger Plaisier','Mirjam de Klerk','Evelien Eggink','Franziska de Koning','Anne Kuschel']),
 4: (2, ['Crétien van Campen','Andries van den Broek','Jos de Haan','Kevin Wittenberg','Jurjen Iedema','Michiel Ras']),
 5: (1, ['Karen van Oudenhoven-van der Zee','Kees Boersma']),
 6: (2, []),
 7: (78, ['Mark Reijnders','Femke de Boer','Iris Korthagen','Peggy Schyns','Meike Huisman','Patricia van Echtelt']),
 8: (2, ['Leonard van ’t Hul','Sarah Hardus','Dirk Postma']),
 9: (2, ['Leonard van ’t Hul','Fouzia Outmany','Henrike Hoogenraad','Maria Vliek']),
 10: (2, ['Alice de Boer','Amber Daniëlle Zegers','Marjolein Broese van Groenou']),
}

def normal(text):
    text = re.sub(r'(?<=\w)[-\u00ad]\s*\n\s*(?=\w)', '', text)
    return re.sub(r'[^\w]+', ' ', text.casefold()).strip()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--corpus-dir',type=Path,required=True)
    args=parser.parse_args()
    destination=ROOT/'corpus.json'
    if destination.exists():
        raise SystemExit('Corpus already frozen; use a separate experiment for changes.')
    original=json.loads(args.manifest.read_text(encoding='utf-8'))
    records=[]
    for number,row in enumerate(original,1):
        source=args.corpus_dir/row['filename']
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        if digest!=row['sha256']:raise ValueError(f'PDF hash mismatch: document {number}')
        reader=PdfReader(source);page,authors=SEEDS[number]
        text=reader.pages[page-1].extract_text()
        for author in authors:
            if normal(author) not in normal(text):raise ValueError(f'Unverified author: {number}: {author}')
        corporations=['CPB','PBL','SCP'] if number==6 else []
        if corporations and 'een analyse van cpb pbl en scp' not in normal(text):
            raise ValueError('Corporate authorship not explicitly attributed.')
        titles=[row['title']]
        if number==8:titles.append('De Participatiewet en de ruimte voor het maatschappelijk middenveld')
        if number==10:titles.append('Op zoek naar verbinding')
        records.append({'id':number,'title':row['title'],'title_aliases':titles,
          'filename':row['filename'],'pdf_url':row['pdf_url'],'sha256':digest,'pages':len(reader.pages),
          'author_page':page,'authors':authors,'corporate_authors':corporations,
          'authorship_basis':'explicit analysis attribution' if corporations else 'own title page' if number!=7 else 'own Auteurs colophon',
          'author_page_text_sha256':hashlib.sha256(text.encode()).hexdigest()})
    destination.write_text(json.dumps({'version':1,'curation':'Manual bibliography from original PDFs, independent of questions; not an extraction-quality trial.','documents':records},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Frozen {len(records)} public PDFs; verified each author and all source hashes.')

if __name__=='__main__':main()
