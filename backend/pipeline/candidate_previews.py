"""Bounded original-source windows for evidence selection, including table rows."""
from collections import Counter
import math
import re
from backend.pipeline.text_matching import terms

def source_preview(text,queries,limit=2800):
    if len(text)<=limit:
        return text
    lines=list(re.finditer(r'[^\n]*\n|[^\n]+$',text))
    if not lines:
        return text[:limit]
    query=terms(' '.join(queries))
    tokens=[terms(line.group()) for line in lines]
    frequency=Counter(term for row in tokens for term in row)
    weights={term:1/math.sqrt(frequency[term]) for term in query if frequency[term]}
    # Rank local windows by distinctive question terms, not repetition of a
    # generic word across the page. Keep nearby headers, units and numeric rows.
    candidates=[]
    for i,row in enumerate(tokens):
        overlap=row & query
        if not overlap:
            continue
        lo=max(0,i-4);hi=min(len(lines),i+6)
        start,end=lines[lo].start(),lines[hi-1].end()
        if end-start>min(1500,limit):
            start=max(start,lines[i].start()-350)
            end=min(end,start+min(1500,limit))
        score=sum(weights[t] for t in overlap)
        candidates.append((score,start,end))
    chosen=[]
    def merged(intervals):
        result=[]
        for start,end in sorted(intervals):
            if result and start<=result[-1][1]:
                result[-1]=(result[-1][0],max(end,result[-1][1]))
            else:result.append((start,end))
        return result
    for _,start,end in sorted(candidates,key=lambda row:(-row[0],row[1])):
        proposal=merged(chosen+[(start,end)])
        if sum(b-a for a,b in proposal)+len('\n[…]\n')*(len(proposal)-1)<=limit:
            chosen=proposal
    if not chosen:
        return text[:limit]
    # A short opening is useful document context, but cannot displace the best
    # query window or force the last relevant row to be cut off.
    opening=merged([(0,min(220,len(text)))]+chosen)
    if sum(b-a for a,b in opening)+len('\n[…]\n')*(len(opening)-1)<=limit:
        chosen=opening
    return '\n[…]\n'.join(text[a:b] for a,b in chosen)
