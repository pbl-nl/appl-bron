"""Budget whole original passages before the model selects evidence."""

def complete_candidates(ids,chunks,document_ids,documents,tokenizer=None,limit=24,token_budget=32000):
    if not 1<=limit<=60 or token_budget<=0:
        raise ValueError('Invalid candidate count or token budget')
    result=[];used=0
    for cid in dict.fromkeys(ids):
        if len(result)>=limit:break
        body=chunks[cid]['content']
        cost=len(tokenizer.encode(body)) if tokenizer else len(body)
        # Never shorten a table or silently cut off its final rows. A parent
        # that does not fit is excluded as a whole; later small parents can fit.
        if used+cost>token_budget:continue
        result.append({'id':cid,'title':documents[document_ids[cid]]['title'],'preview':body})
        used+=cost
    return result
