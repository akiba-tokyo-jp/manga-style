# Gemini (Nano Banana 3) 絵柄の作成・公開

## 公開ルール

- モデルIDは `gemini-nano-banana-3`、表示名は `Gemini (Nano Banana 3)`、実モデルバージョンは `nano-banana-3`（provider: `antigravity`）。
- 現行カタログは画像入力なしの **text-only** 見本に限る（`reported_settings.mode == "text2img"`、参照画像・元画像入力なし）。
- 各絵柄は `mixed-gender`（男女2名）と `showcase`（その絵柄の代表的な1枚）の独立した2回の生成結果を持ち、両方の全文プロンプト（`samples[].prompt.ja`）に共通の日本語絵柄レシピ（`prompt.ja`）をそのまま含む。英語プロンプトは生成・公開しない。
- `samples[].requested_settings.negative_prompt` は Gemini がネガティブプロンプト欄を持たないため `null` とし、後付けしない。詳細ページ・API 案内ページではネガティブプロンプト欄を表示せず、API の `samples[]` にも `negative_prompt` キーを含めない。
- 原画は再エンコードせず生成元のバイト列（JPEG/PNG）と SHA-256 をそのまま保持し、一覧用の `384x512` 白余白サムネイルのみ別ファイルとして生成・同梱する。
- 全画像に対して実見確認（`visual_review.status == "self-reviewed"`、`sha256` 一致、日英の所見）を記録してから公開マニフェストへ登録する。
- GPT Image・Anima Turbo とは完全に独立した名前空間（`/files/gemini-nano-banana-3/<id>/...`、`/v1/styles/<id>?model=gemini-nano-banana-3`、`/v1/tree?model=gemini-nano-banana-3`）で配信し、他モデルの画像やプロンプトを借用しない。

## マニフェストとアーカイブ

- 登録ファイル: `content/gemini-nano-banana-3/catalog.json`（`schema: 2`）
- 画像アーカイブ: `akiba-tokyo-jp/manga-style` の公開 GitHub Release（`gemini-initial-001.zip` 等）に置き、アーカイブ全体の `sha256` を `bundles` に固定する。
- 検証・出力実装: `tools/manga_catalog/gemini_catalog.py`（`tools/manga_catalog/export_cloudflare.py` から自動読込）。

## 検証手順

```sh
npm test
npm run test:python
npm run build
npm run check:deploy
```
