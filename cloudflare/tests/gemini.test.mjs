import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../worker.mjs';

test('Gemini API and namespaced images are independent from GPT and Anima', async () => {
  const seen = [];
  const payload = { id: 'gemini-example', model: { id: 'gemini-nano-banana-3', version: 'nano-banana-3' }, prompt: { ja: 'すっきりした純黒インク線' } };
  const env = { ASSETS: { async fetch(request) {
    const path = new URL(request.url).pathname; seen.push(path);
    if (path === '/_data/styles/gemini-nano-banana-3/gemini-example.json') return Response.json({ ja: payload, en: payload });
    if (path === '/files/gemini-nano-banana-3/gemini-example/a.jpg') return new Response(new Uint8Array([255, 216, 255, 217]));
    if (path === '/_data/tree/ja-gemini-nano-banana-3.json') return Response.json({ version: 1, nodes: [{ id: 'gemini-example' }], model: { id: 'gemini-nano-banana-3' } });
    return new Response('missing', { status: 404 });
  } } };
  const get = (path, init) => worker.fetch(new Request('https://preview.example' + path, init), env);
  const style = await get('/v1/styles/gemini-example?model=gemini-nano-banana-3&lang=en');
  assert.equal(style.status, 200);
  assert.deepEqual(await style.json(), payload);
  assert.equal((await get('/v1/styles/gemini-example')).status, 404);
  assert.equal((await get('/v1/styles/gemini-example?model=anima-turbo')).status, 404);
  assert.equal((await get('/v1/styles/gpt-example?model=gemini-nano-banana-3')).status, 404);
  const tree = await get('/v1/tree?model=gemini-nano-banana-3');
  assert.equal(tree.status, 200);
  assert.equal((await tree.json()).model.id, 'gemini-nano-banana-3');
  const image = await get('/files/gemini-nano-banana-3/gemini-example/a.jpg', { headers: { Cookie: 'manga_model=gpt-image' } });
  assert.equal(image.status, 200);
  assert.equal(image.headers.get('Content-Type'), 'image/jpeg');
  assert.equal(image.headers.get('Cache-Control'), 'public, max-age=31536000, immutable');
  assert.equal((await get('/files/gemini-nano-banana-3/gemini-example/a.jpg?model=anima-turbo')).status, 404);
  assert.equal((await get('/files/gemini-nano-banana-3/gemini-example/a.jpg?model=gpt-image')).status, 404);
  assert.ok(seen.includes('/_data/styles/gemini-nano-banana-3/gemini-example.json'));
});

test('Gemini routes and cross-model style isolation never leak between Anima and Gemini', async () => {
  const meta = {
    roots: ['shonen'], topics: {}, facets: {},
    visible: ['gpt-example', 'anima-example', 'gemini-example'],
    model_visible: { 'gpt-image': ['gpt-example'], 'anima-turbo': ['anima-example'], 'gemini-nano-banana-3': ['gemini-example'] },
    model_roots: { 'gpt-image': ['shonen'], 'anima-turbo': ['shonen', 'other'], 'gemini-nano-banana-3': ['shonen', 'other'] },
  };
  const env = { ASSETS: { async fetch(request) {
    const path = new URL(request.url).pathname;
    if (path === '/_data/routes.json') return Response.json(meta);
    if (path === '/_data/gallery/ja-gemini-nano-banana-3.html') return new Response('GEMINI GALLERY');
    if (path === '/_data/error/ja-gemini-nano-banana-3.html') return new Response('GEMINI NOT FOUND');
    if (path === '/_data/error/ja-anima-turbo.html') return new Response('ANIMA NOT FOUND');
    if (path === '/_data/pages/gemini-example.json') return Response.json({ ja: { 'gemini-nano-banana-3': { ja: 'GEMINI DETAIL JA' } } });
    return new Response('missing', { status: 404 });
  } } };
  const get = (path, init) => worker.fetch(new Request('https://preview.example' + path, init), env);
  assert.equal((await get('/n/other?model=gemini-nano-banana-3')).status, 200);
  assert.equal((await get('/styles/gemini-example?model=gemini-nano-banana-3')).status, 200);
  assert.equal((await get('/styles/gemini-example?model=anima-turbo')).status, 404);
  assert.equal((await get('/styles/anima-example?model=gemini-nano-banana-3')).status, 404);
  const cookieRes = await get('/search', { headers: { Cookie: 'manga_model=gemini-nano-banana-3' } });
  assert.equal(cookieRes.status, 200);
  assert.equal(await cookieRes.text(), 'GEMINI GALLERY');
});

test('Sharded detail pages resolve via FNV-1a bucket when routes.page_shards is set', async () => {
  const seen = [];
  const meta = {
    roots: ['shonen'], topics: {}, facets: {}, page_shards: 256,
    visible: ['gemini-example'],
    model_visible: { 'gpt-image': [], 'gemini-nano-banana-3': ['gemini-example'] },
    model_roots: { 'gpt-image': ['shonen'], 'gemini-nano-banana-3': ['shonen'] },
  };
  let h = 2166136261;
  for (let i = 0; i < 'gemini-example'.length; i++) h = Math.imul(h ^ 'gemini-example'.charCodeAt(i), 16777619) >>> 0;
  const bucket = (h & 255).toString(16).padStart(2, '0');
  const env = { ASSETS: { async fetch(request) {
    const path = new URL(request.url).pathname; seen.push(path);
    if (path === '/_data/routes.json') return Response.json(meta);
    if (path === `/_data/page-shards/${bucket}.json`) {
      return Response.json({ 'gemini-example': { ja: { 'gemini-nano-banana-3': { ja: 'SHARDED GEMINI JA' } } } });
    }
    if (path === '/_data/error/ja-gemini-nano-banana-3.html') return new Response('NOT FOUND');
    return new Response('missing', { status: 404 });
  } } };
  const res = await worker.fetch(new Request('https://preview.example/styles/gemini-example?model=gemini-nano-banana-3'), env);
  assert.equal(res.status, 200);
  assert.equal(await res.text(), 'SHARDED GEMINI JA');
  assert.ok(seen.includes(`/_data/page-shards/${bucket}.json`));
  assert.ok(!seen.includes('/_data/pages/gemini-example.json'));
});
