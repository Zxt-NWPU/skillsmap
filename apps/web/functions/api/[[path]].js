function unavailable() {
  return Response.json({
    request_id: crypto.randomUUID(), code: 'JOB_FAILED',
    message: '网站服务暂时不可用，请稍后再试', retryable: true,
    current_goal_version: null, current_graph_version: null,
  }, { status: 503, headers: { 'Cache-Control': 'no-store', 'X-SkillsMap-Edge': 'pages' } });
}

// Dependency injection is used by offline tests; production always uses fetch.
export async function proxyRequest(request, env, fetcher = fetch) {
  let backend;
  try {
    backend = new URL(env.SKILLSMAP_BACKEND_ORIGIN);
    if (backend.protocol !== 'https:' || backend.username || backend.password
      || backend.pathname !== '/' || backend.search || backend.hash
      || typeof env.SKILLSMAP_PROXY_SECRET !== 'string' || env.SKILLSMAP_PROXY_SECRET.length < 32
      || /[^\x20-\x7e]/.test(env.SKILLSMAP_PROXY_SECRET)) return unavailable();
  } catch { return unavailable(); }
  const incoming = new URL(request.url);
  if (backend.origin === incoming.origin) return unavailable();
  if (incoming.pathname !== '/api' && !incoming.pathname.startsWith('/api/')) return unavailable();
  backend.pathname = incoming.pathname;
  backend.search = incoming.search;
  const address = request.headers.get('CF-Connecting-IP');
  if (!address) return unavailable();
  const upstream = new Request(backend, request);
  for (const name of [...upstream.headers.keys()]) {
    if (name === 'host' || name === 'forwarded' || name.startsWith('x-forwarded-')
      || name.startsWith('x-skillsmap-') || name.startsWith('cf-')) upstream.headers.delete(name);
  }
  upstream.headers.set('X-SkillsMap-Proxy-Secret', env.SKILLSMAP_PROXY_SECRET);
  upstream.headers.set('X-SkillsMap-Client-IP', address);
  try {
    // Do not retry writes/model calls. Following redirects could disclose credentials.
    const response = await fetcher(upstream, { redirect: 'manual' });
    if ((response.status >= 300 && response.status < 400)
      || /^(?:text\/html|application\/xhtml\+xml)(?:;|$)/i.test(response.headers.get('Content-Type') || '')) {
      // A misconfigured backend/static fallback is not a successful API response.
      await response.body?.cancel();
      return unavailable();
    }
    // Pass the stream through without buffering; host-only cookies bind to Pages.
    const result = new Response(response.body, response);
    result.headers.set('Cache-Control', 'no-store');
    result.headers.set('X-SkillsMap-Edge', 'pages');
    return result;
  } catch { return unavailable(); }
}

export function onRequest(context) {
  return proxyRequest(context.request, context.env);
}
