"""Structured manga style extraction schema and anti-AI prompt compiler for Gemini (Nano Banana 3).

Addresses two core failure modes of free-text LLM prompt authoring:
1. Scene/palette contamination: prevents baking concrete locations (schools, cafes, alleys)
   or cast/costume nouns into reusable style prompts (`prompt.ja`).
2. Convergence to Nano Banana 3's default AI anime/illustration face: enforces 8 concrete
   morphological axes derived from observing actual existing manga pages, while preserving
   strict IP/author-name hygiene (`DENY`).
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from anima_catalog import CATEGORIES, FACETS, require
from build_tree import DENY

ID_RE = re.compile(r'gemini-[a-z0-9]+(?:-[a-z0-9]+)*\Z')

REQUIRED_MORPHOLOGY_AXES = (
    'medium_canvas',          # 紙面・インク・2値/網点/限定版画設計（3D/厚塗り排除）
    'line_physics',           # 主線の物理特性（入り抜きムラ・重ね線・カスレ・フリーハンド度）
    'face_skeleton',          # 輪郭・骨格のデフォルメ（V字AI平均顎を壊す骨格指定）
    'eye_geometry',           # 目・瞳孔・白目比・眉との距離・ハイライト記号（多層AI瞳の排除）
    'nose_mouth_idiom',       # 鼻・口・耳の省略・記号化ルール
    'hair_mass_rule',         # 髪の塊化・ベタ/カケアミ・ツヤ抜き規則（サラサラAIツヤ帯の排除）
    'body_proportion_deform', # 頭身・首肩幅・手足関節のデフォルメと重心
    'tonal_and_bg_rule',      # 場所に依存しない陰影比率・背景線処理ルール（特定ロケーション禁止）
)

VALID_REFERENCE_SCOPES = ('episode-pages', 'official-preview-pages')

# Portal root / series-index paths that indicate no specific manga work was actually observed.
PORTAL_ONLY_PATHS = frozenset({
    '', '/', '/series', '/series/', '/news/serial', '/news/serial/',
    '/bigcomic', '/bigcomic/', '/bigoriginal', '/bigoriginal/',
    '/ecs/24.shtml', '/comics/twi4', '/comics/twi4/',
})

# Concrete locations, props, or cast nouns that belong in sample scenes, NEVER in reusable style prompts.
SCENE_LOCATION_TERMS = (
    '校舎', '渡り廊下', '屋上', '教室', '体育館', '部室', '通学路', '校庭', '下駄箱',
    'カフェ', '喫茶店', '居酒屋', 'ビストロ', 'ベーカリー', 'パン屋', 'キッチン', '台所',
    'リビング', 'オフィス', '会議室', '雑居ビル', '路地裏', '裏路地', '高架下', '地下通路',
    '駅ホーム', 'コンコース', '駅デッキ', '改札', '踏切', '港湾', '埠頭', '造船所', '倉庫街',
    '格納庫', 'コックピット', '飛行船', '鳥居', '神社', '境内', '和室', '障子', '襖', '縁側',
    'コインランドリー', 'コンビニ', 'レコード店', '書店', '古書店', '図書館', '美術館',
    'キャンプ', 'テント', '海辺', '防波堤', '砂浜', '野球場', 'マウンド', '道場', 'ボクシング',
    'リング', '法廷', '病院', '手術室', '遊園地', '公園の丸太',
)

SCENE_CAST_TERMS = (
    '男子高校生', '女子高校生', '高校生', '中学生', '小学生', '刑事', '探偵', 'パイロット',
    '魔法少女', '退魔師', '剣士', 'ボクサー', '会社員', '店員',
    'ブレザー', 'セーラー服', '学ラン', '詰襟', 'トレンチコート', 'スーツ姿', 'エプロン姿',
)

# Phrases that reinforce Nano Banana 3's default pretty-anime / corporate-illustration prior.
AI_FACE_BOOSTER_PATTERNS = (
    ('整った顔', re.compile(r'整った顔(?!を排|にしない)')),
    ('端正な顔', re.compile(r'端正な顔(?!を排|にしない)')),
    ('美形', re.compile(r'美形(?!にし|化しな|テンプレ|を排)')),
    ('美少女', re.compile(r'美少女(?!を排|風にしない)')),
    ('美少年', re.compile(r'美少年(?!を排|風にしない)')),
    ('透明感のある', re.compile(r'透明感のある')),
    ('爽やかなフルカラー', re.compile(r'爽やかな?フルカラー')),
    ('完璧なプロポーション', re.compile(r'完璧なプロポーション')),
    ('きらびやかな', re.compile(r'きらびやかな')),
    ('リッチな塗り', re.compile(r'リッチな塗り')),
)

# Positive morphological anchors that actively break AI average-face & digital-sheen convergence.
ANTI_AI_MORPHOLOGY_MARKERS = (
    '三白眼', '点目', '点の目', '引目', '中抜き', '黒目のみ', 'ハイライトなし', 'ハイライトを入れない',
    '白目を広', '瞳孔をごく小さ', '左右非対称', '美形にしない', '角張った顎', '角ばった顎',
    '下ぶくれ', '頬骨', '団子鼻', '丸鼻', '鼻を描かず', '鈎線', '鼻筋を描かず',
    '重ね線', 'カスレ', 'かすれ', 'ヨレ', '揺らぎ', 'フリーハンド', '不均一',
    'カケアミ', 'ハッチング', '点描', '完全2値', 'トーンを使わず', '無トーン', '粗い網点',
    'ツヤ帯を入れない', '毛束を細かく描かず', '黒ベタの塊',
)

ANTI_AI_FOOTER_MONO = (
    '生成AI特有の均一で滑らかなデジタルベクター線・多層グラデーションの瞳・髪のエアブラシ天使の輪・'
    '3Dライティングやリムライト・柔らかい灰色ぼかし・左右対称の美形テンプレ顔を完全に排除した純粋な2D白黒漫画原稿表現。'
    'コマ枠・吹き出し・文字・数字・擬音・署名・透かしなし。'
)

ANTI_AI_FOOTER_LIMITED_COLOR = (
    '生成AI特有の厚塗り・エアブラシ陰影・環境光ライティング・多層グラデーションの瞳・髪のデジタル光沢帯・'
    'ソシャゲCG風の立体塗りを完全に排除し、印刷インクの平らな版面と主線だけで構成する純粋な2D漫画原稿表現。'
    'コマ枠・吹き出し・文字・数字・擬音・署名・透かしなし。'
)


def check_ip_hygiene(text: str) -> list[str]:
    """Return any forbidden author, work, magazine, or quote-bracket violations."""
    violations = []
    for term in DENY:
        if term in text:
            violations.append(f'禁止固有名詞・表現 {term!r}')
    if any( bracket in text for bracket in '「」『』《》' ):
        violations.append('作品名引用の疑いがある括弧（「」『』《》）が含まれています')
    return violations


def is_portal_only_reference(url: str) -> bool:
    """Return True when a reference URL points only to a generic magazine/portal top page."""
    parsed = urlsplit(url.strip())
    if parsed.scheme != 'https' or not parsed.hostname:
        return True
    path = parsed.path.rstrip('/')
    if path in PORTAL_ONLY_PATHS and not parsed.query:
        return True
    return False


def detect_scene_contamination(style_prompt: str) -> list[str]:
    """Return concrete location, prop, or cast terms that leaked into a reusable style prompt."""
    hits = []
    for term in SCENE_LOCATION_TERMS:
        if term in style_prompt:
            hits.append(f'場所・背景固有語: {term}')
    for term in SCENE_CAST_TERMS:
        if term in style_prompt:
            hits.append(f'人物属性・衣装固有語: {term}')
    if re.search(r'\d+\s*歳', style_prompt):
        hits.append('年齢指定の混入')
    return hits


def analyze_morphology_strength(style_prompt: str) -> dict:
    """Quantify anti-AI morphological anchors vs generic AI-face booster phrases."""
    body = style_prompt.replace(ANTI_AI_FOOTER_MONO, '').replace(ANTI_AI_FOOTER_LIMITED_COLOR, '')
    anchors = [m for m in ANTI_AI_MORPHOLOGY_MARKERS if m in body]
    boosters = [label for label, pat in AI_FACE_BOOSTER_PATTERNS if pat.search(body)]
    pen_only = bool(re.search(r'(Gペン|丸ペン|ミリペン|サインペン|カブラペン)', body)) and len(anchors) == 0
    score = len(anchors) * 2 - len(boosters) * 2 - (2 if pen_only else 0)
    return {
        'anchor_count': len(anchors),
        'anchors': anchors,
        'booster_count': len(boosters),
        'boosters': boosters,
        'pen_label_only_risk': pen_only,
        'morphology_score': score,
    }


def validate_blueprint(blueprint: dict, *, strict_reference: bool = True) -> list[str]:
    """Validate a structured Gemini Nano Banana 3 style blueprint and return any errors."""
    errors = []
    if not isinstance(blueprint, dict):
        return ['Blueprint must be a JSON object']
    sid = blueprint.get('id', '')
    if not isinstance(sid, str) or not ID_RE.fullmatch(sid):
        errors.append(f'Invalid style id: {sid!r}')
    cat = blueprint.get('category')
    if cat not in CATEGORIES:
        errors.append(f'Unknown category: {cat!r}')
    for field in ('title', 'summary', 'limitations'):
        val = blueprint.get(field)
        if not isinstance(val, dict) or not all(isinstance(val.get(lang), str) and val[lang].strip() for lang in ('ja', 'en')):
            errors.append(f'Missing bilingual {field}')

    features = blueprint.get('features')
    if not isinstance(features, dict) or set(features) != set(FACETS):
        errors.append('Invalid features facet keys')
    else:
        for key, vals in features.items():
            if not isinstance(vals, list) or not vals or not all(v in FACETS[key] for v in vals):
                errors.append(f'Invalid facet value for {key}: {vals!r}')

    obs = blueprint.get('source_observation')
    if not isinstance(obs, dict):
        errors.append('Missing source_observation')
    else:
        scope = obs.get('reference_scope')
        if strict_reference and scope not in VALID_REFERENCE_SCOPES:
            errors.append(f'reference_scope must be one of {VALID_REFERENCE_SCOPES}, got {scope!r}')
        refs = obs.get('references')
        if not isinstance(refs, list) or not refs:
            errors.append('source_observation.references must be a non-empty list')
        else:
            for ref in refs:
                if not isinstance(ref, dict) or not isinstance(ref.get('title'), str) or not isinstance(ref.get('url'), str):
                    errors.append(f'Malformed reference: {ref!r}')
                    continue
                if strict_reference and is_portal_only_reference(ref['url']):
                    errors.append(f'Portal-only reference URL is not an individual manga work observation: {ref["url"]}')
        if not isinstance(obs.get('anti_ai_focus'), str) or len(obs['anti_ai_focus'].strip()) < 10:
            errors.append('source_observation.anti_ai_focus must describe how the style breaks AI average faces')

    morph = blueprint.get('morphology')
    if not isinstance(morph, dict):
        errors.append('Missing morphology dict')
    else:
        for axis in REQUIRED_MORPHOLOGY_AXES:
            val = morph.get(axis)
            if not isinstance(val, str) or len(val.strip()) < 8:
                errors.append(f'morphology.{axis} must be a concrete Japanese structural rule (>=8 chars)')

    if not errors:
        compiled = compile_style_prompt(blueprint, validate=False)
        ip_issues = check_ip_hygiene(' '.join([
            compiled,
            blueprint['title']['ja'], blueprint['title']['en'],
            blueprint['summary']['ja'], blueprint['summary']['en'],
        ]))
        errors.extend(ip_issues)
        contaminations = detect_scene_contamination(compiled)
        if contaminations:
            errors.append('Style prompt contains scene/cast contamination: ' + ', '.join(contaminations))
        strength = analyze_morphology_strength(compiled)
        if strength['anchor_count'] < 2:
            errors.append(f'Insufficient anti-AI morphological anchors ({strength["anchor_count"]} < 2)')
        if strength['booster_count'] > 0:
            errors.append('Contains AI-average-face booster phrases: ' + ', '.join(strength['boosters']))
    return errors


def compile_style_prompt(blueprint: dict, *, validate: bool = True) -> str:
    """Compile the 8 scene-agnostic morphological axes + anti-AI guards into `prompt.ja`."""
    if validate:
        errors = validate_blueprint(blueprint)
        require(not errors, 'Invalid Gemini style blueprint: ' + '; '.join(errors))
    morph = blueprint['morphology']
    is_mono = blueprint['features']['expression'][0] == 'mono'
    clauses = [morph[axis].strip().rstrip('。') + '。' for axis in REQUIRED_MORPHOLOGY_AXES]
    footer = ANTI_AI_FOOTER_MONO if is_mono else ANTI_AI_FOOTER_LIMITED_COLOR
    return ''.join(clauses) + footer


def compile_sample_prompt(blueprint: dict, scene_ja: str, *, validate: bool = True) -> str:
    """Combine a dynamic manga panel scene with the exact shared style prompt."""
    require(isinstance(scene_ja, str) and scene_ja.strip(), 'Sample scene must be non-empty')
    require('立ち絵' not in scene_ja, 'Sample scene must depict a manga composition/action, not a character-sheet 立ち絵')
    ip_issues = check_ip_hygiene(scene_ja)
    require(not ip_issues, 'Sample scene violates IP hygiene: ' + '; '.join(ip_issues))
    style_ja = compile_style_prompt(blueprint, validate=validate)
    clean_scene = scene_ja.strip().rstrip('。') + '。'
    return clean_scene + style_ja


def load_blueprints(path: str | Path) -> list[dict]:
    """Load and validate a blueprint registry JSON file."""
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    require(isinstance(doc, dict) and doc.get('schema') == 1 and isinstance(doc.get('blueprints'), list),
            'Invalid Gemini style blueprints file')
    seen = set()
    out = []
    for bp in doc['blueprints']:
        errors = validate_blueprint(bp)
        require(not errors, f"Blueprint {bp.get('id', '<unknown>')} failed validation: {'; '.join(errors)}")
        require(bp['id'] not in seen, f"Duplicate blueprint id: {bp['id']}")
        seen.add(bp['id'])
        out.append(bp)
    return out
