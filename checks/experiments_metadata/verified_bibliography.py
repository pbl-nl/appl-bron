"""Optional verified bibliography resolver; no gold, network calls or ready answers.

Prototype contract for a future runtime adapter. Call after collection permission
and source-scope checks. None means continue ordinary retrieval unchanged.
"""
from dataclasses import dataclass
import hashlib
import json
import re

MAX_METADATA_TOKENS=4000
BIBLIOGRAPHIC=re.compile(r'auteur|schrijv|geschreven|schreef|titelpagina|colofon|planbureaus|gedrukte titel',re.I)

def normalized(text):return re.sub(r'[^\w]+',' ',text.casefold()).strip()

@dataclass(frozen=True)
class MetadataEvidence:
    document_ids: tuple[int,...]
    source_ids: tuple[str,...]
    context: str
    context_tokens: int
    audit: dict

class VerifiedBibliography:
    def __init__(self,manifest,live_documents):
        """Bind reviewed source facts to live IDs by PDF hash, never historical IDs."""
        by_hash={d.get('sha256'):number for number,d in live_documents.items() if d.get('sha256')}
        self.records={}
        for record in manifest['documents']:
            sha=record.get('sha256','')
            if not re.fullmatch(r'[a-f0-9]{64}',sha):raise ValueError('Invalid verified source hash')
            number=by_hash.get(sha)
            if number is None:continue
            page=record.get('author_page')
            if type(page) is not int or not 1<=page<=int(live_documents[number].get('pages') or record['pages']):
                raise ValueError('Invalid authorship source page')
            people=record.get('authors',[]);corporations=record.get('corporate_authors',[])
            if any(not isinstance(n,str) or not n.strip() or len(n)>150 for n in people+corporations):
                raise ValueError('Invalid author label')
            self.records[number]={**record,'id':number}

    def typed_projection(self,passages):
        """Separate bibliographic edges; never merge report hubs into concept graph."""
        edges=[]
        for number,record in self.records.items():
            report=f'report:{number}'
            for role,names in [('PERSON_AUTHOR',record['authors']),('CORPORATE_AUTHOR',record['corporate_authors'])]:
                for name in names:
                    author='author:'+hashlib.sha256(normalized(name).encode()).hexdigest()[:20]
                    edges.append({'source':author,'target':report,'type':role,'label':name,
                                  'pdf_sha256':record['sha256'],'pdf_page':record['author_page']})
            for p in passages:
                if p['document']==number:
                    edges.append({'source':report,'target':p['evidence_id'],'type':'CONTAINS'})
        return edges

    def resolve(self,query,allowed_ids,passages,tokenizer,*,enabled=False,token_budget=MAX_METADATA_TOKENS):
        if not enabled or not BIBLIOGRAPHIC.search(query):return None
        budget=min(MAX_METADATA_TOKENS,token_budget)
        if budget<=0:raise ValueError('Metadata evidence budget must be positive')
        allowed=set(allowed_ids)
        records={n:r for n,r in self.records.items() if n in allowed}
        q=normalized(query)
        exact=[n for n,r in records.items() if any(normalized(t) in q for t in r['title_aliases'])]
        if exact:
            lengths={n:max(len(normalized(t)) for t in records[n]['title_aliases'] if normalized(t) in q) for n in exact}
            chosen=sorted(n for n in exact if lengths[n]==max(lengths.values()))
            if len(chosen)!=1:return None
        else:
            chosen=sorted(n for n,r in records.items() if any(
                re.search(r'(?<!\w)'+re.escape(normalized(name))+r'(?!\w)',q)
                for name in r['authors']+r['corporate_authors']))
        if not chosen:return None
        bundles=[];source_ids=[]
        for number in chosen:
            record=records[number]
            units=[p for p in passages if p['document']==number and record['author_page'] in p['pages']
                   and p.get('pdf_sha256')==record['sha256']]
            if not units:return None
            body='\n'.join(p['text'] for p in units)
            # Never promote facts whose current source passages cannot support them.
            if any(normalized(name) not in normalized(body) for name in record['authors']+record['corporate_authors']):return None
            bundles.append({'document':number,'title':record['title'],'pdf_sha256':record['sha256'],
                            'pdf_page':record['author_page'],'authorship_basis':record['authorship_basis'],
                            'person_authors':record['authors'],'corporate_authors':record['corporate_authors'],
                            'sources':[{'id':p['evidence_id'],'text':p['text']} for p in units]})
            source_ids.extend(p['evidence_id'] for p in units)
        context=json.dumps(bundles,ensure_ascii=False,separators=(',',':'))
        tokens=len(tokenizer.encode(context))
        # Whole author-list/report bundles only; no incomplete list masquerading as complete.
        if tokens>budget:return None
        return MetadataEvidence(tuple(chosen),tuple(source_ids),context,tokens,
             {'route':'verified-bibliography-v1','scope_checked':True,'budget':budget,'ready_answer':False})
