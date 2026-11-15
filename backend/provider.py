"""A fresh provider client per user operation; never mutate global credentials."""
import asyncio
from collections import OrderedDict
import math
from uuid import uuid4
import numpy as np
from openai import AsyncOpenAI
from lightrag.utils import TiktokenTokenizer
from .provider_settings import current,generation_options,EMBEDDING_DIMENSIONS

class Provider:
    def __init__(self,store,user,collection,key,source,operation=None,purpose='query',connection=None):
        self.store,self.user,self.collection,self.source=store,user,collection,source
        self.operation=operation or uuid4()
        self.purpose=purpose
        self.config=dict(connection['config'] if connection else current(store.settings))
        self.key=connection['key'] if connection else key
        self.embedding_key=(connection['embedding_key'] if connection else
            key if self.config['embedding_api_base']==self.config['api_base'] else None)
        self.embedding_client=None
        self.client=AsyncOpenAI(api_key=self.key,base_url=self.config['api_base'],max_retries=0,timeout=180)
        self.llm_model_name=self.config['model']
        self.tokenizer=TiktokenTokenizer()
        self.embedding_tokenizer=TiktokenTokenizer(model_name='text-embedding-3-small').tokenizer
        # Exact input reuse belongs to this immutable provider/credential snapshot.
        # Never retain another user's vectors or cache an ingestion corpus here.
        self._query_embeddings=OrderedDict()
        self._embedding_lock=asyncio.Lock()
        self.totals={'input_tokens':0,'output_tokens':0,'cached_tokens':0,'unknown_calls':0}

    async def close(self):
        self._query_embeddings.clear()
        await self.client.close()
        if self.embedding_client: await self.embedding_client.close()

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
        if not texts: return np.empty((0,EMBEDDING_DIMENSIONS),dtype=np.float32)
        if self.purpose!='query': return await self._embed(texts)
        # Text retrieval and graph seeding commonly use exactly the same queries.
        # The lock also coalesces concurrent repeats within this single operation.
        async with self._embedding_lock:
            missing=list(dict.fromkeys(text for text in texts if text not in self._query_embeddings))
            values=dict(self._query_embeddings)
            if missing:
                embedded=await self._embed(missing)
                values.update(zip(missing,embedded))
            for text in dict.fromkeys(texts):
                self._query_embeddings[text]=values[text]
                self._query_embeddings.move_to_end(text)
            while len(self._query_embeddings)>128: self._query_embeddings.popitem(last=False)
            # Return a copy: callers can normalise/mutate without changing the cache.
            return np.asarray([values[text] for text in texts],dtype=np.float32)

    def _embedding_batches(self,texts):
        batches=[]
        batch=[]
        tokens=0
        for text in texts:
            count=len(self.embedding_tokenizer.encode(text,disallowed_special=()))
            if count>64000:
                raise ValueError('Embedding input exceeds the request token limit; text was not truncated.')
            if batch and (len(batch)>=64 or tokens+count>64000):
                batches.append(batch);batch=[];tokens=0
            batch.append(text);tokens+=count
        if batch: batches.append(batch)
        return batches

    async def _embed(self,texts):
        arrays=[]
        # Endpoint and both keys belong to this operation's immutable snapshot.
        # Never resolve a saved credential again while an operation is running.
        key=self.embedding_key
        if not key:
            raise ValueError('Create the provider with an explicit embedding credential snapshot.')
        client=self.client if key==self.key and self.config['embedding_api_base']==self.config['api_base'] else None
        if client is None:
            if self.embedding_client is None:
                self.embedding_client=AsyncOpenAI(api_key=key,base_url=self.config['embedding_api_base'],max_retries=0,timeout=180)
            client=self.embedding_client
        # Bound both input count and aggregate tokens; preserve every input intact.
        batches=await asyncio.to_thread(self._embedding_batches,texts)
        for batch in batches:
            response=None
            try:
                response=await client.embeddings.create(model=self.config['embedding_model'],dimensions=EMBEDDING_DIMENSIONS,input=batch)
                rows=sorted(response.data,key=lambda row:row.index)
                if len(rows)!=len(batch) or [row.index for row in rows]!=list(range(len(batch))) or any(len(row.embedding)!=EMBEDDING_DIMENSIONS or not all(math.isfinite(v) for v in row.embedding) for row in rows):
                    raise ValueError('Embedding API returned incompatible vectors; BRON requires 1536 finite dimensions per input.')
                arrays.extend(row.embedding for row in rows)
            finally: await self.record('embedding',self.config['embedding_model'],response.usage if response else None)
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
        options=generation_options(self.config,options)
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
