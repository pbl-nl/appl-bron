"""A fresh provider client per user operation; never mutate global credentials."""
import inspect
import asyncio
from collections import OrderedDict
import hashlib
import json
from uuid import uuid4, uuid5, NAMESPACE_URL
import numpy as np
from openai import AsyncOpenAI, APIResponseValidationError
from lightrag.utils import TiktokenTokenizer
from .provider_settings import current,generation_options,EMBEDDING_DIMENSIONS
from .provider_gateway import ProviderGateway, failure_kind, validate_response

class ProviderDispatchStopped(Exception):
    """The owning operation stopped before this request reached its provider."""
    provider_dispatched = False


class Provider:
    def __init__(self,store,user,collection,key,source,operation=None,purpose='query',connection=None,*,gateway=None,dispatch_guard=None):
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
        self.gateway=gateway if gateway is not None else ProviderGateway(store)
        self.request_adapter=None
        self.embedding_dispatch=None
        self.dispatch_guard=dispatch_guard

    async def close(self):
        self._query_embeddings.clear()
        await self.client.close()
        if self.embedding_client: await self.embedding_client.close()

    async def record(self,stage,model,usage,*,connection=None,request_id=None,execution_mode='quick'):
        if self.purpose=='ingestion': stage='ingestion_'+stage
        values=None
        if usage is not None:
            if not isinstance(usage,dict): usage=usage.model_dump()
            details=usage.get('prompt_tokens_details') or {}
            values={'prompt_tokens':usage.get('prompt_tokens',0),'completion_tokens':usage.get('completion_tokens',0),'cached_tokens':details.get('cached_tokens',0) or 0}
            for src,dst in [('prompt_tokens','input_tokens'),('completion_tokens','output_tokens'),('cached_tokens','cached_tokens')]: self.totals[dst]+=values[src]
        else: self.totals['unknown_calls']+=1
        extra={}
        if connection is not None: extra['connection']=connection
        if request_id is not None: extra['event_id']=uuid5(NAMESPACE_URL,f'{self.operation}:{request_id}')
        if execution_mode!='quick': extra['execution_mode']=execution_mode
        write=self.store.record_usage(self.user,self.collection,self.operation,stage,model,self.source,values,**extra)
        # A journal owns its transaction and cancellation. Shielding its single
        # statement could continue on a connection already returned to the pool.
        if connection is not None: await write
        else: await asyncio.shield(write)
        return values

    async def record_response(self,endpoint,body,response,*,connection=None,request_id=None,stage=None):
        return await self.record(stage or ('embedding' if endpoint=='/embeddings' else 'llm'),body['model'],
            response.get('usage') if response is not None else None,connection=connection,request_id=request_id,
            execution_mode=(response or {}).get('_bron',{}).get('execution_mode','quick'))

    async def request(self,endpoint,body,stage,client=None):
        """One exact-request seam for regular, durable and Batch execution."""
        client=client or self.client
        embedding=endpoint=='/embeddings'
        base=self.config['embedding_api_base' if embedding else 'api_base']
        if embedding:
            tokens=sum(len(self.embedding_tokenizer.encode(text,disallowed_special=())) for text in body['input'])
        else:
            # Include the configured output reservation. Actual billed usage is
            # kept separately and never used to refund provider quota optimistically.
            tokens=len(self.embedding_tokenizer.encode(json.dumps(body['messages'],ensure_ascii=False),disallowed_special=()))
            tokens+=body.get('max_completion_tokens',body.get('max_tokens',0))
        identifier=uuid5(NAMESPACE_URL,str(self.operation)+endpoint+hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False).encode()).hexdigest())
        cancel_requested=False

        async def send():
            nonlocal cancel_requested
            async def transport():
                # Capacity admission may have awaited a sibling's interruption.
                # Check each real HTTP send, including later embedding batches;
                # completed journal entries bypass transport and remain reusable.
                if self.dispatch_guard is not None:
                    checked=self.dispatch_guard()
                    if inspect.isawaitable(checked): await checked
                method=client.embeddings if embedding else client.chat.completions
                raw=await method.with_raw_response.create(**body)
                try: result=raw.parse().model_dump(mode='json')
                except (ValueError,APIResponseValidationError):
                    # Some SDK embedding validators reject malformed HTTP200
                    # before exposing its paid usage. Preserve that JSON for the
                    # shared validator/journal; valid base64 vectors still use SDK.
                    result=raw.http_response.json()
                return result,raw.headers
            response=await self.gateway.call(base,body['model'],max(1,tokens),transport,operation=self.operation,
                purpose=self.purpose,stage=stage,request_id=identifier,defer=self.purpose=='ingestion' and self.request_adapter is not None)
            cancel_requested=response.get('_bron',{}).pop('cancel_requested',False)
            return response

        async def record(response,*,connection=None,request_id=None):
            return await self.record_response(endpoint,body,response,stage=stage,connection=connection,request_id=request_id)

        if self.request_adapter is not None:
            response=await self.request_adapter(endpoint,body,send,record)
            if cancel_requested: raise asyncio.CancelledError()
            validate_response(endpoint,body,response)
            return response
        try:
            response=await send()
        except BaseException as error:
            uncertain=failure_kind(error)=='uncertain' or isinstance(error,asyncio.CancelledError)
            if uncertain and getattr(error,'provider_dispatched',None) is not False: await record(None)
            raise
        await record(response)
        if cancel_requested: raise asyncio.CancelledError()
        validate_response(endpoint,body,response)
        return response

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
        async def one(batch):
            response=await self.request('/embeddings',dict(model=self.config['embedding_model'],dimensions=EMBEDDING_DIMENSIONS,input=batch),'embedding',client)
            rows=sorted(response['data'],key=lambda row:row['index'])
            return [row['embedding'] for row in rows]
        results=(await self.embedding_dispatch([lambda batch=batch:one(batch) for batch in batches])
            if self.embedding_dispatch is not None else [await one(batch) for batch in batches])
        return np.asarray([row for rows in results for row in rows],dtype=np.float32)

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
        response=await self.request('/chat/completions',dict(model=self.llm_model_name,messages=messages,stream=False,**options),stage)
        answer=response['choices'][0]['message'].get('content')
        usage=response.get('usage')
        if tracker is not None and usage is not None:
            tracker.add_usage({**usage,'total_tokens':usage['prompt_tokens']+usage['completion_tokens']})
        return answer
