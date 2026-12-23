"""Verified, model-specific Gemini (Nano Banana 3) content. Private generation state is never exported."""
from __future__ import annotations
import copy
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile
from PIL import Image

from anima_catalog import CATEGORIES, EXTRA_CATEGORIES, FACETS, REPOSITORY, SHA, require

MODEL = 'gemini-nano-banana-3'
DISPLAY_NAME = 'Gemini (Nano Banana 3)'
MODEL_VERSION = 'nano-banana-3'
PROVIDER = 'antigravity'
ID = re.compile(r'gemini-[a-z0-9]+(?:-[a-z0-9]+)*\Z')
JOB_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z')


def read_manifest(path):
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    require(isinstance(value, dict) and value.get('schema') == 2 and value.get('repository') == REPOSITORY, 'Invalid Gemini manifest')
    require(isinstance(value.get('bundles'), list) and isinstance(value.get('entries'), list), 'Invalid Gemini lists')
    archived = value.get('archived_entries', [])
    require(isinstance(archived, list), 'Invalid Gemini archived_entries')
    return value


def load_catalog(path, archive_dir):
    manifest = read_manifest(path)
    members = {}
    for bundle in manifest['bundles']:
        name = bundle.get('asset', '')
        require(isinstance(name, str) and re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.zip', name), 'Unsafe Gemini archive')
        require(isinstance(bundle.get('sha256'), str) and SHA.fullmatch(bundle['sha256']), 'Invalid archive SHA')
        archive = Path(archive_dir) / name
        require(not archive.is_symlink() and archive.stat().st_size <= 64 * 1024 * 1024, 'Unsafe Gemini archive file')
        raw = archive.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == bundle['sha256'], 'Gemini archive SHA mismatch')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            require(sum(i.file_size for i in z.infolist()) <= 128 * 1024 * 1024, 'Gemini archive expands too far')
            for info in z.infolist():
                require(re.fullmatch(r'gemini-[a-z0-9]+(?:-[a-z0-9]+)*/[0-9a-f]{64}\.(?:png|jpg)', info.filename) and info.filename not in members, 'Unsafe or duplicate Gemini member')
                require(info.file_size <= 25 * 1024 * 1024 and (info.external_attr >> 16) & 0o170000 != 0o120000, 'Unsafe Gemini member type/size')
                members[info.filename] = z.read(info)
    rows = []
    seen = set()
    used = set()
    for source in manifest['entries']:
        require(isinstance(source, dict), 'Invalid Gemini entry')
        entry = copy.deepcopy(source)
        sid = entry.get('id', '')
        require(isinstance(sid, str) and ID.fullmatch(sid) and sid not in seen, 'Invalid or duplicate Gemini id')
        seen.add(sid)
        require(entry.get('category') in CATEGORIES, 'Unknown Gemini category')
        if entry['category'] == 'other':
            require(entry.get('reference_context') == 'adult-manga' and entry.get('sample_content') == 'non-explicit-fully-clothed-adult', 'Other entries require explicit adult-reference/nonsexual-sample classification')
        require(entry.get('model_version') == MODEL_VERSION, 'Unverified Gemini model')
        for field in ('title', 'summary', 'limitations'):
            require(isinstance(entry.get(field), dict) and all(isinstance(entry[field].get(lang), str) and entry[field][lang] for lang in ('ja', 'en')), 'Missing bilingual Gemini description')
        from urllib.parse import urlsplit
        references = entry.get('references', [])
        require(isinstance(references, list), 'Invalid Gemini reference list')
        for reference in references:
            require(isinstance(reference, dict) and isinstance(reference.get('title'), str) and isinstance(reference.get('url'), str), 'Invalid Gemini reference')
            url = urlsplit(reference['url'])
            require(url.scheme == 'https' and url.hostname and not url.username and not url.password, 'Unsafe Gemini reference URL')
        prompt = entry.get('prompt')
        require(isinstance(prompt, dict) and set(prompt) == {'ja'} and isinstance(prompt['ja'], str) and prompt['ja'].strip(), 'Gemini requires exact Japanese-only prompts')
        require(isinstance(entry.get('features'), dict) and set(entry['features']) == set(FACETS), 'Invalid Gemini facets')
        for key, values in entry['features'].items():
            require(isinstance(values, list) and all(v in FACETS[key] for v in values), 'Unknown Gemini facet value')
        samples = entry.get('samples')
        require(isinstance(samples, list) and len(samples) == 2, 'Gemini requires two original samples')
        require(all(isinstance(s, dict) for s in samples) and [s.get('role') for s in samples] == ['mixed-gender', 'showcase'], 'Required sample roles/order missing')
        require(len({s.get('native_job_id') for s in samples}) == 2 and len({s.get('sha256') for s in samples}) == 2, 'Two independent original generations required')
        for sample in samples:
            sprompt = sample.get('prompt')
            require(isinstance(sprompt, dict) and set(sprompt) == {'ja'} and isinstance(sprompt['ja'], str) and sprompt['ja'].strip(), 'Gemini requires exact Japanese-only prompts')
            require(entry['prompt']['ja'] in sprompt['ja'], 'Sample omits the exact shared style recipe')
            review = sample.get('visual_review')
            require(isinstance(review, dict) and review.get('status') == 'self-reviewed' and review.get('sha256') == sample.get('sha256'), 'Missing hash-bound visual review')
            observation = review.get('observation')
            require(isinstance(observation, dict) and all(isinstance(observation.get(lang), str) and observation[lang].strip() for lang in ('ja', 'en')), 'Missing per-image observations')
            reported = sample.get('reported_settings', {})
            requested = sample.get('requested_settings', {})
            negative = requested.get('negative_prompt')
            require(negative is None, 'Gemini does not accept negative prompts')
            require(reported.get('mode') == 'text2img' and not requested.get('references_used') and not requested.get('source_images_used'), 'Gemini examples must be prompt-only; image conditioning is not allowed')
            require(reported.get('model') == entry['model_version'] and requested.get('model') == entry['model_version'] and reported.get('provider') == PROVIDER, 'Gemini provenance model mismatch')
            require(isinstance(sample.get('native_job_id'), str) and JOB_ID.fullmatch(sample['native_job_id']) and reported.get('native_job_id') == sample['native_job_id'], 'Missing native generation job')
            # Verify unmodified original (PNG or JPEG) and 384x512 JPEG thumbnail.
            orig_digest = sample.get('sha256', '')
            orig_name = sample.get('file', '')
            require(isinstance(orig_digest, str) and SHA.fullmatch(orig_digest) and orig_name in (orig_digest + '.png', orig_digest + '.jpg'), 'Unsafe or unpinned Gemini image')
            orig_kind = 'PNG' if orig_name.endswith('.png') else 'JPEG'
            for file_key, sha_key, kind, expected_size in (
                ('file', 'sha256', orig_kind, (sample.get('width'), sample.get('height'))),
                ('thumb', 'thumb_sha256', 'JPEG', (384, 512)),
            ):
                digest = sample.get(sha_key, '')
                name = sample.get(file_key, '')
                ext = '.png' if kind == 'PNG' else '.jpg'
                require(isinstance(digest, str) and SHA.fullmatch(digest) and name == digest + ext, 'Unsafe or unpinned Gemini image')
                member = sid + '/' + name
                require(member in members, 'Missing Gemini image')
                used.add(member)
                data = members[member]
                require(hashlib.sha256(data).hexdigest() == digest, 'Gemini image SHA mismatch')
                try:
                    with Image.open(io.BytesIO(data)) as image:
                        require(image.format == kind and image.size == expected_size, 'Unexpected Gemini image format/size')
                        image.verify()
                except (OSError, SyntaxError) as exc:
                    raise ValueError('Invalid Gemini image') from exc
                sample['image_bytes' if file_key == 'file' else 'thumb_bytes'] = data
        entry['samples'] = samples
        entry['sample'] = samples[0]
        entry['image_bytes'] = samples[0]['image_bytes']
        entry['thumb_bytes'] = samples[0]['thumb_bytes']
        rows.append(entry)
    archived_used = set()
    for archived in manifest.get('archived_entries', []):
        require(isinstance(archived, dict), 'Invalid archived Gemini entry')
        sid = archived.get('id', '')
        require(isinstance(sid, str) and ID.fullmatch(sid) and sid not in seen, 'Invalid or duplicate archived Gemini id')
        seen.add(sid)
        curation = archived.get('curation')
        require(isinstance(curation, dict) and curation.get('status') == 'archived'
                and isinstance(curation.get('reasons'), list) and len(curation['reasons']) > 0,
                'Archived Gemini entry requires non-empty curation reasons')
        samples = archived.get('samples')
        require(isinstance(samples, list) and len(samples) == 2, 'Archived Gemini entry requires two original samples')
        for sample in samples:
            orig_name = sample.get('file', '')
            orig_ext = '.png' if orig_name.endswith('.png') else '.jpg'
            for file_key, sha_key, ext in (('file', 'sha256', orig_ext), ('thumb', 'thumb_sha256', '.jpg')):
                digest = sample.get(sha_key, '')
                name = sample.get(file_key, '')
                require(isinstance(digest, str) and SHA.fullmatch(digest) and name == digest + ext, 'Unsafe archived Gemini image')
                member = sid + '/' + name
                require(member in members and member not in used and member not in archived_used, 'Missing or duplicate archived Gemini image')
                require(hashlib.sha256(members[member]).hexdigest() == digest, 'Archived Gemini image SHA mismatch')
                archived_used.add(member)
    require(set(members) == (used | archived_used), 'Unreferenced Gemini assets are not publishable')
    return rows


