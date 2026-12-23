# Gemini (Nano Banana 3) 絵柄の作成・公開

## 公開ルール

- モデルIDは `gemini-nano-banana-3`、表示名は `Gemini (Nano Banana 3)`、実モデルバージョンは `nano-banana-3`（provider: `antigravity`）。
- 現行カタログは画像入力なしの **text-only** 見本に限る（`reported_settings.mode == "text2img"`、参照画像・元画像入力なし）。
- 各絵柄は `mixed-gender`（男女2名）と `showcase`（その絵柄の代表的な1枚）の独立した2回の生成結果を持ち、両方の全文プロンプト（`samples[].prompt.ja`）に共通の日本語絵柄レシピ（`prompt.ja`）をそのまま含む。英語プロンプトは生成・公開しない。
- `samples[].requested_settings.negative_prompt` は Gemini がネガティブプロンプト欄を持たないため `null` とし、後付けしない。詳細ページ・API 案内ページではネガティブプロンプト欄を表示せず、API の `samples[]` にも `negative_prompt` キーを含めない。
- 原画は再エンコードせず生成元のバイト列（JPEG/PNG）と SHA-256 をそのまま保持し、一覧用の `384x512` 白余白サムネイルのみ別ファイルとして生成・同梱する。
- 全画像に対して実見確認（`visual_review.status == "self-reviewed"`、`sha256` 一致、日英の所見）を記録してから公開マニフェストへ登録する。
- GPT Image・Anima Turbo とは完全に独立した名前空間（`/files/gemini-nano-banana-3/<id>/...`、`/v1/styles/<id>?model=gemini-nano-banana-3`、`/v1/tree?model=gemini-nano-banana-3`）で配信し、他モデルの画像やプロンプトを借用しない。

## 既存マンガからの絵柄抽出と8軸造形スキーマ（脱AI平均顔ルール）

Nano Banana 3 はネガティブプロンプトを持たず、単なる画材名（「Gペン」「丸ペン」）や抽象語（「現代少年誌風」「端正な顔」）だけでは**モデル固有の平均的なAIアニメ顔・AI厚塗りイラスト**へ強く収束する。また、絵柄プロンプト（`prompt.ja`）に「校舎」「カフェ」「路地裏」等の場所を書き込むと、別場面へ再利用できなくなるだけでなく「背景や差し色を変えただけの水増し重複」を招く。

新規・改訂絵柄は以下の2段階フローで作成・検証する。

1. **実作品の本文観察と8軸分解（`tools/manga_catalog/gemini_style_schema.py`）**
   - 雑誌トップページ等のポータルURLではなく、実在する個別漫画作品の公式無料試し読み（本文ページ）を観察し、`content/gemini-nano-banana-3/style_blueprints.json` の `StyleBlueprint` 形式で記録する。作家名・作品名・雑誌名はプロンプト・表示名・要約に一切含めない（`DENY` 検査で自動拒否、公開HTMLにも参考作品名は出さない）。
   - `morphology` の必須8軸すべてを具体的な造形規則として記述する：
     1. `medium_canvas`（純白紙・完全2値／1段粗網点など印刷版面の制約）
     2. `line_physics`（入り抜きムラ・重ね線・カスレ・定規不使用フリーハンド等の物理線質）
     3. `face_skeleton`（V字美形顎を壊すエラ・下ぶくれ・頬骨・左右非対称骨格）
     4. `eye_geometry`（三白眼・点目・中抜き輪虹彩・単一黒目・ハイライト省略・眉との距離）
     5. `nose_mouth_idiom`（鼻の省略・鈎線・丸鼻・上下唇輪郭など記号化ルール）
     6. `hair_mass_rule`（毛束細線やデジタル天使の輪を排した黒ベタ塊・白抜き規則）
     7. `body_proportion_deform`（頭身・首の太さ・拳や関節の誇張・猫背等の重心）
     8. `tonal_and_bg_rule`（特定ロケーションを含まない、陰影密度と背景線処理の一般規則）
   - `detect_scene_contamination()` により、`prompt.ja` への場所語（校舎・カフェ・路地裏・居酒屋等）および人物属性語（高校生・刑事・年齢・制服等）の混入を自動拒否する。

2. **固定ベンチマーク比較と重複・AI厚塗り排除QA（`tools/manga_catalog/gemini_qa.py`）**
   - 見本プロンプトでの **`「立ち絵」`（カメラ目線の正面棒立ち構図）は禁止**する。`BENCHMARK_SCENES`（俯瞰のテーブル越し対話切り返し構図／急角度の煽り振り返り構図／引きゴマ省略構図）を用い、同一被写体・同一アングル上で「絵柄レシピ単体で顔と線が別作家レベルに変わるか」を検証する。
   - 公開登録前に `evaluate_candidate()` で以下を検査する：
     - 同カテゴリ既存絵柄との色語・背景除去後の骨格類似度（`skeleton_similarity <= 0.52`、1〜2色差し替え水増しの排除）
     - 実画像のAI厚塗り・非漫画CGスコア（`ai_painterly_score <= 0.58`、エアブラシ連続階調・多色環境光CGの排除）
     - 脱AI造形アンカー語数（2個以上）およびAI平均顔ブースター語（「整った顔」「美形」等）の排除

## マニフェストとアーカイブ・棚卸し管理

- 登録ファイル: `content/gemini-nano-banana-3/catalog.json`（`schema: 2`）
  - `entries`: 公開ギャラリーおよび `/v1/tree`・`/v1/styles` に配信される有効な絵柄一覧。現在は全件が8軸ブループリント準拠（場所・属性混入ゼロ、ポータルURLのみゼロ、立ち絵ゼロ、脱AI造形アンカー2個以上、全10ジャンル網羅）であることを `cloudflare/tests/test_gemini_qa.py` で強制している。
  - `archived_entries`: 旧方式（プレ・ブループリント世代）の全300件を含むアーカイブ枠（色替え重複・背景シチュエーション違い重複・AI厚塗りイラスト化・立ち絵/場面混入・ポータル参照のみを含む）。不変Release ZIP全体のSHA・全memberのSHA整合性検査（未参照ファイル混入防止）は `entries` と `archived_entries` の双方に対して維持しつつ、公開出力からは除外する。
- 画像アーカイブ: `akiba-tokyo-jp/manga-style` の公開 GitHub Release（`gemini-nb3-bg-ja-001.zip` 等）に置き、アーカイブ全体の `sha256` を `bundles` に固定する。
- 検証・出力実装: `tools/manga_catalog/gemini_catalog.py`（`tools/manga_catalog/export_cloudflare.py` から自動読込）。

## 検証手順

```sh
python3 tools/manga_catalog/gemini_qa.py benchmark
python3 tools/manga_catalog/gemini_qa.py audit
npm test
npm run test:python
npm run build
npm run check:deploy
```
