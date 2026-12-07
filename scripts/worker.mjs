// Access protects this entire Worker. BRON also verifies the signed assertion.
// This edge proxy stores no chats, publications, API credentials or responses.
export default {
  async fetch(request, env) {
    const token = request.headers.get('cf-access-jwt-assertion');
    if (!token || token.length > 16384) return new Response('Log in via Cloudflare Access.', {status:401});
    if (!/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(env.BRON_ORIGIN || '')) {
      return new Response('BRON wordt klaargezet. Probeer het later opnieuw.', {status:503});
    }
    const incoming = new URL(request.url);
    const target = new URL(incoming.pathname + incoming.search, env.BRON_ORIGIN);
    if (target.origin !== env.BRON_ORIGIN) return new Response('Ongeldig pad.', {status:400});
    const headers = new Headers();
    for (const key of ['content-type','accept','origin','sec-fetch-site','range','if-range','if-none-match','if-modified-since']) {
      const value = request.headers.get(key);
      if (value) headers.set(key,value);
    }
    headers.set('cf-access-jwt-assertion', token);
    // No query strings, bodies, identity claims or tokens are logged.
    try {
      const upstream = await fetch(target, {
        method:request.method, headers,
        body:['GET','HEAD'].includes(request.method) ? undefined : request.body,
        redirect:'manual',
        signal:request.signal,
      });
      const response = new Response(upstream.body, upstream);
      response.headers.set('Cache-Control','private, no-store');
      response.headers.set('X-Content-Type-Options','nosniff');
      return response;
    } catch {
      return new Response('De BRON-computer is tijdelijk niet bereikbaar.', {status:503, headers:{'Cache-Control':'no-store'}});
    }
  }
};
