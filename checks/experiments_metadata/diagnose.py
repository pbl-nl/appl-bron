"""Post-run diagnostics. Preserve frozen nominated-page metrics unchanged."""
from pathlib import Path
import argparse
import json
from experiment import Components, read, write, normal, blocked_network
import socket
import tiktoken

ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser();p.add_argument('--corpus-dir',type=Path,required=True);p.add_argument('--chunks-file',type=Path,required=True);args=p.parse_args()
    socket.socket.connect=blocked_network
    result=read(ROOT/'results.json');questions={q['id']:q for q in read(ROOT/'questions.json')['questions']}
    comp=Components(read(ROOT/'corpus.json')['documents'],read(args.chunks_file),args.corpus_dir.parent,tiktoken.get_encoding('cl100k_base'))
    rows=[]
    for row in result['rows']:
        q=questions[row['question']];selected=[comp.units[u['id']] for u in row['selected']]
        atoms=q['gold_atoms']
        same_source=[any(u['document']==a['document'] and normal(a['span']) in normal(u['text']) for u in selected) for a in atoms]
        rows.append({'question':q['id'],'arm':row['arm'],'budget':row['budget'],
                     'all_expected_reports':set(q['gold_documents'])<={u['document'] for u in selected} if atoms else None,
                     'all_same_report_spans_any_page':all(same_source) if atoms else None,
                     'nominated_page_complete':row['complete_evidence'],
                     'metadata_candidate_count':row['metadata_candidate_count']})
    groups=[]
    for budget in [2000,4000]:
        for arm in result['summary'][:6]:
            name=arm['arm'];group=[r for r in rows if r['budget']==budget and r['arm']==name and r['all_expected_reports'] is not None]
            groups.append({'budget':budget,'arm':name,'n':len(group),
              'report_coverage':sum(r['all_expected_reports'] for r in group),
              'same_report_span_coverage_any_page':sum(r['all_same_report_spans_any_page'] for r in group),
              'strict_failures':[r['question'] for r in group if not r['nominated_page_complete']],
              'any_page_failures':[r['question'] for r in group if not r['all_same_report_spans_any_page']]})
    write(ROOT/'diagnostics.json',{'status':'Post-run location-sensitivity diagnostic; not a new ranking or prespecified primary metric.',
      'reason':'s02 gold names PDF6; the full PDF8 also has the list, but selected fragments may omit it. This audit checks actual selected text; primary results remain untouched.',
      'summary':groups,'rows':rows})
    print(json.dumps(groups,indent=2))

if __name__=='__main__':main()
