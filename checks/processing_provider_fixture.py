"""Deterministic HTTP provider for processing tests; never contacts the internet."""
from email import policy
from email.parser import BytesParser
import hashlib
import json
import time

import httpx
from openai import AsyncOpenAI


class ProcessingProvider:
    def __init__(self):
        self.files = {}
        self.file_metadata = {}
        self.batches = {}
        self.calls = []
        self.executed = []
        self.auto_complete = False
        self.delay = None
        self.cancel_delay = False

    def client(self, **kwargs):
        return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.transport)))

    def answer(self, endpoint, body):
        self.executed.append((endpoint, body))
        if endpoint.endswith('/embeddings'):
            return {'object':'list','model':body['model'], 'data':[
                {'object':'embedding','index':i,'embedding':[value / 255 for value in hashlib.sha256(text.encode()).digest()] * 48}
                for i,text in enumerate(body['input'])], 'usage':{'prompt_tokens':10,'total_tokens':10}}
        text = '\n'.join([
            'entity<|#|>Linde<|#|>organization<|#|>Linde onderzoekt de bibliotheek.',
            'entity<|#|>Bibliotheek<|#|>location<|#|>Een bibliotheek in de buurt.',
            'relation<|#|>Linde<|#|>Bibliotheek<|#|>onderzoek<|#|>Linde onderzoekt de bibliotheek.', '<|COMPLETE|>'])
        return {'id':'fixture-' + str(len(self.executed)), 'object':'chat.completion','created':1,'model':body['model'],
            'choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':text}}],
            'usage':{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30}}

    def finish(self, identifier, status='completed', partial=False):
        batch = self.batches[identifier]
        if batch['status'] in {'completed','cancelled'}: return
        records = self.files[batch['input_file_id']]
        selected = records[:1] if partial else records
        output = [json.dumps({'custom_id':r['custom_id'], 'response':{'status_code':200,
            'request_id':'req-'+r['custom_id'],'body':self.answer(r['url'],r['body'])}}) for r in selected]
        output_id = identifier+'-output'
        self.files[output_id] = '\n'.join(output)
        batch.update(status=status,output_file_id=output_id)

    async def transport(self, request):
        path = request.url.path
        self.calls.append((request.method,path))
        if self.delay: await self.delay(request)
        if request.method == 'POST' and path == '/v1/files':
            message = BytesParser(policy=policy.default).parsebytes(
                ('Content-Type: '+request.headers['content-type']+'\r\n\r\n').encode()+await request.aread())
            upload = next(part for part in message.iter_parts() if part.get_filename())
            identifier = 'file-'+str(len(self.calls))
            self.files[identifier] = [json.loads(line) for line in upload.get_payload(decode=True).splitlines()]
            self.file_metadata[identifier] = {'id':identifier,'object':'file','bytes':100,
                'created_at':int(time.time()),'filename':upload.get_filename(),'purpose':'batch'}
            return httpx.Response(200,json=self.file_metadata[identifier])
        if request.method == 'GET' and path == '/v1/files':
            return httpx.Response(200,json={'object':'list','data':list(reversed(self.file_metadata.values())),'has_more':False})
        if request.method == 'GET' and path == '/v1/batches':
            return httpx.Response(200,json={'object':'list','data':list(reversed(self.batches.values())),'has_more':False})
        if request.method == 'POST' and path == '/v1/batches':
            identifier = 'batch-'+str(len(self.batches)+1)
            body = json.loads(request.content)
            result = {'id':identifier,'object':'batch','created_at':int(time.time()),**body,
                'status':'in_progress','output_file_id':None,'error_file_id':None,
                'request_counts':{'total':len(self.files[body['input_file_id']]),'completed':0,'failed':0}}
            self.batches[identifier] = result
            return httpx.Response(200,json=result)
        if path.startswith('/v1/batches/'):
            identifier = path.split('/')[3]
            if request.method == 'POST' and path.endswith('/cancel'):
                if self.cancel_delay: self.batches[identifier]['status'] = 'cancelling'
                else: self.finish(identifier,'cancelled',partial=True)
            elif self.auto_complete and self.batches[identifier]['status']=='in_progress': self.finish(identifier)
            return httpx.Response(200,json=self.batches[identifier])
        if request.method == 'GET' and path.endswith('/content'):
            return httpx.Response(200,text=self.files[path.split('/')[-2]])
        if request.method == 'DELETE' and path.startswith('/v1/files/'):
            identifier = path.rsplit('/',1)[-1]
            self.files.pop(identifier,None)
            self.file_metadata.pop(identifier,None)
            return httpx.Response(200,json={'id':identifier,'object':'file','deleted':True})
        if path in {'/v1/embeddings','/v1/chat/completions'}:
            return httpx.Response(200,json=self.answer(path,json.loads(request.content)))
        raise AssertionError(f'Unexpected provider request: {request.method} {path}')
