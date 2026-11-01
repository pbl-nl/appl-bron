"""A fresh provider client per user operation; never mutate global credentials."""
import asyncio
from uuid import uuid4
import numpy as np
from openai import AsyncOpenAI
from lightrag.utils import TiktokenTokenizer

class Provider:
    def __init__(self,store,user,collection,key,source,operation=None,purpose='query'):
        self.store,self.user,self.collection,self.source=store,user,collection,source
        self.operation=operation or uuid4()
        self.purpose=purpose
        self.client=AsyncOpenAI(api_key=key,base_url=store.settings.api_base,max_retries=0,timeout=180)
        self.llm_model_name=store.settings.model
        self.tokenizer=TiktokenTokenizer()
        self.totals={'input_tokens':0,'output_tokens':0,'cached_tokens':0,'unknown_calls':0}

    async def close(self): await self.client.close()

    async def record(self,stage,model,usage):
        if self.purpose=='ingestion': stage='ingestion_'+stage
        values=None
        if usage is not None:
            details=getattr(usage,'prompt_tokens_details',None)
            values={'prompt_tokens':usage.prompt_tokens,'completion_tokens':getattr(usage,'completion_tokens',0),'cached_tokens':getattr(details,'cached_tokens',0) or 0}
            for src,dst in [('prompt_tokens','input_tokens'),('completion_tokens','output_tokens'),('cached_tokens','cached_tokens')]: self.totals[dst]+=values[src]
        else: self.totals['unknown_calls']+=1
        await asyncio.shield(self.store.record_usage(self.user,self.collection,self.operation,stage,model,self.source,values))
        return values

    async def embedding_func(self,texts):
        arrays=[]
        for start in range(0,len(texts),64):
            response=None
            try:
                response=await self.client.embeddings.create(model='text-embedding-3-small',dimensions=1536,input=texts[start:start+64])
                arrays.extend(row.embedding for row in sorted(response.data,key=lambda row:row.index))
            finally: await self.record('embedding','text-embedding-3-small',response.usage if response else None)
        return np.asarray(arrays,dtype=np.float32)

    async def llm_model_func(self,prompt,system_prompt=None,history_messages=None,**kwargs):
        options=dict(kwargs.pop('scp_request_options',{}) or {})
        options={**kwargs,**options}
        tracker=options.pop('token_tracker',None)
        stage=options.pop('request_stage','llm') or 'llm'
        for key in ('hashing_kv','keyword_extraction','enable_cot','scp_single_attempt','embedding_cache_config'):
            options.pop(key,None)
        messages=options.pop('messages',None) or ([{'role':'system','content':system_prompt}] if system_prompt else [])+(history_messages or [])+[{'role':'user','content':prompt}]
        allowed={'response_format','reasoning_effort','max_completion_tokens','stream','stream_options','temperature','top_p'}
        options={k:v for k,v in options.items() if k in allowed}
        options.setdefault('reasoning_effort','low')
        options.setdefault('max_completion_tokens',16384)
        if options['reasoning_effort']!='none':
            options.pop('temperature',None);options.pop('top_p',None)
        # BRON displays an answer only after source review. Buffering generation
        # preserves that contract and provides reliable usage on every call.
        options.pop('stream',None);options.pop('stream_options',None)
        response=None
        try:
            response=await self.client.chat.completions.create(model=self.llm_model_name,messages=messages,stream=False,**options)
            answer=response.choices[0].message.content
            if not isinstance(answer,str): raise ValueError('Provider returned no answer.')
            return answer
        finally:
            values=await self.record(stage,self.llm_model_name,response.usage if response else None)
            if tracker is not None and values is not None:
                tracker.add_usage({**values,'total_tokens':values['prompt_tokens']+values['completion_tokens']})
