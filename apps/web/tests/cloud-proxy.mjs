import assert from 'node:assert/strict';
import { test } from 'node:test';
import { proxyRequest } from '../functions/api/[[path]].js';

const secret = 'synthetic-edge-secret-32-characters-long';
const env = { SKILLSMAP_BACKEND_ORIGIN: 'https://synthetic.up.railway.app', SKILLSMAP_PROXY_SECRET: secret };
function request(path = '/api/v1/auth/session', init = {}) {
  return new Request('https://synthetic.pages.dev' + path, {
    ...init, headers: { 'CF-Connecting-IP': '203.0.113.7', ...init.headers },
  });
}

test('preserves writes/cookies/CSRF and replaces spoofed forwarding headers', async () => {
  const response = await proxyRequest(request('/api/v1/goals?cursor=a%2Fb', {
    method: 'POST', body: '{"title":"合成目标"}',
    headers: { Origin: 'https://synthetic.pages.dev', 'Content-Type': 'application/json',
      Cookie: 'skillsmap_session=synthetic', 'X-CSRF-Token': 'synthetic-csrf',
      'X-SkillsMap-Proxy-Secret': 'attacker', 'X-SkillsMap-Client-IP': '127.0.0.1',
      'X-Forwarded-For': '127.0.0.1', Forwarded: 'for=127.0.0.1' },
  }), env, async (upstream, options) => {
    assert.equal(upstream.url, 'https://synthetic.up.railway.app/api/v1/goals?cursor=a%2Fb');
    assert.equal(upstream.method, 'POST');
    assert.equal(await upstream.text(), '{"title":"合成目标"}');
    for (const name of ['cookie', 'x-csrf-token', 'origin']) assert.ok(upstream.headers.get(name));
    assert.equal(upstream.headers.get('x-skillsmap-proxy-secret'), secret);
    assert.equal(upstream.headers.get('x-skillsmap-client-ip'), '203.0.113.7');
    assert.equal(upstream.headers.get('x-forwarded-for'), null);
    assert.equal(upstream.headers.get('forwarded'), null);
    assert.equal(options.redirect, 'manual');
    return new Response('{"ok":true}', { headers: {
      'Set-Cookie': 'skillsmap_session=new; HttpOnly; Secure; SameSite=Strict; Path=/',
    } });
  });
  assert.match(response.headers.get('set-cookie'), /HttpOnly; Secure; SameSite=Strict/);
  assert.doesNotMatch(response.headers.get('set-cookie'), /Domain=/i);
  assert.equal(response.headers.get('cache-control'), 'no-store');
  assert.equal(response.headers.get('x-skillsmap-edge'), 'pages');
});

test('SSE passes the first chunk before completion and propagates stream cancellation', async () => {
  let controller;
  let cancelled = false;
  const body = new ReadableStream({
    start(value) { controller = value; value.enqueue(new TextEncoder().encode('data: first\n\n')); },
    cancel() { cancelled = true; },
  });
  const response = await proxyRequest(request('/api/v1/agent/stream'), env,
    async () => new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }));
  const reader = response.body.getReader();
  assert.equal(new TextDecoder().decode((await reader.read()).value), 'data: first\n\n');
  controller.enqueue(new TextEncoder().encode('data: second\n\n'));
  assert.equal(new TextDecoder().decode((await reader.read()).value), 'data: second\n\n');
  await reader.cancel();
  assert.equal(cancelled, true);
});

test('does not retry requests or disclose credentials on errors and redirects', async () => {
  for (const mode of ['throw', 'redirect', 'denied']) {
    let calls = 0;
    const response = await proxyRequest(request(), env, async () => {
      calls++;
      if (mode === 'throw') throw new Error(secret);
      return mode === 'redirect' ? new Response('', { status: 302, headers: { Location: 'https://attacker.invalid/' } })
        : new Response('{"code":"UNAUTHENTICATED"}', { status: 401 });
    });
    assert.equal(calls, 1);
    assert.equal(response.status, mode === 'denied' ? 401 : 503);
    assert.doesNotMatch(await response.text(), new RegExp(secret));
    assert.equal(response.headers.get('location'), null);
  }
});

test('missing/unsafe configuration and non-API routes never make an upstream call', async () => {
  for (const values of [{}, { ...env, SKILLSMAP_PROXY_SECRET: 'short' },
    { ...env, SKILLSMAP_BACKEND_ORIGIN: 'http://localhost:8000' },
    { ...env, SKILLSMAP_BACKEND_ORIGIN: 'https://user:pass@example.test' },
    { ...env, SKILLSMAP_BACKEND_ORIGIN: 'https://example.test/other' },
    { ...env, SKILLSMAP_BACKEND_ORIGIN: 'https://synthetic.pages.dev' },
    { ...env, SKILLSMAP_PROXY_SECRET: secret + '\ninvalid-header' },
    { ...env, SKILLSMAP_PROXY_SECRET: '无效密钥'.repeat(20) }]) {
    const response = await proxyRequest(request(), values, () => { throw new Error('must not fetch'); });
    assert.equal(response.status, 503);
  }
  assert.equal((await proxyRequest(request('/other'), env, () => assert.fail())).status, 503);
  assert.equal((await proxyRequest(new Request('https://synthetic.pages.dev/api'), env, () => assert.fail())).status, 503);
});

test('HTML fallbacks and gateway pages become JSON failures without automatic retry', async () => {
  for (const contentType of ['text/html; charset=utf-8', 'application/xhtml+xml']) {
    let calls = 0;
    const response = await proxyRequest(request('/api/v1/health'), env, async () => {
      calls++;
      return new Response('<!doctype html><title>wrong static site</title>', {
        headers: { 'Content-Type': contentType },
      });
    });
    assert.equal(calls, 1);
    assert.equal(response.status, 503);
    assert.match(response.headers.get('content-type'), /application\/json/);
    assert.equal(response.headers.get('x-skillsmap-edge'), 'pages');
    assert.equal((await response.json()).code, 'JOB_FAILED');
  }
  const markdown = await proxyRequest(request('/api/v1/export'), env,
    async () => new Response('# Synthetic export', { headers: { 'Content-Type': 'text/markdown' } }));
  assert.equal(await markdown.text(), '# Synthetic export');
});
