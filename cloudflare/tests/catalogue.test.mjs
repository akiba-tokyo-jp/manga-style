import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
const entry = new URL('../site/catalogue.mjs', import.meta.url);
test('static gallery preserves category, topic, AND-search, facets and pagination semantics', async () => {
  assert.ok(existsSync(entry), 'static gallery filtering is not implemented');
  const { selectPage } = await import(entry);
  const record = (id, level, chain, hay, features = {}) => ({ id, level, chain, features, labels: { ja: { hay }, en: { hay } } });
  const index = { casefold: { 'ß': 'ss' }, page_size: 2, facets: { expression: [['mono'], ['color']], line: [['thin']] }, records: [
    record('genre', 1, ['genre'], 'genre'), record('topic', 2, ['genre', 'topic'], 'topic'),
    record('style', 3, ['genre', 'topic', 'style'], 'strasse cute ink', { line: ['thin'], expression: ['mono'] }),
    record('other', 3, ['genre', 'topic', 'other'], 'cute color', { expression: ['color'] }),
  ] };
  assert.deepEqual(selectPage(index, new URLSearchParams(), 'ja').ids, ['genre', 'style']);
  assert.deepEqual(selectPage(index, new URLSearchParams('topic=topic'), 'en').ids, ['topic', 'style']);
  assert.deepEqual(selectPage(index, new URLSearchParams('q=STRAßE+ink&line=thin'), 'en').ids, ['style']);
  assert.deepEqual(selectPage(index, new URLSearchParams('expression=color'), 'ja').ids, ['other']);
  assert.equal(selectPage(index, new URLSearchParams('page=9999'), 'ja').page, 2);
  assert.throws(() => selectPage(index, new URLSearchParams('root=bad'), 'ja'));
  assert.throws(() => selectPage(index, new URLSearchParams('line=bad'), 'ja'));
  assert.throws(() => selectPage(index, new URLSearchParams('page=1e3'), 'ja'));
});

test('model-scoped gallery never mixes Anima and GPT records', async () => {
  const { selectPage } = await import(entry);
  const record = (id, level, chain, model) => ({ id, level, chain, model, features: { expression: ['mono'] }, labels: { ja: { hay: id }, en: { hay: id } } });
  const index = { casefold: {}, page_size: 48, facets: { expression: [['mono']] }, records: [
    record('shonen', 1, ['shonen']), record('gpt-style', 3, ['shonen', 'gpt-style']),
    record('anima-example', 3, ['shonen', 'anima-example'], 'anima-turbo'),
  ] };
  assert.deepEqual(selectPage(index, new URLSearchParams('model=anima-turbo'), 'ja').ids, ['anima-example']);
  assert.deepEqual(selectPage(index, new URLSearchParams('model=anima-turbo&root=shonen&expression=mono'), 'en').ids, ['anima-example']);
  assert.deepEqual(selectPage(index, new URLSearchParams(), 'ja').ids, ['shonen', 'gpt-style']);
});

test('Anima-only extra category is filterable without adding a GPT root or card', async () => {
  const { selectPage } = await import(entry);
  const record = (id, level, chain, model) => ({ id, level, chain, model, features: {}, labels: { ja: { hay: id }, en: { hay: id } } });
  const index = { casefold: {}, page_size: 48, facets: {}, model_roots: { 'gpt-image': ['shonen'], 'anima-turbo': ['shonen', 'other'] }, records: [
    record('shonen', 1, ['shonen']), record('gpt-style', 3, ['shonen', 'gpt-style']),
    record('anima-other', 3, ['other', 'anima-other'], 'anima-turbo'),
  ] };
  assert.deepEqual(selectPage(index, new URLSearchParams('model=anima-turbo&root=other'), 'ja').ids, ['anima-other']);
  assert.deepEqual(selectPage(index, new URLSearchParams('model=anima-turbo'), 'en').ids, ['anima-other']);
  assert.throws(() => selectPage(index, new URLSearchParams('root=other'), 'ja'));
  assert.deepEqual(selectPage(index, new URLSearchParams(), 'ja').roots, ['shonen']);
});

test('model-scoped gallery isolates GPT, Anima and Gemini records cleanly', async () => {
  const { selectPage } = await import(entry);
  const record = (id, level, chain, model) => ({ id, level, chain, model, features: { expression: ['mono'] }, labels: { ja: { hay: id }, en: { hay: id } } });
  const index = {
    casefold: {}, page_size: 48, facets: { expression: [['mono']] },
    model_roots: { 'gpt-image': ['shonen'], 'anima-turbo': ['shonen', 'other'], 'gemini-nano-banana-3': ['shonen', 'other'] },
    records: [
      record('shonen', 1, ['shonen']), record('gpt-style', 3, ['shonen', 'gpt-style']),
      record('anima-example', 3, ['shonen', 'anima-example'], 'anima-turbo'),
      record('gemini-example', 3, ['shonen', 'gemini-example'], 'gemini-nano-banana-3'),
      record('gemini-other', 3, ['other', 'gemini-other'], 'gemini-nano-banana-3'),
    ],
  };
  assert.deepEqual(selectPage(index, new URLSearchParams('model=gemini-nano-banana-3'), 'ja').ids, ['gemini-example', 'gemini-other']);
  assert.deepEqual(selectPage(index, new URLSearchParams('model=gemini-nano-banana-3&root=shonen&expression=mono'), 'en').ids, ['gemini-example']);
  assert.deepEqual(selectPage(index, new URLSearchParams('model=gemini-nano-banana-3&root=other'), 'ja').ids, ['gemini-other']);
  assert.deepEqual(selectPage(index, new URLSearchParams('model=anima-turbo'), 'ja').ids, ['anima-example']);
  assert.deepEqual(selectPage(index, new URLSearchParams(), 'ja').ids, ['shonen', 'gpt-style']);
});

test('GPT level-2 topics do not leak into flat Gemini or Anima galleries', async () => {
  const { selectPage } = await import(entry);
  const record = (id, level, chain, model) => ({ id, level, chain, model, features: {}, labels: { ja: { hay: id }, en: { hay: id } } });
  const index = {
    casefold: {}, page_size: 48, facets: {},
    model_roots: { 'gpt-image': ['shonen'], 'gemini-nano-banana-3': ['shonen'] },
    records: [
      record('shonen', 1, ['shonen']),
      record('shonen-battle', 2, ['shonen', 'shonen-battle']),
      record('shonen-battle-style', 3, ['shonen', 'shonen-battle', 'shonen-battle-style']),
      record('gemini-shonen-style', 3, ['shonen', 'gemini-shonen-style'], 'gemini-nano-banana-3'),
    ],
  };
  assert.deepEqual(selectPage(index, new URLSearchParams('topic=shonen-battle'), 'ja').ids, ['shonen-battle', 'shonen-battle-style']);
  assert.deepEqual(selectPage(index, new URLSearchParams('model=gemini-nano-banana-3'), 'ja').topics, {});
  assert.throws(() => selectPage(index, new URLSearchParams('model=gemini-nano-banana-3&topic=shonen-battle'), 'ja'), /unknown topic/);
});
