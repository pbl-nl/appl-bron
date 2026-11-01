import test from 'node:test';
import assert from 'node:assert/strict';
import worker from './worker.mjs';

const env = {BRON_ORIGIN:'https://demo-test.trycloudflare.com'};
const authenticated = {'cf-access-jwt-assertion':'signed-by-access'};

test('missing assertion and invalid configured origin never fetch', async () => {
  const previous = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => { calls++; throw new Error('unexpected fetch'); };
  try {
    assert.equal((await worker.fetch(new Request('https://bron.example.workers.dev/demo/chats'),env)).status,401);
    assert.equal((await worker.fetch(new Request('https://bron.example.workers.dev/demo/chats',{headers:authenticated}),{BRON_ORIGIN:'https://evil.example'})).status,503);
    assert.equal(calls,0);
  } finally { globalThis.fetch = previous; }
});

test('only the required assertion and safe request headers reach the tunnel', async () => {
  const previous = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url,options) => {
    captured = {url,options};
    return new Response('passage',{status:200,headers:{'content-type':'text/plain','cache-control':'public'}});
  };
  try {
    const request = new Request('https://bron.example.workers.dev/bewijs/passage-one?p=4',{headers:{...authenticated,
      'Authorization':'Bearer browser-secret','Cookie':'private-cookie','X-API-Key':'provider-key',
      'Cf-Access-Authenticated-User-Email':'spoof@scp.nl','Origin':'https://bron.example.workers.dev',
      'Range':'bytes=2-4','Sec-Fetch-Site':'same-origin'}});
    const response = await worker.fetch(request,env);
    assert.equal(captured.url.toString(),'https://demo-test.trycloudflare.com/bewijs/passage-one?p=4');
    assert.equal(captured.options.headers.get('cf-access-jwt-assertion'),'signed-by-access');
    assert.equal(captured.options.headers.get('origin'),'https://bron.example.workers.dev');
    assert.equal(captured.options.headers.get('range'),'bytes=2-4');
    for (const header of ['authorization','cookie','x-api-key','cf-access-authenticated-user-email']) {
      assert.equal(captured.options.headers.get(header),null,header);
    }
    assert.equal(captured.options.redirect,'manual');
    assert.equal(response.headers.get('cache-control'),'private, no-store');
    assert.equal(await response.text(),'passage');
  } finally { globalThis.fetch = previous; }
});

test('incoming cancellation is explicitly passed to the pending upstream fetch', async () => {
  const previous = globalThis.fetch;
  const controller = new AbortController();
  const request = new Request('https://bron.example.workers.dev/pilot/query/stream', {
    method:'POST',headers:{...authenticated,'content-type':'application/json'},
    body:'{"query":"Vraag"}', signal:controller.signal,
  });
  let observedSignal;
  globalThis.fetch = async (_,options) => {
    observedSignal = options.signal;
    return new Response('{"done":true}\n',{headers:{'content-type':'application/x-ndjson'}});
  };
  try {
    await worker.fetch(request,env);
    assert.equal(observedSignal,request.signal);
    controller.abort();
    assert.equal(observedSignal.aborted,true);
  } finally { globalThis.fetch = previous; }
});
