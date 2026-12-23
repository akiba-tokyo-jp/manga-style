"""Tests for Gemini (Nano Banana 3) 8-axis style schema, multimodal QA gate, and archived_entries curation."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tools/manga_catalog') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tools/manga_catalog'))

import gemini_catalog
import gemini_qa
import gemini_style_schema


class GeminiStyleSchemaAndQATests(unittest.TestCase):
    def test_all_shipped_blueprints_pass_strict_schema_and_benchmark_compilation(self):
        path = ROOT / 'content/gemini-nano-banana-3/style_blueprints.json'
        blueprints = gemini_style_schema.load_blueprints(path)
        self.assertGreaterEqual(len(blueprints), 10)
        categories = {bp['category'] for bp in blueprints}
        self.assertEqual(categories, {
            'shonen', 'shojo', 'seinen', 'josei', 'kodomo',
            'yonkoma', 'gag', 'essay', 'horror', 'gekiga',
        })
        for bp in blueprints:
            suite = gemini_qa.build_benchmark_suite(bp)
            self.assertIn(suite['style_prompt'], suite['mixed-gender'])
            self.assertIn(suite['style_prompt'], suite['showcase'])
            self.assertEqual(gemini_style_schema.detect_scene_contamination(suite['style_prompt']), [])
            self.assertEqual(gemini_style_schema.check_ip_hygiene(suite['style_prompt']), [])
            self.assertNotIn('立ち絵', suite['mixed-gender'])
            self.assertNotIn('立ち絵', suite['showcase'])

    def test_schema_rejects_scene_contamination_portal_urls_ip_names_and_tachie(self):
        path = ROOT / 'content/gemini-nano-banana-3/style_blueprints.json'
        base_bp = copy.deepcopy(json.loads(path.read_text(encoding='utf-8'))['blueprints'][0])

        contaminated = copy.deepcopy(base_bp)
        contaminated['morphology']['tonal_and_bg_rule'] = '背景は校舎の渡り廊下と教室の窓を定規線で描く'
        self.assertTrue(any('contamination' in e for e in gemini_style_schema.validate_blueprint(contaminated)))

        portal_ref = copy.deepcopy(base_bp)
        portal_ref['source_observation']['references'] = [{'title': 'Portal top', 'url': 'https://shonenjumpplus.com/series'}]
        self.assertTrue(any('Portal-only' in e for e in gemini_style_schema.validate_blueprint(portal_ref)))

        ip_leak = copy.deepcopy(base_bp)
        ip_leak['summary']['ja'] = '手塚風の丸い線で描く漫画描法'
        self.assertTrue(any('禁止固有名詞' in e for e in gemini_style_schema.validate_blueprint(ip_leak)))

        with self.assertRaisesRegex(ValueError, '立ち絵'):
            gemini_style_schema.compile_sample_prompt(base_bp, '男女2人が並んで立つ全身立ち絵')

    def test_qa_detects_color_swap_clones_and_painterly_ai_illustrations(self):
        vermilion = '細Gペン主線と標準7頭身の少年漫画描法。黒ベタと朱赤2色刷りの巻頭カラーで爽快に仕上げる。背景は校舎屋上を朱赤1色フラット塗りで描く。コマ枠・吹き出しなし。'
        cobalt = '細Gペン主線と標準7頭身の少年漫画描法。黒ベタとコバルトブルー2色刷りの巻頭カラーで爽快に仕上げる。背景は駅デッキをコバルト1色フラット塗りで描く。コマ枠・吹き出しなし。'
        distinct_gag = '網点トーンを使わず、毛筆のヨレたフリーハンド線と小さな点目・下ぶくれ輪郭・5頭身の猫背体型でとぼけた間を描く戯画調白黒原稿。コマ枠・吹き出しなし。'

        self.assertGreater(gemini_qa.skeleton_similarity(vermilion, cobalt), 0.80)
        self.assertLess(gemini_qa.skeleton_similarity(vermilion, distinct_gag), 0.25)

        # Crisp 2D monochrome ink-and-paper synthetic page
        crisp = Image.new('RGB', (384, 512), (255, 255, 255))
        draw = ImageDraw.Draw(crisp)
        draw.rectangle((40, 40, 180, 300), fill=(0, 0, 0))
        for x in range(200, 340, 8):
            draw.line((x, 50, x, 450), fill=(0, 0, 0), width=2)
        buf_crisp = io.BytesIO()
        crisp.save(buf_crisp, 'PNG')

        # Smooth multi-hue continuous gradient synthetic painterly image
        painterly = Image.new('RGB', (384, 512))
        px = painterly.load()
        for y in range(512):
            for x in range(384):
                r = int(40 + 160 * (x / 383))
                g = int(50 + 140 * (y / 511))
                b = int(180 - 130 * ((x + y) / 894))
                px[x, y] = (r, g, b)
        buf_paint = io.BytesIO()
        painterly.save(buf_paint, 'PNG')

        m_crisp = gemini_qa.compute_image_metrics(buf_crisp.getvalue())
        m_paint = gemini_qa.compute_image_metrics(buf_paint.getvalue())
        self.assertLess(m_crisp['ai_painterly_score'], 0.25)
        self.assertGreater(m_paint['ai_painterly_score'], 0.60)

    def test_archived_entries_keep_zip_sha_accounting_while_excluding_from_public_export(self):
        sys.path.insert(0, str(ROOT / 'costlab-auth/manga'))
        from app.store import Store
        spec = importlib.util.spec_from_file_location('export_cloudflare', ROOT / 'tools/manga_catalog/export_cloudflare.py')
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        sha = lambda b: hashlib.sha256(b).hexdigest()

        def make_entry(z, sid, color_a, color_b, job_a, job_b):
            samples = []
            for role, color, job in (('mixed-gender', color_a, job_a), ('showcase', color_b, job_b)):
                a = io.BytesIO()
                Image.new('RGB', (756, 1344), color).save(a, 'JPEG')
                raw = a.getvalue()
                b = io.BytesIO()
                Image.new('RGB', (384, 512), color).save(b, 'JPEG')
                thumb = b.getvalue()
                fn = sha(raw) + '.jpg'
                tn = sha(thumb) + '.jpg'
                z.writestr(f'{sid}/{fn}', raw)
                z.writestr(f'{sid}/{tn}', thumb)
                samples.append({
                    'role': role, 'file': fn, 'sha256': sha(raw), 'width': 756, 'height': 1344,
                    'thumb': tn, 'thumb_sha256': sha(thumb),
                    'prompt': {'ja': f'{role}場面。強弱のある白黒Gペン線。'},
                    'native_job_id': job,
                    'requested_settings': {'model': 'nano-banana-3', 'aspect_ratio': 'portrait',
                                           'negative_prompt': None, 'references_used': [], 'source_images_used': []},
                    'reported_settings': {'model': 'nano-banana-3', 'provider': 'antigravity',
                                          'mode': 'text2img', 'native_job_id': job},
                    'visual_review': {'status': 'self-reviewed', 'sha256': sha(raw),
                                      'observation': {'ja': '確認済', 'en': 'Reviewed'}},
                })
            return {
                'id': sid, 'category': 'shonen',
                'title': {'ja': sid, 'en': sid},
                'summary': {'ja': '要約', 'en': 'Summary'},
                'features': {'expression': ['mono'], 'line': ['thick'], 'proportion': ['standard'], 'finish': ['solid']},
                'prompt': {'ja': '強弱のある白黒Gペン線。'},
                'model_version': 'nano-banana-3',
                'references': [{'title': 'Secret Ref Title', 'url': 'https://mechacomic.jp/books/112556'}],
                'limitations': {'ja': '再現範囲の注意メモ', 'en': 'Scope limitation note'},
                'samples': samples,
            }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'bundle-001.zip'
            with zipfile.ZipFile(archive, 'w') as z:
                active_entry = make_entry(
                    z, 'gemini-shonen-keep-mono', 'white', 'gray',
                    '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222',
                )
                dup_entry = make_entry(
                    z, 'gemini-shonen-duotone-dup-color', 'red', 'blue',
                    '33333333-3333-4333-8333-333333333333', '44444444-4444-4444-8444-444444444444',
                )
            dup_entry['curation'] = {
                'status': 'archived',
                'reasons': ['color_swap_duplicate'],
                'duplicate_of': 'gemini-shonen-keep-mono',
            }
            manifest = {
                'schema': 2,
                'repository': 'akiba-tokyo-jp/manga-style',
                'bundles': [{'tag': 'bundle-001', 'asset': archive.name, 'sha256': sha(archive.read_bytes())}],
                'entries': [active_entry],
                'archived_entries': [dup_entry],
            }
            cpath = root / 'catalog.json'
            cpath.write_text(json.dumps(manifest), encoding='utf-8')

            rows = gemini_catalog.load_catalog(cpath, root)
            self.assertEqual([r['id'] for r in rows], ['gemini-shonen-keep-mono'])

            # Missing curation reasons on archived entry must fail closed
            bad = copy.deepcopy(manifest)
            bad['archived_entries'][0]['curation']['reasons'] = []
            cpath.write_text(json.dumps(bad), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'curation reasons'):
                gemini_catalog.load_catalog(cpath, root)

            cpath.write_text(json.dumps(manifest), encoding='utf-8')
            store = Store(root / 'store', seed_dir=root / 'none', compare_dir=root / 'none')
            keep = store.chain('shonen-battle-chibi-comic')
            for nid in store.order:
                store.state['nodes'][nid]['published'] = nid in keep
            output = root / 'assets'
            receipt = exporter.export_store(store, output, gemini_catalog=cpath, archive_dir=root)
            self.assertEqual(receipt['gemini_styles'], 1)
            routes = json.loads((output / '_data/routes.json').read_text(encoding='utf-8'))
            self.assertEqual(routes['model_visible']['gemini-nano-banana-3'], ['gemini-shonen-keep-mono'])
            self.assertFalse((output / '_data/styles/gemini-nano-banana-3/gemini-shonen-duotone-dup-color.json').exists())

            pages = exporter.read_exported_page(output, 'gemini-shonen-keep-mono')
            detail_ja = pages['ja']['gemini-nano-banana-3']['ja']
            self.assertIn('再現範囲の注意メモ', detail_ja)
            self.assertIn('genko://use-style?id=gemini-shonen-keep-mono&amp;model=gemini-nano-banana-3', detail_ja)
            self.assertNotIn('Secret Ref Title', detail_ja)
            self.assertNotIn('https://mechacomic.jp/books/112556', detail_ja)

    def test_production_gemini_manifest_stays_curated_and_monochrome_led(self):
        manifest_path = ROOT / 'content/gemini-nano-banana-3/catalog.json'
        manifest = gemini_catalog.read_manifest(manifest_path)
        active = manifest['entries']
        archived = manifest.get('archived_entries', [])
        self.assertGreaterEqual(len(active) + len(archived), 310)
        self.assertGreaterEqual(len(active), 10)
        categories = {e['category'] for e in active}
        self.assertTrue(
            {'shonen', 'shojo', 'seinen', 'josei', 'kodomo',
             'yonkoma', 'gag', 'essay', 'horror', 'gekiga'}.issubset(categories),
            f'Missing core categories in active catalog: {categories}',
        )
        mono_count = sum(1 for e in active if e['features']['expression'][0] == 'mono')
        self.assertGreaterEqual(mono_count / len(active), 0.80, 'Active catalog regressed toward color bloat')
        for e in active:
            eid = e['id']
            prompt_ja = e['prompt']['ja']
            self.assertEqual(
                gemini_style_schema.detect_scene_contamination(prompt_ja), [],
                f'Scene/character contamination leaked into active entry: {eid}',
            )
            self.assertEqual(
                gemini_style_schema.check_ip_hygiene(prompt_ja), [],
                f'IP hygiene violation leaked into active entry: {eid}',
            )
            refs = e.get('references', [])
            self.assertTrue(refs, f'Missing references in active entry: {eid}')
            self.assertFalse(
                all(gemini_style_schema.is_portal_only_reference(r['url']) for r in refs),
                f'Portal-only references leaked into active entry: {eid}',
            )
            for s in e['samples']:
                self.assertNotIn(
                    '立ち絵', s['prompt']['ja'],
                    f'Tachie pose leaked into active entry sample: {eid}/{s["role"]}',
                )
            morph = gemini_style_schema.analyze_morphology_strength(prompt_ja)
            self.assertGreaterEqual(
                morph['anchor_count'], 2,
                f'Insufficient anti-AI morphology anchors in active entry: {eid}',
            )
            self.assertEqual(
                morph['boosters'], [],
                f'AI generic face boosters leaked into active entry: {eid}',
            )
            if e['features']['expression'][0] == 'color':
                score = e.get('curation', {}).get('metrics', {}).get('avg_ai_painterly_score', 0.0)
                self.assertLess(score, 0.56, f"AI painterly CG entry leaked into active catalog: {eid}")
        archive_dir = ROOT / '.build/archives'
        if archive_dir.is_dir() and all((archive_dir / b['asset']).is_file() for b in manifest['bundles']):
            rows = gemini_catalog.load_catalog(manifest_path, archive_dir)
            self.assertEqual(len(rows), len(active))


if __name__ == '__main__':
    unittest.main()
