#!/usr/bin/env python3
"""Deterministic, non-destructive curation of `content/gemini-nano-banana-3/catalog.json`.

Moves AI-painterly CG illustrations, 1-2 color palette-swap clones, and setting/topic-only
duplicates from active `entries` into `archived_entries` with explicit `curation` provenance,
while preserving 100% SHA-256 verification across all pinned GitHub Release bundles.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tools/manga_catalog') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tools/manga_catalog'))

from gemini_catalog import load_catalog
from gemini_qa import audit_catalog, skeleton_similarity

BASE_WAVE_TIMESTAMP = '2026-12-13T04:45:00Z'
CATEGORY_ORDER = (
    'shonen', 'shojo', 'seinen', 'josei', 'kodomo',
    'yonkoma', 'gag', 'essay', 'horror', 'gekiga',
)


def curate_manifest(manifest: dict, audit_report: dict) -> tuple[dict, dict]:
    all_entries = [copy.deepcopy(e) for e in manifest.get('entries', [])] + [
        copy.deepcopy(e) for e in manifest.get('archived_entries', [])
    ]
    # Restore deterministic original order by ID uniqueness
    seen = set()
    unique_entries = []
    for entry in all_entries:
        if entry['id'] not in seen:
            seen.add(entry['id'])
            entry.pop('curation', None)
            unique_entries.append(entry)

    rec_by_id = {r['id']: r for r in audit_report['records']}
    entry_by_id = {e['id']: e for e in unique_entries}

    kept_ids_by_cat: dict[str, list[str]] = collections.defaultdict(list)
    archived_map: dict[str, dict] = {}

    for cat in CATEGORY_ORDER:
        cat_entries = [e for e in unique_entries if e['category'] == cat]

        def priority_key(e: dict):
            r = rec_by_id[e['id']]
            is_trend_wave = 0 if r['updated_at'] == BASE_WAVE_TIMESTAMP else 1
            is_color = 0 if r['expression'] == 'mono' else 1
            return (
                is_trend_wave,
                is_color,
                -r['morphology']['anchor_count'],
                r['avg_ai_painterly_score'],
                r['index'],
            )

        color_rep_id = None
        for e in sorted(cat_entries, key=priority_key):
            sid = e['id']
            r = rec_by_id[sid]
            is_trend_wave = r['updated_at'] != BASE_WAVE_TIMESTAMP
            reasons = []
            duplicate_of = None

            # 1. Exclude non-manga AI painterly / 3D airbrush CG color illustrations
            if r['expression'] == 'color' and (
                r['avg_ai_painterly_score'] >= 0.56
                or (r['avg_white_paper_ratio'] < 0.18 and r['max_hue_bins'] >= 4)
            ):
                reasons.append('ai_painterly_cg_illustration')

            # 2. Deduplicate 1-color/2-color palette swaps (keep 1 crisp 2D print-color rep per category)
            if not reasons and r['expression'] == 'color':
                if color_rep_id is not None:
                    reasons.append('color_swap_duplicate' if r['is_color_swap_pattern'] else 'color_palette_variant_duplicate')
                    duplicate_of = color_rep_id

            # 3. Exclude Wave 1-4 trend/location/hobby entries that repeat an already-covered drawing facet tuple
            facet_tuple = (r['expression'], r['line'], r['proportion'], r['finish'])
            if not reasons and is_trend_wave:
                matching = [
                    k for k in kept_ids_by_cat[cat]
                    if (
                        rec_by_id[k]['expression'],
                        rec_by_id[k]['line'],
                        rec_by_id[k]['proportion'],
                        rec_by_id[k]['finish'],
                    ) == facet_tuple
                ]
                if matching:
                    reasons.append('scene_topic_duplicate')
                    duplicate_of = matching[0]

            # 4. Exclude high prompt-skeleton similarity near-duplicates within the same category
            if not reasons:
                for k in kept_ids_by_cat[cat]:
                    if skeleton_similarity(e['prompt']['ja'], entry_by_id[k]['prompt']['ja']) >= 0.38:
                        reasons.append('near_duplicate_morphology_skeleton')
                        duplicate_of = k
                        break

            if reasons:
                meta = {
                    'status': 'archived',
                    'reasons': reasons,
                    'metrics': {
                        'avg_ai_painterly_score': r['avg_ai_painterly_score'],
                        'avg_white_paper_ratio': r['avg_white_paper_ratio'],
                        'morphology_anchors': r['morphology']['anchor_count'],
                    },
                }
                if duplicate_of:
                    meta['duplicate_of'] = duplicate_of
                archived_map[sid] = meta
            else:
                kept_ids_by_cat[cat].append(sid)
                if r['expression'] == 'color':
                    color_rep_id = sid

    kept_set = {sid for sids in kept_ids_by_cat.values() for sid in sids}
    active_entries = []
    archived_entries = []

    for entry in unique_entries:
        sid = entry['id']
        r = rec_by_id[sid]
        if sid in kept_set:
            backlog_flags = []
            if r['portal_only_reference']:
                backlog_flags.append('needs_individual_work_reference')
            if r['scene_contamination_count'] > 0:
                backlog_flags.append('legacy_scene_clause_in_style_prompt')
            if r['tachie_roles']:
                backlog_flags.append('legacy_tachie_sample_pose')
            entry['curation'] = {
                'status': 'active',
                'backlog_flags': backlog_flags,
                'metrics': {
                    'avg_ai_painterly_score': r['avg_ai_painterly_score'],
                    'avg_white_paper_ratio': r['avg_white_paper_ratio'],
                    'morphology_anchors': r['morphology']['anchor_count'],
                },
            }
            active_entries.append(entry)
        else:
            entry['curation'] = archived_map[sid]
            archived_entries.append(entry)

    new_manifest = {
        'schema': manifest['schema'],
        'repository': manifest['repository'],
        'bundles': manifest['bundles'],
        'entries': active_entries,
        'archived_entries': archived_entries,
    }

    reason_counts = collections.Counter(e['curation']['reasons'][0] for e in archived_entries)
    by_category_summary = {}
    for cat in CATEGORY_ORDER:
        cat_active = [e for e in active_entries if e['category'] == cat]
        cat_arch = [e for e in archived_entries if e['category'] == cat]
        by_category_summary[cat] = {
            'active': len(cat_active),
            'active_mono': sum(1 for e in cat_active if e['features']['expression'][0] == 'mono'),
            'active_color': sum(1 for e in cat_active if e['features']['expression'][0] == 'color'),
            'archived': len(cat_arch),
            'active_ids': [e['id'] for e in cat_active],
        }

    report = {
        'total_original_entries': len(unique_entries),
        'active_entries': len(active_entries),
        'active_mono_entries': sum(1 for e in active_entries if e['features']['expression'][0] == 'mono'),
        'active_color_entries': sum(1 for e in active_entries if e['features']['expression'][0] == 'color'),
        'archived_entries': len(archived_entries),
        'archived_by_primary_reason': dict(reason_counts),
        'by_category': by_category_summary,
        'audit_summary_before_curation': audit_report['summary'],
    }
    return new_manifest, report


def cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=ROOT / 'content/gemini-nano-banana-3/catalog.json')
    parser.add_argument('--archive-dir', type=Path, default=ROOT / '.build/archives')
    parser.add_argument('--report', type=Path, default=ROOT / 'content/gemini-nano-banana-3/curation_report.json')
    args = parser.parse_args()

    audit_report = audit_catalog(args.catalog, args.archive_dir)
    manifest = json.loads(args.catalog.read_text(encoding='utf-8'))
    new_manifest, summary_report = curate_manifest(manifest, audit_report)

    args.catalog.write_text(json.dumps(new_manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    args.report.write_text(json.dumps(summary_report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    # Immediately verify cryptographic bundle & member integrity via load_catalog
    rows = load_catalog(args.catalog, args.archive_dir)
    print(json.dumps({
        'verified_active_rows': len(rows),
        'active_mono': summary_report['active_mono_entries'],
        'active_color': summary_report['active_color_entries'],
        'archived_entries': summary_report['archived_entries'],
        'archived_by_primary_reason': summary_report['archived_by_primary_reason'],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(cli())
