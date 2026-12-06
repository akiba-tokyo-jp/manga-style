"""Gemini (Nano Banana 2) public assets keep exact prompts and stay isolated from GPT and Anima."""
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
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/manga_catalog'))
MODULE = ROOT / 'tools/manga_catalog/gemini_catalog.py'


class GeminiCatalogTests(unittest.TestCase):
    def module(self):
        self.assertTrue(MODULE.is_file(), 'Gemini catalog reader/exporter is missing')
        spec = importlib.util.spec_from_file_location('gemini_catalog', MODULE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def paired_fixture(self, root, orig_format='JPEG'):
        ext = '.jpg' if orig_format == 'JPEG' else '.png'
        sha = lambda v: hashlib.sha256(v).hexdigest()
        sid = 'gemini-clean-shonen-line'
        samples = []
        archive = root / 'test-gemini.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            for idx, (role, color, job_id, scene) in enumerate((
                ('mixed-gender', 'white', '11111111-1111-4111-8111-111111111111', '駅のホームで話す大人の男女2名。'),
                ('showcase', 'gray', '22222222-2222-4222-8222-222222222222', '静かな階段で振り返る人物。'),
            )):
                a = io.BytesIO()
                Image.new('RGB', (1024, 1024), color).save(a, orig_format)
                raw = a.getvalue()
                b = io.BytesIO()
                Image.new('RGB', (384, 512), color).save(b, 'JPEG')
                thumb = b.getvalue()
                name = sha(raw) + ext
                tn = sha(thumb) + '.jpg'
                z.writestr(sid + '/' + name, raw)
                z.writestr(sid + '/' + tn, thumb)
                samples.append({
                    'role': role,
                    'file': name,
                    'sha256': sha(raw),
                    'width': 1024,
                    'height': 1024,
                    'thumb': tn,
                    'thumb_sha256': sha(thumb),
                    'prompt': {'ja': scene + '描き込みを抑えた日本のモノクロ漫画線、広い純白の余白。'},
                    'native_job_id': job_id,
                    'requested_settings': {
                        'model': 'nano-banana-2',
                        'aspect_ratio': 'square',
                        'negative_prompt': None,
                        'references_used': [],
                        'source_images_used': [],
                    },
                    'reported_settings': {
                        'model': 'nano-banana-2',
                        'provider': 'antigravity',
                        'mode': 'text2img',
                        'native_job_id': job_id,
                    },
                    'visual_review': {
                        'status': 'self-reviewed',
                        'sha256': sha(raw),
                        'observation': {'ja': '実見確認済み', 'en': 'Visually reviewed original'},
                    },
                })
        entry = {
            'id': sid,
            'category': 'shonen',
            'title': {'ja': '余白を活かした現代少年漫画線', 'en': 'Restrained contemporary shonen ink'},
            'summary': {'ja': '描き込みを抑えた少年漫画調', 'en': 'Restrained contemporary shonen lineart with open white space'},
            'features': {'expression': ['mono'], 'line': ['thin'], 'proportion': ['standard'], 'finish': ['tone']},
            'prompt': {'ja': '描き込みを抑えた日本のモノクロ漫画線、広い純白の余白。'},
            'model_version': 'nano-banana-2',
            'references': [{'title': 'Official manga preview', 'url': 'https://shonenjumpplus.com/series'}],
            'limitations': {'ja': '別人物での再現性は未検証', 'en': 'Repeatability across other casts is not established'},
            'samples': samples,
        }
        registry = {
            'schema': 2,
            'repository': 'akiba-tokyo-jp/manga-style',
            'bundles': [{'tag': 'test-gemini', 'asset': archive.name, 'sha256': sha(archive.read_bytes())}],
            'entries': [entry],
        }
        path = root / 'catalog.json'
        path.write_text(json.dumps(registry), encoding='utf-8')
        return path, registry

    def test_reads_verified_jpeg_and_png_originals_and_rejects_image_conditioning(self):
        mod = self.module()
        for fmt in ('JPEG', 'PNG'):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, original = self.paired_fixture(root, orig_format=fmt)
                rows = mod.load_catalog(path, root)
                self.assertEqual(len(rows), 1)
                self.assertEqual([s['role'] for s in rows[0]['samples']], ['mixed-gender', 'showcase'])
                bad = copy.deepcopy(original)
                bad['entries'][0]['samples'][0]['requested_settings']['references_used'] = [{'url': 'https://example.com/ref.png'}]
                path.write_text(json.dumps(bad), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'prompt-only'):
                    mod.load_catalog(path, root)
                bad_lang = copy.deepcopy(original)
                bad_lang['entries'][0]['prompt'] = {'en': 'English prompt'}
                path.write_text(json.dumps(bad_lang), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'Japanese-only'):
                    mod.load_catalog(path, root)
                bad_neg = copy.deepcopy(original)
                bad_neg['entries'][0]['samples'][0]['requested_settings']['negative_prompt'] = 'blurry'
                path.write_text(json.dumps(bad_neg), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'negative'):
                    mod.load_catalog(path, root)

    def test_export_coexists_with_gpt_and_anima_without_mixing(self):
        import test_anima as anima_fixtures
        sys.path.insert(0, str(ROOT / 'costlab-auth/manga'))
        from app import main
        from app.store import Store
        spec = importlib.util.spec_from_file_location('export_cloudflare', ROOT / 'tools/manga_catalog/export_cloudflare.py')
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            anima_dir = root / 'anima'
            gemini_dir = root / 'gemini'
            anima_dir.mkdir()
            gemini_dir.mkdir()
            archives = root / 'archives'
            archives.mkdir()
            anima_path, _, _ = anima_fixtures.AnimaCatalogTests().paired_fixture(anima_dir)
            gemini_path, gemini_reg = self.paired_fixture(gemini_dir, orig_format='JPEG')
            (archives / 'test-anima.zip').write_bytes((anima_dir / 'test-anima.zip').read_bytes())
            (archives / 'test-gemini.zip').write_bytes((gemini_dir / 'test-gemini.zip').read_bytes())
            store = Store(root / 'store', seed_dir=root / 'none', compare_dir=root / 'none')
            keep = store.chain('shonen-battle-chibi-comic')
            for nid in store.order:
                store.state['nodes'][nid]['published'] = nid in keep
            output = root / 'assets'
            receipt = exporter.export_store(store, output, anima_catalog=anima_path, gemini_catalog=gemini_path, archive_dir=archives)
            self.assertEqual(receipt['anima_styles'], 1)
            self.assertEqual(receipt['gemini_styles'], 1)
            models = {m['id']: m for m in json.loads((output / '_data/models.json').read_text(encoding='utf-8'))['models']}
            self.assertEqual(models['anima-turbo']['style_count'], 1)
            self.assertEqual(models['gemini-nano-banana-2']['style_count'], 1)
            self.assertEqual(models['gemini-nano-banana-2']['status'], 'available')
            routes = json.loads((output / '_data/routes.json').read_text(encoding='utf-8'))
            self.assertEqual(routes['model_visible']['anima-turbo'], ['anima-example'])
            self.assertEqual(routes['model_visible']['gemini-nano-banana-2'], ['gemini-clean-shonen-line'])
            api = json.loads((output / '_data/styles/gemini-nano-banana-2/gemini-clean-shonen-line.json').read_text(encoding='utf-8'))
            self.assertEqual(api['ja']['model'], {'id': 'gemini-nano-banana-2', 'version': 'nano-banana-2'})
            self.assertEqual(set(api['ja']['prompt']), {'ja'})
            self.assertEqual(len(api['ja']['samples']), 2)
            self.assertEqual(set(api['ja']['samples'][0]['prompt']), {'ja'})
            self.assertNotIn('negative_prompt', api['ja']['samples'][0])
            pages = json.loads((output / '_data/pages/gemini-clean-shonen-line.json').read_text(encoding='utf-8'))
            detail_ja = pages['ja']['gemini-nano-banana-2']['ja']
            detail_en = pages['en']['gemini-nano-banana-2']['ja']
            self.assertIn('Gemini (Nano Banana 2)', detail_ja)
            self.assertIn('lang="ja"', detail_ja)
            self.assertIn('描き込みを抑えた日本のモノクロ漫画線、広い純白の余白。', detail_en)
            for html_body in (detail_ja, detail_en):
                self.assertNotIn('negative-prompt', html_body)
                self.assertNotIn('negative-heading', html_body)
                self.assertNotIn('negative-not-specified', html_body)
            guide_ja = (output / '_data/guide/ja-gemini-nano-banana-2.html').read_text(encoding='utf-8')
            self.assertIn('prompt.ja', guide_ja)
            self.assertNotIn('ネガティブ欄', guide_ja)
            self.assertEqual(main.MODELS['gemini-nano-banana-2']['status'], 'preparing')


if __name__ == '__main__':
    unittest.main()