def add_to_export(stage, rows, store, main, write, image_records):
    """Add independent Gemini projections inside the exporter's atomic staging tree."""
    if not rows:
        return
    from app.catalogue import FACETS as UI_FACETS, MODELS, TEXT, model_url
    from app.ui import UI
    stage = Path(stage)
    index = json.loads((stage / '_public/catalogue.json').read_text(encoding='utf-8'))
    routes = json.loads((stage / '_data/routes.json').read_text(encoding='utf-8'))
    require(not any(row['id'] in routes['visible'] for row in rows), 'Gemini/existing identifier collision')
    gpt_visible = list(routes.get('model_visible', {}).get('gpt-image', routes['visible']))
    gemini_roots = list(routes['roots'])
    gemini_roots.extend(sid for sid in EXTRA_CATEGORIES if any(row['category'] == sid for row in rows))
    model_roots = dict(routes.get('model_roots') or {'gpt-image': list(routes['roots'])})
    model_roots[MODEL] = gemini_roots
    routes['model_roots'] = model_roots
    index['model_roots'] = copy.deepcopy(routes['model_roots'])
    category_labels = dict(index.get('category_labels') or {})
    category_labels[MODEL] = {sid: EXTRA_CATEGORIES[sid] for sid in gemini_roots if sid in EXTRA_CATEGORIES}
    index['category_labels'] = category_labels

    def category_title(sid, lang):
        return EXTRA_CATEGORIES[sid][lang] if sid in EXTRA_CATEGORIES else store.title(sid, lang)

    def image_url(row, key, sample=None):
        return main.SITE_ORIGIN + '/files/' + MODEL + '/' + row['id'] + '/' + (row['sample'] if sample is None else sample)[key]

    def context(lang, path, title):
        other = 'en' if lang == 'ja' else 'ja'
        ctx = main.base_ctx(lang, False, model_url(path, other, False, MODEL), title, [])
        ctx.update(
            newui=TEXT[lang],
            active_model=MODEL,
            model_info={**MODELS[MODEL], 'status': 'available'},
            home_url=model_url('/', lang, False, MODEL),
            search_url=model_url('/search', lang, False, MODEL),
            api_guide_url=model_url('/api', lang, False, MODEL),
            model_tabs=[{**model, 'active': model['id'] == MODEL, 'url': model_url('/search', lang, False, model['id'])} for model in MODELS.values()],
        )
        return ctx

    for row in rows:
        sid = row['id']
        sample = row['sample']
        root = row['category']
        require(root in gemini_roots, 'Gemini category is not publicly visible')
        for current in row['samples']:
            for key, body in (('file', current['image_bytes']), ('thumb', current['thumb_bytes'])):
                path = 'files/' + MODEL + '/' + sid + '/' + current[key]
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                image_records['/' + path] = {'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body)}
        payloads = {}
        pages = {}
        labels = {}
        for lang in UI:
            title = row['title'][lang]
            summary = row['summary'][lang]
            payload = {
                'id': sid,
                'path': [],
                'level': 1,
                'category': root,
                'title': title,
                'summary': summary,
                'expression': row['features']['expression'][0],
                'model': {'id': MODEL, 'version': row['model_version']},
                'prompt': row['prompt'],
                'avoid': [],
                'samples': [
                    {
                        'subject': s.get('role', 'example'),
                        'url': image_url(row, 'file', s),
                        'prompt': s['prompt'],
                    }
                    for s in row['samples']
                ],
                'reference': 0,
                'children': [],
                'comparisons': [],
                'version': row.get('version', 1),
                'updated_at': row.get('updated_at'),
                'license': {'generated': True, 'artist_names': False, 'terms': main.LICENSE_TERMS},
                'references': row.get('references', []),
            }
            payloads[lang] = payload
            if root == 'other':
                payload.update(reference_context=row['reference_context'], sample_content=row['sample_content'])
            ctx = context(lang, '/styles/' + sid, title)
            ctx.update(
                entry=row,
                title=title,
                summary=summary,
                limitation=row['limitations'][lang],
                sample_views=[{'sample': s, 'url': image_url(row, 'file', s)} for s in row['samples']],
                sample=sample,
                prompt_lang='ja',
                show_negative=False,
                style_text=row['prompt']['ja'],
                full_prompt=sample['prompt']['ja'],
                api_url=main.SITE_ORIGIN + '/v1/styles/' + sid + '?model=' + MODEL,
                genko_url='genko://use-style?id=' + sid + '&model=' + MODEL,
                copy_prefix=DISPLAY_NAME + ' / ' + category_title(root, lang) + ' / ' + sid,
                category_notice=(((( '成人向け漫画の描法を参考にした別枠です。見本は成人の着衣・非露骨な表現です。' if lang == 'ja' else 'A separate adult-manga drawing-reference category. Samples show fully clothed adults in non-explicit scenes.')) if root == 'other' else None)),
            )
            rendered = main.env.get_template('anima_style.html').render(**ctx)
            pages[lang] = {MODEL: {'en': rendered, 'ja': rendered}}
            labels[lang] = {
                'id': sid,
                'level': 3,
                'title': title,
                'summary': summary,
                'path': category_title(root, lang),
                'model_name': DISPLAY_NAME,
                'thumb_url': '/files/' + MODEL + '/' + sid + '/' + sample['thumb'],
                'url': model_url('/styles/' + sid, lang, False, MODEL),
                'hay': ' '.join([sid, *row['title'].values(), *row['summary'].values(), row['prompt']['ja']]).casefold(),
            }
        write('_data/styles/' + MODEL + '/' + sid + '.json', payloads)
        write('_data/pages/' + sid + '.json', pages)
        index['records'].append({'id': sid, 'model': MODEL, 'level': 3, 'chain': [root, sid], 'look_group': False, 'features': row['features'], 'labels': labels})
    write('_public/catalogue.json', index)
    routes['visible'] += [r['id'] for r in rows]
    model_visible = dict(routes.get('model_visible') or {'gpt-image': gpt_visible})
    model_visible[MODEL] = [r['id'] for r in rows]
    routes['model_visible'] = model_visible
    routes['health']['gemini_styles'] = len(rows)
    write('_data/routes.json', routes)
    models = json.loads((stage / '_data/models.json').read_text(encoding='utf-8'))
    for model in models['models']:
        if model['id'] == MODEL:
            model.update(status='available', style_count=len(rows))
    write('_data/models.json', models)
    for lang in UI:
        tree = {
            'version': 1,
            'model': {'id': MODEL, 'name': DISPLAY_NAME, 'status': 'available'},
            'nodes': [
                {
                    'id': r['id'],
                    'parent': None,
                    'level': 1,
                    'category': r['category'],
                    'title': r['title'][lang],
                    'summary': r['summary'][lang],
                    'thumbnail_url': image_url(r, 'thumb'),
                    'path': [r['title'][lang]],
                }
                for r in rows
            ],
        }
        write('_data/tree/' + lang + '-' + MODEL + '.json', tree)
        ctx = context(lang, '/search', TEXT[lang]['heading'])
        roots = [{'id': sid, 'title': category_title(sid, lang), 'url': model_url('/n/' + sid, lang, False, MODEL)} for sid in gemini_roots]
        selected = {k: '' for k in ('root', 'topic', 'q', *UI_FACETS)}
        cards = [record['labels'][lang] for record in index['records'] if record.get('model') == MODEL]
        ctx.update(
            gallery_title=TEXT[lang]['heading'],
            registered_count=len(rows),
            model_ready=True,
            q='',
            selected=selected,
            roots=roots,
            topics=[],
            cards=cards,
            total=len(rows),
            page=1,
            pages=1,
            previous_url=None,
            next_url=None,
            clear_url=model_url('/search', lang, False, MODEL),
            topic_basic_url=None,
            category_basic_genko=None,
            facet_options={k: [{'value': v, 'label': ja if lang == 'ja' else en} for v, ja, en in options] for k, options in UI_FACETS.items()},
        )
        gallery = main.env.get_template('gallery.html').render(**ctx)
        gallery = gallery.replace('</head>', '<script type="module" src="/static/gallery.mjs"></script></head>')
        write('_data/gallery/' + lang + '-' + MODEL + '.html', gallery)
        guide_ctx = context(lang, '/api', DISPLAY_NAME + ' API')
        guide_ctx['example_id'] = rows[0]['id']
        guide_ctx['prompt_lang'] = 'ja'
        guide_ctx['show_negative'] = False
        write('_data/guide/' + lang + '-' + MODEL + '.html', main.env.get_template('anima_api.html').render(**guide_ctx))
