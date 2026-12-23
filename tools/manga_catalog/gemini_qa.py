#!/usr/bin/env python3
"""Fixed benchmark suite and multimodal deduplication / anti-AI QA for Gemini (Nano Banana 3).

Provides:
1. Fixed non-tachie manga panel benchmark scenes (`BENCHMARK_SCENES`) so style prompts
   are compared A/B on identical characters, camera angles, and actions.
2. Prompt-level structural checks:
   - Scene/location contamination inside reusable style prompts
   - Palette/color-swap skeleton similarity detection
   - Anti-AI morphological anchor density vs AI-average-face boosters
   - Portal-only unobserved reference detection & `立ち絵` monotony check
3. Image-level quantitative checks (on raw PNG/JPEG bytes):
   - `ai_painterly_score`: detects continuous smooth airbrush/3D lighting & multi-hue CG rendering
   - Color-invariant perceptual luminance hash (`dhash64`) & 8x8 edge-density layout vector
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
import zipfile
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tools/manga_catalog') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tools/manga_catalog'))

from gemini_style_schema import (
    analyze_morphology_strength,
    compile_sample_prompt,
    compile_style_prompt,
    detect_scene_contamination,
    is_portal_only_reference,
    load_blueprints,
    validate_blueprint,
)

# Fixed, camera-angled manga story compositions (never stiff camera-facing 立ち絵)
# used to benchmark style recipes under identical subject/composition conditions.
BENCHMARK_SCENES = {
    'mixed-gender': (
        '斜め上からの俯瞰アングルで切り取った屋内の木製テーブル越しの対話ワンシーン。'
        '画面手前左の背中越しに短髪の20代男性が身を乗り出して片手でコップを置き、'
        'テーブル向かい右奥の肩までの黒髪の20代女性が顔を上げて何かを言い返そうと口を開いた瞬間。'
        'カメラ目線や正面棒立ちではなく、視線の交差と手元の演技を中心にした漫画本編の1コマ構図'
    ),
    'showcase': (
        '低い位置から見上げる急角度の斜め煽りアングルで、階段の踊り場の上段から急いで下を振り返り、'
        '片手を前へ伸ばしてこちらを制止する黒髪短髪の人物の動的クローズアップ〜腰上構図。'
        '手前に大きく迫る掌と奥の顎裏・翻る上着の裾の強い遠近対比で、主線の勢いと顔の造形クセを際立たせる漫画本編の1コマ構図'
    ),
    'wide-omission': (
        '室内の引きアングルで、奥の扉を開けて入ってきた人物と椅子から立ち上がる人物の2人を画面中景に収め、'
        '引きゴマ特有の顔パーツの省略度・全身の頭身バランス・黒ベタと白余白の面積配分を検証する漫画本編の引き構図'
    ),
}

PALETTE_NOISE_RE = re.compile(
    r'(朱赤|緋色|紅|コバルトブルー|コバルト|シアン|マゼンタ|マスタード|エメラルド|セージグリーン|セージ|'
    r'テラコッタ|抹茶|クリーム|空色|スカイブルー|ピーチアプリコット|ピーチ|琥珀|アンバー|ラベンダー|'
    r'ミント|コーラル|オレンジ|ターコイズ|ネイビー|藍色|藍灰|黄土|茜色|茜|深緑|墨茶|こげ茶|セピア|'
    r'ローズ|ワイン|バイオレット|ネオンイエロー|ネオン|パステル|アースカラー|くすみ|'
    r'2色刷り|二色刷り|2色扉|1色差し|一色差し|一点差し|差し色|巻頭カラー|フルカラー|限定カラー|扉絵)'
)

STOP_CLAUSES_RE = re.compile(
    r'(コマ枠[^。]*なし|吹き出し[^。]*なし|文字[^。]*入れない|背景[はも][^。]+。)'
)


def prompt_morphology_skeleton(prompt_ja: str) -> str:
    """Strip background-location clauses, boilerplate footers, and color names to isolate drawing rules."""
    cleaned = STOP_CLAUSES_RE.sub('', prompt_ja)
    cleaned = PALETTE_NOISE_RE.sub('', cleaned)
    cleaned = re.sub(r'[\s、。・（）()「」『』#A-Fa-f0-9]+', '', cleaned)
    return cleaned


def char_ngrams(text: str, n: int = 3) -> set[str]:
    if len(text) < n:
        return {text} if text else set()
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def skeleton_similarity(prompt_a: str, prompt_b: str) -> float:
    """Return 3-gram Jaccard similarity between two palette/scene-stripped style prompts."""
    sa = char_ngrams(prompt_morphology_skeleton(prompt_a), 3)
    sb = char_ngrams(prompt_morphology_skeleton(prompt_b), 3)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def compute_image_metrics(raw_bytes: bytes) -> dict:
    """Compute quantitative anti-AI / painterly-CG / layout hash metrics from raw image bytes."""
    with Image.open(io.BytesIO(raw_bytes)) as im:
        rgb = im.convert('RGB').resize((192, 256), Image.Resampling.BILINEAR)
        gray = rgb.convert('L')
        # 9x8 for 64-bit horizontal dHash
        small_d = gray.resize((9, 8), Image.Resampling.BILINEAR)

    def _pixels(image):
        return list(getattr(image, 'get_flattened_data', image.getdata)())

    # 1. 64-bit luminance dHash
    d_pixels = _pixels(small_d)
    dhash = 0
    for r in range(8):
        row_off = r * 9
        for c in range(8):
            dhash = (dhash << 1) | (1 if d_pixels[row_off + c] < d_pixels[row_off + c + 1] else 0)

    # 2. Color saturation, hue diversity, bimodal ink/paper ratio, and smooth airbrush gradient ratio
    rgb_pixels = _pixels(rgb)
    l_pixels = _pixels(gray)
    total = len(l_pixels)

    sat_sum = 0.0
    high_sat = 0
    hue_bins = set()
    near_black = 0
    near_white = 0
    midtone = 0

    for (r, g, b), lum in zip(rgb_pixels, l_pixels):
        mx = max(r, g, b)
        mn = min(r, g, b)
        diff = mx - mn
        sat = (diff / mx) if mx > 15 else 0.0
        sat_sum += sat
        if sat > 0.18 and mx > 35:
            high_sat += 1
            # Coarse 12-bin hue quantization to distinguish 1-2 spot colors from full-spectrum painting
            if diff > 15:
                if mx == r:
                    h = ((g - b) / diff) % 6
                elif mx == g:
                    h = ((b - r) / diff) + 2
                else:
                    h = ((r - g) / diff) + 4
                hue_bins.add(int(h * 2) % 12)
        if lum <= 48:
            near_black += 1
        elif lum >= 212:
            near_white += 1
        else:
            midtone += 1

    # Horizontal & vertical neighbor differences on 192x256 grayscale
    w, h = 192, 256
    smooth_grad_steps = 0
    sharp_edge_steps = 0
    pair_count = 0
    grid_edges = [0.0] * 64  # 8x8 spatial edge-energy layout

    for y in range(h):
        gy = (y * 8) // h
        row = y * w
        for x in range(w - 1):
            dl = abs(l_pixels[row + x] - l_pixels[row + x + 1])
            pair_count += 1
            if 2 <= dl <= 14:
                smooth_grad_steps += 1
            elif dl >= 24:
                sharp_edge_steps += 1
                gx = (x * 8) // w
                grid_edges[gy * 8 + gx] += 1.0
    for y in range(h - 1):
        gy = (y * 8) // h
        row = y * w
        next_row = (y + 1) * w
        for x in range(w):
            dl = abs(l_pixels[row + x] - l_pixels[next_row + x])
            pair_count += 1
            if 2 <= dl <= 14:
                smooth_grad_steps += 1
            elif dl >= 24:
                sharp_edge_steps += 1
                gx = (x * 8) // w
                grid_edges[gy * 8 + gx] += 1.0

    norm = math.sqrt(sum(v * v for v in grid_edges)) or 1.0
    edge_vec = [round(v / norm, 4) for v in grid_edges]

    mean_sat = sat_sum / total
    high_sat_ratio = high_sat / total
    midtone_ratio = midtone / total
    bimodal_ratio = (near_black + near_white) / total
    smooth_ratio = smooth_grad_steps / pair_count
    sharp_ratio = sharp_edge_steps / pair_count
    hue_count = len(hue_bins)

    # Composite AI-painterly / non-manga CG illustration score (0.0 = crisp 2D print manga, 1.0 = full painterly 3D CG)
    # High when continuous smooth shading + midtone wash + broad multi-hue palette co-occur without crisp paper white.
    white_deficit = max(0.0, 0.35 - (near_white / total)) / 0.35
    hue_factor = min(1.0, max(0, hue_count - 2) / 5.0)
    painterly_score = (
        0.38 * min(1.0, smooth_ratio / 0.42)
        + 0.27 * min(1.0, midtone_ratio / 0.60)
        + 0.20 * hue_factor
        + 0.15 * white_deficit
    )

    return {
        'mean_saturation': round(mean_sat, 4),
        'high_sat_ratio': round(high_sat_ratio, 4),
        'hue_bin_count': hue_count,
        'bimodal_ink_paper_ratio': round(bimodal_ratio, 4),
        'white_paper_ratio': round(near_white / total, 4),
        'black_ink_ratio': round(near_black / total, 4),
        'midtone_ratio': round(midtone_ratio, 4),
        'smooth_gradient_ratio': round(smooth_ratio, 4),
        'sharp_edge_ratio': round(sharp_ratio, 4),
        'ai_painterly_score': round(painterly_score, 4),
        'dhash64': f'{dhash:016x}',
        'edge_vec': edge_vec,
    }


def hamming64(hex_a: str, hex_b: str) -> int:
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def cosine_sim(vec_a: list[float], vec_b: list[float]) -> float:
    return sum(a * b for a, b in zip(vec_a, vec_b))


def is_color_swap_id_or_title(entry: dict) -> bool:
    text = entry['id'] + ' ' + entry['title']['ja'] + ' ' + entry['prompt']['ja']
    return bool(re.search(
        r'(duotone|spot-color|-opener-color|2色刷り|2色扉|1色差し|一点差し|2色フラット|1色フラット|2色軸)',
        text,
    ))


def evaluate_candidate(
    candidate: dict,
    existing_entries: list[dict],
    *,
    sample_image_bytes: list[bytes] | None = None,
    max_skeleton_sim: float = 0.52,
    max_painterly_score: float = 0.58,
) -> dict:
    """Gate a candidate style entry or blueprint before adding it to `catalog.json`."""
    issues = []
    warnings = []
    prompt_ja = candidate['prompt']['ja'] if 'prompt' in candidate else compile_style_prompt(candidate, validate=False)
    cat = candidate['category']

    contaminations = detect_scene_contamination(prompt_ja)
    if contaminations:
        issues.append({'code': 'scene_contamination', 'detail': contaminations})

    refs = candidate.get('references') or candidate.get('source_observation', {}).get('references', [])
    if not refs or all(is_portal_only_reference(r.get('url', '')) for r in refs):
        issues.append({'code': 'portal_only_reference', 'detail': '個別漫画作品の観察URLではなくポータルトップのみです'})

    morph = analyze_morphology_strength(prompt_ja)
    if morph['anchor_count'] < 2:
        issues.append({'code': 'weak_morphology', 'detail': f"脱AI造形アンカー不足 ({morph['anchor_count']} < 2)"})
    if morph['booster_count'] > 0:
        warnings.append({'code': 'ai_face_booster', 'detail': morph['boosters']})

    for sample in candidate.get('samples', []):
        sp = sample.get('prompt', {}).get('ja', '')
        if '立ち絵' in sp:
            issues.append({'code': 'tachie_pose', 'detail': f"role={sample.get('role')} に『立ち絵』構図が使用されています"})

    nearest_id = None
    nearest_sim = 0.0
    for other in existing_entries:
        if other.get('id') == candidate.get('id'):
            continue
        if other.get('category') != cat:
            continue
        sim = skeleton_similarity(prompt_ja, other['prompt']['ja'])
        if sim > nearest_sim:
            nearest_sim = sim
            nearest_id = other['id']
    if nearest_sim > max_skeleton_sim:
        issues.append({
            'code': 'near_duplicate_prompt_skeleton',
            'detail': f'同カテゴリの {nearest_id} と描画骨格が酷似しています (sim={nearest_sim:.3f} > {max_skeleton_sim})',
        })

    img_reports = []
    expression = candidate.get('features', {}).get('expression', ['mono'])[0]
    if sample_image_bytes:
        for idx, raw in enumerate(sample_image_bytes):
            m = compute_image_metrics(raw)
            img_reports.append(m)
            if expression == 'color' and m['ai_painterly_score'] > max_painterly_score:
                issues.append({
                    'code': 'ai_painterly_illustration',
                    'detail': f"sample[{idx}] のAI厚塗り・非漫画CGスコアが高すぎます ({m['ai_painterly_score']:.3f} > {max_painterly_score})",
                })
            elif expression == 'mono' and (m['mean_saturation'] > 0.06 or m['hue_bin_count'] > 2):
                issues.append({
                    'code': 'mono_color_bleed',
                    'detail': f"sample[{idx}] の白黒指定に色味混入を検出 (sat={m['mean_saturation']:.3f}, hues={m['hue_bin_count']})",
                })

    return {
        'id': candidate.get('id'),
        'passed': len(issues) == 0,
        'issues': issues,
        'warnings': warnings,
        'morphology': morph,
        'nearest_same_category': {'id': nearest_id, 'skeleton_similarity': round(nearest_sim, 4)},
        'image_metrics': img_reports,
    }


def load_archive_members(manifest: dict, archive_dir: Path) -> dict[str, bytes]:
    members = {}
    for bundle in manifest['bundles']:
        zp = Path(archive_dir) / bundle['asset']
        raw = zp.read_bytes()
        if hashlib.sha256(raw).hexdigest() != bundle['sha256']:
            raise ValueError(f"Archive SHA mismatch: {bundle['asset']}")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for info in z.infolist():
                members[info.filename] = z.read(info)
    return members


def audit_catalog(catalog_path: Path, archive_dir: Path) -> dict:
    """Run full multimodal audit over all entries in `content/gemini-nano-banana-3/catalog.json`."""
    manifest = json.loads(Path(catalog_path).read_text(encoding='utf-8'))
    all_entries = list(manifest.get('entries', [])) + list(manifest.get('archived_entries', []))
    members = load_archive_members(manifest, archive_dir)

    records = []
    for idx, entry in enumerate(all_entries):
        sid = entry['id']
        p = entry['prompt']['ja']
        contaminations = detect_scene_contamination(p)
        refs = entry.get('references', [])
        portal_only = (not refs) or all(is_portal_only_reference(r.get('url', '')) for r in refs)
        morph = analyze_morphology_strength(p)
        tachie_roles = [s['role'] for s in entry['samples'] if '立ち絵' in s['prompt']['ja']]

        sample_metrics = []
        for s in entry['samples']:
            key = f"{sid}/{s['file']}"
            m = compute_image_metrics(members[key])
            sample_metrics.append(m)

        avg_painterly = round(sum(m['ai_painterly_score'] for m in sample_metrics) / len(sample_metrics), 4)
        avg_white = round(sum(m['white_paper_ratio'] for m in sample_metrics) / len(sample_metrics), 4)
        avg_smooth = round(sum(m['smooth_gradient_ratio'] for m in sample_metrics) / len(sample_metrics), 4)
        max_hues = max(m['hue_bin_count'] for m in sample_metrics)

        records.append({
            'index': idx,
            'id': sid,
            'category': entry['category'],
            'title_ja': entry['title']['ja'],
            'expression': entry['features']['expression'][0],
            'line': entry['features']['line'][0],
            'proportion': entry['features']['proportion'][0],
            'finish': entry['features']['finish'][0],
            'updated_at': entry.get('updated_at'),
            'is_color_swap_pattern': is_color_swap_id_or_title(entry),
            'scene_contamination_count': len(contaminations),
            'scene_contaminations': contaminations[:5],
            'portal_only_reference': portal_only,
            'tachie_roles': tachie_roles,
            'morphology': morph,
            'avg_ai_painterly_score': avg_painterly,
            'avg_white_paper_ratio': avg_white,
            'avg_smooth_gradient_ratio': avg_smooth,
            'max_hue_bins': max_hues,
            'sample_metrics': sample_metrics,
            'prompt_ja': p,
        })

    # Compute nearest prior / stronger neighbor within the same category
    by_cat: dict[str, list[dict]] = {}
    for rec in records:
        by_cat.setdefault(rec['category'], []).append(rec)

    for cat, items in by_cat.items():
        for i, a in enumerate(items):
            best_sim = 0.0
            best_id = None
            best_visual_sim = 0.0
            best_visual_id = None
            for j, b in enumerate(items):
                if i == j:
                    continue
                psim = skeleton_similarity(a['prompt_ja'], b['prompt_ja'])
                if psim > best_sim:
                    best_sim = psim
                    best_id = b['id']
                # Layout edge cosine + dhash similarity on mixed-gender sample
                d_sim = 1.0 - (hamming64(a['sample_metrics'][0]['dhash64'], b['sample_metrics'][0]['dhash64']) / 64.0)
                e_sim = cosine_sim(a['sample_metrics'][0]['edge_vec'], b['sample_metrics'][0]['edge_vec'])
                vsim = 0.5 * d_sim + 0.5 * e_sim
                if vsim > best_visual_sim:
                    best_visual_sim = vsim
                    best_visual_id = b['id']
            a['nearest_prompt_neighbor'] = {'id': best_id, 'similarity': round(best_sim, 4)}
            a['nearest_visual_neighbor'] = {'id': best_visual_id, 'similarity': round(best_visual_sim, 4)}

    for rec in records:
        rec.pop('prompt_ja', None)
        for sm in rec['sample_metrics']:
            sm.pop('edge_vec', None)

    summary = {
        'total_audited': len(records),
        'portal_only_references': sum(1 for r in records if r['portal_only_reference']),
        'scene_contaminated_prompts': sum(1 for r in records if r['scene_contamination_count'] > 0),
        'tachie_entries': sum(1 for r in records if r['tachie_roles']),
        'color_entries': sum(1 for r in records if r['expression'] == 'color'),
        'mono_entries': sum(1 for r in records if r['expression'] == 'mono'),
        'color_swap_pattern_entries': sum(1 for r in records if r['is_color_swap_pattern']),
        'high_ai_painterly_entries': sum(1 for r in records if r['expression'] == 'color' and r['avg_ai_painterly_score'] >= 0.62),
    }
    return {'summary': summary, 'records': records}


def build_benchmark_suite(blueprint: dict) -> dict[str, str]:
    """Compile a blueprint against all fixed non-tachie benchmark scenes for A/B testing."""
    errors = validate_blueprint(blueprint)
    if errors:
        raise ValueError('Invalid blueprint: ' + '; '.join(errors))
    return {
        'style_prompt': compile_style_prompt(blueprint, validate=False),
        **{role: compile_sample_prompt(blueprint, scene, validate=False)
           for role, scene in BENCHMARK_SCENES.items()},
    }


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_audit = sub.add_parser('audit', help='Run multimodal QA audit on Gemini catalog.json')
    p_audit.add_argument('--catalog', type=Path, default=ROOT / 'content/gemini-nano-banana-3/catalog.json')
    p_audit.add_argument('--archive-dir', type=Path, default=ROOT / '.build/archives')
    p_audit.add_argument('--output', type=Path, default=None)

    p_bench = sub.add_parser('benchmark', help='Generate fixed non-tachie benchmark prompts from blueprints')
    p_bench.add_argument('--blueprints', type=Path, default=ROOT / 'content/gemini-nano-banana-3/style_blueprints.json')
    p_bench.add_argument('--id', default=None, help='Optional specific blueprint id')

    args = parser.parse_args()
    if args.cmd == 'audit':
        report = audit_catalog(args.catalog, args.archive_dir)
        if args.output:
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(report['summary'], ensure_ascii=False, indent=2))
        return 0
    if args.cmd == 'benchmark':
        bps = load_blueprints(args.blueprints)
        if args.id:
            bps = [b for b in bps if b['id'] == args.id]
            if not bps:
                raise SystemExit(f'Unknown blueprint id: {args.id}')
        out = {b['id']: build_benchmark_suite(b) for b in bps}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(cli())
