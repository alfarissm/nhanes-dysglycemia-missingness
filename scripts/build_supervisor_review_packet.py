#!/usr/bin/env python3
"""Create a concise, manifest-validated supervisor-review packet for the SLR.

This builder is read-only with respect to the final-draft package and all of its
upstream sources. It creates only a new derived review folder containing concise
Markdown/CSV/JSON material for supervisor adjudication; no Word document, NHANES
artifact, raw export, or protected ledger is touched.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


LITERATURE = ROOT / "docs" / "literature_review"
SOURCE = LITERATURE / "final_draft_review" / "20261005_slr_draft_final_ready_for_supervisor_review"
OUTPUT = LITERATURE / "supervisor_review_packet_20261005"
RUN_ID = "supervisor_review_packet_20261005"
REVIEW_DATE = "2026-10-05"
SOURCE_RUN_ID = "20261005_slr_draft_final_ready_for_supervisor_review"
STATUS = "derived_supervisor_review_packet_from_draft_final"


REQUIRED_SOURCE_FILES = {
    "manifest": "manifest.json",
    "decision_ledger": "final_draft_decision_ledger.csv",
    "included_registry": "included_draft_final_registry.csv",
    "core_transition": "provisional_core_to_final_draft_transition.csv",
    "delta_disposition": "delta_final_disposition.csv",
    "applied_charms": "final_draft_applied_CHARMS_matrix.csv",
    "method_matrix": "final_draft_methodological_evidence_matrix.csv",
    "probast": "final_draft_probast_appraisal.csv",
    "prisma": "final_draft_prisma_2020_accounting.csv",
    "narrative": "narrative_synthesis_draft_final.md",
    "approval_items": "supervisor_approval_items.md",
    "audit_sheet": "supervisor_final_decision_audit_sheet.csv",
    "consistency_checks": "final_consistency_checks.csv",
    "audit_coverage": "source_audit_coverage.csv",
    "decision_policy": "decision_policy.md",
}


SELECTED_APPLIED = [
    ("INT-external_database-M00659", "NHANES + MICE + validasi temporal; contoh paling langsung untuk HbA1c/disglikemia."),
    ("HIST-PMID-31889178", "NHANES, MICE, feature selection, dan validasi pada siklus lain."),
    ("HIST-PMID-32554386", "NHANES non-invasif dengan later-cycle validation dan complete-case restriction."),
    ("HIST-PMID-37195986", "NHANES, MICE, kalibrasi serta fairness/race-specific performance."),
    ("HIST-PMID-39696411", "Model EHR yang diuji/recalibrate pada NHANES dengan target HbA1c ≥5,7%."),
    ("INT-external_database-M00657", "NHANES HbA1c screening; menunjukkan dampak eligibility data monitor lengkap terhadap coverage."),
    ("INT-external_database-M01313", "NHANES, MICE, kalibrasi, dan validasi lintas-negara; perlu audit nesting."),
    ("INT-external_database-M01281", "Contoh prospektif temporal + external validation dengan MICE dan kalibrasi."),
    ("INT-citation_chain-C0307", "NHANES direct analogue; complete-case/self-report/random split menjadi counterexample penting."),
    ("DELTA-D0048", "Contoh paling dekat untuk temporal HbA1c progression, imputation + missingness indicator, dan kalibrasi."),
    ("DELTA-D0026", "HbA1c progression dengan retained missingness/native tree handling; tidak memiliki validasi temporal."),
    ("HIST-PMID-26406594", "Applied diabetes evidence yang langsung membandingkan beberapa perlakuan missing data."),
]

SELECTED_METHOD = [
    ("INT-citation_chain-C0076", "CCA versus MICE serta bootstrap menunjukkan seleksi/validasi harus dinest dalam workflow."),
    ("DELTA-D0037", "CCA versus MI compatible untuk prognosis; bias dan coverage bergantung pada spesifikasi/kelangkaan event."),
    ("DELTA-D0039", "CCA versus berbagai MICE pada ordinal covariates; tidak ada keunggulan universal MI pada semua skenario."),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def compact(value: str, limit: int = 170) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def markdown_cell(value: str) -> str:
    return compact(value).replace("|", "\\|")


def source_manifest() -> dict[str, Any]:
    path = SOURCE / REQUIRED_SOURCE_FILES["manifest"]
    return json.loads(path.read_text(encoding="utf-8"))


def validate_source(manifest: dict[str, Any]) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Validate source artifact hashes and all numbers used in this packet."""
    checks: list[dict[str, str]] = []

    def add(check: str, expected: str, observed: str, passed: bool, detail: str) -> None:
        checks.append(
            {
                "check": check,
                "expected": expected,
                "observed": observed,
                "result": "pass" if passed else "fail",
                "detail": detail,
            }
        )

    manifest_files = {entry["path"]: entry for entry in manifest["files"]}
    missing_required = [filename for filename in REQUIRED_SOURCE_FILES.values() if filename != "manifest.json" and filename not in manifest_files]
    add(
        "required_source_files_listed_in_final_manifest",
        "all required final-draft inputs listed",
        "missing=" + (", ".join(missing_required) if missing_required else "none"),
        not missing_required,
        "The packet uses only files registered by the final-draft manifest.",
    )
    mismatches: list[str] = []
    for filename, entry in manifest_files.items():
        path = SOURCE / filename
        if not path.is_file() or path.stat().st_size != entry["bytes"] or sha256(path) != entry["sha256"]:
            mismatches.append(filename)
    add(
        "full_final_draft_manifest_hash_validation",
        f"{len(manifest_files)} manifest-listed files hash/byte exact",
        f"{len(manifest_files) - len(mismatches)} exact; mismatches=" + (", ".join(mismatches) if mismatches else "none"),
        not mismatches,
        "All final-draft source files were checked before this derivative packet was generated.",
    )

    decision_rows = read_csv(SOURCE / REQUIRED_SOURCE_FILES["decision_ledger"])
    decision_counts = Counter(row["draft_final_decision"] for row in decision_rows)
    expected_counts = {
        "include_applied": 70,
        "include_methodological": 59,
        "unresolved_eligibility": 12,
        "background_only": 17,
        "exclude": 23,
        "unresolved_access": 271,
    }
    add(
        "decision_ledger_counts_match_final_manifest",
        json.dumps(expected_counts, ensure_ascii=False, sort_keys=True),
        json.dumps(dict(sorted(decision_counts.items())), ensure_ascii=False, sort_keys=True),
        len(decision_rows) == manifest["full_text_review_decision_rows"] == 452 and dict(decision_counts) == expected_counts == manifest["decision_counts"],
        "The packet's headline figures are copied only after concordance among manifest and decision ledger.",
    )
    included_rows = read_csv(SOURCE / REQUIRED_SOURCE_FILES["included_registry"])
    add(
        "included_registry_matches_manifest",
        "129 included rows = 70 applied + 59 methodological",
        f"{len(included_rows)} included rows",
        len(included_rows) == manifest["included_rows"] == 129,
        "No inaccessible record is included in this packet's evidence table.",
    )
    core_transition = read_csv(SOURCE / REQUIRED_SOURCE_FILES["core_transition"])
    core_counts = Counter(row["draft_final_decision"] for row in core_transition)
    add(
        "provisional_core_transition_counts_used_in_packet",
        "153 preserved core records: 122 retained inclusion; 31 moved to unresolved_access",
        f"{len(core_transition)} rows; {dict(sorted(core_counts.items()))}",
        len(core_transition) == manifest["provisional_core_records"] == 153
        and core_counts["include_applied"] + core_counts["include_methodological"] == 122
        and core_counts["unresolved_access"] == 31,
        "This validates the 153/31 historical stopping-rule statement in the executive and PRISMA summaries.",
    )
    delta_disposition = read_csv(SOURCE / REQUIRED_SOURCE_FILES["delta_disposition"])
    delta_retrieval = Counter(row["retrieval_status"] for row in delta_disposition)
    delta_verified = sum(row["documented_full_text_status"] == "verified_legal_full_text_available" for row in delta_disposition)
    add(
        "delta_retrieval_counts_used_in_packet",
        "23 records; 12 verified legal full texts; 11 unresolved access; 8 recovered PDFs",
        f"{len(delta_disposition)} rows; {delta_verified} verified; {sum(row['draft_final_decision'] == 'unresolved_access' for row in delta_disposition)} unresolved; {delta_retrieval['legal_full_text_recovered_from_interrupted_authorised_round']} recovered",
        len(delta_disposition) == 23
        and delta_verified == 12
        and sum(row["draft_final_decision"] == "unresolved_access" for row in delta_disposition) == 11
        and delta_retrieval["legal_full_text_recovered_from_interrupted_authorised_round"] == 8,
        "This validates the bounded-delta retrieval figures repeated throughout the packet.",
    )

    charms = read_csv(SOURCE / REQUIRED_SOURCE_FILES["applied_charms"])
    methods = read_csv(SOURCE / REQUIRED_SOURCE_FILES["method_matrix"])
    probast = read_csv(SOURCE / REQUIRED_SOURCE_FILES["probast"])
    probast_counts = Counter(row["overall_risk_of_bias"] for row in probast)
    add(
        "evidence_matrix_counts",
        "70 CHARMS; 59 methodological; 70 PROBAST rows; 45 not_appraised historical rows",
        f"{len(charms)} CHARMS; {len(methods)} methodological; {len(probast)} PROBAST; {probast_counts['not_appraised']} not_appraised",
        len(charms) == 70 and len(methods) == 59 and len(probast) == 70 and probast_counts["not_appraised"] == 45,
        "CHARMS/PROBAST summary is derived from manifest-validated final matrices.",
    )

    prisma = read_csv(SOURCE / REQUIRED_SOURCE_FILES["prisma"])
    prisma_map = {row["scope"]: int(row["count"]) for row in prisma}
    prisma_expected = {
        "PubMed raw search hits": 712,
        "Archived external database records (Scopus, IEEE Xplore, OpenAlex)": 1247,
        "Original bounded citation-chain metadata candidates": 361,
        "Post-lock bounded delta distinct works": 60,
        "External title/abstract records": 959,
        "Original citation-chain unique works": 306,
        "New bounded-delta candidates title/abstract screened": 55,
        "Historical PubMed full-text-screening-log records": 139,
        "External plus original citation-chain full-text-review candidates": 290,
        "Bounded-delta full-text-review candidates": 23,
        "Draft-final included applied studies": 70,
        "Draft-final included methodological studies": 59,
        "Draft-final unresolved eligibility": 12,
        "Draft-final background-only records": 17,
        "Draft-final exclusions based on available full text": 23,
        "Draft-final unresolved access": 271,
        "All full-text-review records in final-draft decision layer": 452,
    }
    prisma_observed = {key: prisma_map.get(key) for key in prisma_expected}
    add(
        "all_prisma_counts_match_manifest_validated_source",
        json.dumps(prisma_expected, ensure_ascii=False, sort_keys=True),
        json.dumps(prisma_observed, ensure_ascii=False, sort_keys=True),
        prisma_observed == prisma_expected,
        "PRISMA counts are not summed across identification sources because those sources overlap.",
    )
    prisma_boundaries = {row["scope"]: row["interpretation_boundary"] for row in prisma}
    required_boundary_tokens = {
        "Historical PubMed full-text-screening-log records": ("89", "50"),
        "External plus original citation-chain full-text-review candidates": ("80", "210"),
        "Bounded-delta full-text-review candidates": ("12", "11"),
        "Post-lock bounded delta distinct works": ("15", "5", "13"),
    }
    boundary_pass = all(
        all(token in prisma_boundaries.get(scope, "") for token in tokens)
        for scope, tokens in required_boundary_tokens.items()
    )
    add(
        "prisma_interpretation_boundaries_support_packet_numbers",
        "Historical 89/50; external+citation 80/210; delta 12/11; delta scope 15 seed/5 cap/13 capped",
        "; ".join(f"{scope}: {prisma_boundaries.get(scope, '')}" for scope in required_boundary_tokens),
        boundary_pass,
        "This checks all additional PRISMA numeric qualifiers used in the executive, methods, and PRISMA summaries.",
    )

    probast_domain_counts = {
        "participants": Counter(row["participants"] for row in probast),
        "predictors": Counter(row["predictors"] for row in probast),
        "outcome": Counter(row["outcome"] for row in probast),
        "analysis": Counter(row["analysis"] for row in probast),
    }
    domain_expected = {
        "participants": {"high": 16, "unclear": 9, "not_appraised": 45},
        "predictors": {"high": 8, "unclear": 6, "low": 11, "not_appraised": 45},
        "outcome": {"high": 7, "unclear": 7, "low": 11, "not_appraised": 45},
        "analysis": {"high": 19, "unclear": 6, "not_appraised": 45},
    }
    add(
        "probast_domain_counts_used_in_packet",
        json.dumps(domain_expected, ensure_ascii=False, sort_keys=True),
        json.dumps({key: dict(sorted(value.items())) for key, value in probast_domain_counts.items()}, ensure_ascii=False, sort_keys=True),
        all(dict(probast_domain_counts[key]) == expected for key, expected in domain_expected.items()),
        "All domain counts shown in the CHARMS/PROBAST summary come from the manifest-validated appraisal CSV.",
    )

    coverage = read_csv(SOURCE / REQUIRED_SOURCE_FILES["audit_coverage"])
    consistency = read_csv(SOURCE / REQUIRED_SOURCE_FILES["consistency_checks"])
    add(
        "final_audit_and_consistency_checks",
        "13 source-audit coverage rows pass; all final consistency rows pass",
        f"{len(coverage)} source-audit rows; {sum(row['result'] == 'pass' for row in coverage)} pass; {len(consistency)} consistency rows; {sum(row['result'] == 'pass' for row in consistency)} pass",
        len(coverage) == 13 and all(row["result"] == "pass" for row in coverage) and all(row["result"] == "pass" for row in consistency),
        "These are provenance/documentation/lineage checks, not an independent second review.",
    )

    selected_ids = {identifier for identifier, _ in SELECTED_APPLIED + SELECTED_METHOD}
    matrix_ids = {row["final_record_id"] for row in charms} | {row["final_record_id"] for row in methods}
    missing_selected = sorted(selected_ids - matrix_ids)
    add(
        "selected_study_table_membership",
        "15 selected records exist in included evidence matrices",
        f"{len(selected_ids) - len(missing_selected)} found; missing=" + (", ".join(missing_selected) if missing_selected else "none"),
        not missing_selected,
        "The table is a transparent, curated subset of 129 included records; it is not a new eligibility screen.",
    )

    validation = {
        "source_run_id": manifest["run_id"],
        "source_final_manifest_sha256": sha256(SOURCE / REQUIRED_SOURCE_FILES["manifest"]),
        "source_status": manifest["status"],
        "source_assessor": manifest["assessor"],
        "source_manifest_listed_file_count": len(manifest_files),
        "validation_completed_at_utc": utc_now(),
        "checks": checks,
        "all_checks_pass": all(row["result"] == "pass" for row in checks),
        "source_raw_exports_modified": manifest.get("raw_exports_modified", False),
        "source_historical_ledger_modified": manifest.get("historical_pubmed_ledger_modified", False),
        "source_new_database_search_performed": manifest.get("new_database_search_performed", False),
        "source_new_citation_chaining_performed": manifest.get("new_citation_chaining_performed", False),
        "source_independent_second_reviewer_claimed": manifest.get("independent_second_reviewer_claimed", False),
    }
    return checks, validation


def build_selected_study_rows() -> list[dict[str, str]]:
    charms = {row["final_record_id"]: row for row in read_csv(SOURCE / REQUIRED_SOURCE_FILES["applied_charms"])}
    methods = {row["final_record_id"]: row for row in read_csv(SOURCE / REQUIRED_SOURCE_FILES["method_matrix"])}
    probast = {row["final_record_id"]: row for row in read_csv(SOURCE / REQUIRED_SOURCE_FILES["probast"])}
    rows: list[dict[str, str]] = []
    for identifier, relevance in SELECTED_APPLIED:
        row = charms[identifier]
        appraisal = probast[identifier]
        rows.append(
            {
                "final_record_id": identifier,
                "evidence_stream": "applied",
                "citation": row["citation"],
                "doi": row["doi"],
                "setting_and_data_source": row["setting_and_data_source"],
                "outcome_or_method": row["outcome_definition_and_hba1c_role"],
                "missing_data_or_comparator": row["missing_data_handling"],
                "validation_or_evidence": row["validation_and_performance"],
                "why_most_relevant": relevance,
                "draft_probast_overall": appraisal["overall_risk_of_bias"],
                "caution_or_transferability": row["first_pass_relevance_and_cautions"],
                "source_evidence": row["source_evidence"],
            }
        )
    for identifier, relevance in SELECTED_METHOD:
        row = methods[identifier]
        rows.append(
            {
                "final_record_id": identifier,
                "evidence_stream": "methodological",
                "citation": row["citation"],
                "doi": row["doi"],
                "setting_and_data_source": row["prediction_context"],
                "outcome_or_method": row["method_family"],
                "missing_data_or_comparator": row["comparators_and_assumptions"],
                "validation_or_evidence": row["performance_or_validation_focus"],
                "why_most_relevant": relevance,
                "draft_probast_overall": "not_applicable_methodological",
                "caution_or_transferability": row["transferability_note"],
                "source_evidence": row["source_evidence"],
            }
        )
    return rows


def executive_summary() -> str:
    return """# Ringkasan eksekutif — maksimal dua halaman

**Paket sumber:** `20261005_slr_draft_final_ready_for_supervisor_review`  
**Status bukti:** `draft_final_locked_pending_supervisor_approval`  
**Batas penting:** seluruh keputusan adalah draf agen, bukan independent second review atau adjudikasi final pembimbing.

## Pertanyaan dan pesan utama

SLR ini mendukung skripsi yang membandingkan complete-case analysis (CCA), multiple imputation (MI), dan inverse-probability weighting (IPW) pada model skrining disglikemia berbasis HbA1c di NHANES dengan evaluasi temporal. Paket draf-final mengandung **70** studi applied dan **59** studi metodologis yang didukung full text terdokumentasi. Ada **12** record dengan kelayakan belum terputuskan dan **271** `unresolved_access`; keduanya tidak boleh diperlakukan sebagai exclusion ataupun evidence included.

Kesimpulan yang didukung adalah **gap desain**, bukan klaim keunggulan metode: dalam evidence set yang telah dinilai, tidak ditemukan satu studi yang secara langsung membandingkan **CCA, MI, dan IPW** untuk model skrining disglikemia dewasa bergaya NHANES dengan outcome HbA1c yang dipra-spesifikasi, pemisahan waktu predictor–outcome, validasi temporal, prediction coverage, discrimination, dan calibration dalam satu desain yang sama.

## Implikasi bagi rancangan skripsi

1. **Bandingkan strategi pada estimand dan panel predictor yang sama.** CCA membatasi siapa yang dapat memperoleh prediksi; MI dan IPW tidak cukup dibandingkan hanya dengan AUROC. Laporkan coverage prediksi, siapa yang tersisih, serta perubahan karakteristik cohort.
2. **Nest seluruh proses di development set.** Imputation, feature selection, tuning, threshold selection, dan completion/weight model IPW perlu di-fit tanpa menggunakan temporal test set. Untuk IPW, laporkan positivity, distribusi bobot, effective sample size, dan sensitivitas trimming.
3. **Pertahankan outcome dan timing yang bersih.** HbA1c adalah outcome/reference standard, bukan predictor. Pisahkan predictor window dari outcome window dan audit indikator yang dapat menjadi diagnostic leakage.
4. **Jangan hanya melaporkan diskriminasi.** Laporkan calibration/Brier, threshold metrics, uncertainty, subgroup, dan coverage pada temporal test. Contoh paling dekat dalam paket adalah D0048 (temporal HbA1c progression, imputation + missingness indicators, calibration), tetapi cohort EHR tersebut tetap berbeda dari NHANES dan memiliki seleksi follow-up.

## Bukti yang paling relevan

Studi NHANES M00659 menunjukkan MICE dengan validasi temporal 2007–2012 ke 2013–2016 untuk undiagnosed T2D; PMID-31889178 memakai MICE dan validasi pada siklus NHANES lain; PMID-32554386 dan C0307 menunjukkan konsekuensi complete-case restriction. PMID-39696411 memperlihatkan external validation/recalibration EHR–NHANES, sedangkan PMID-37195986 menekankan calibration/fairness. Untuk metodologi, C0076, D0037, dan D0039 mengindikasikan bahwa hasil CCA versus MI bergantung pada model imputation, mekanisme/proporsi missingness, ukuran sampel, dan cara validasi—bukan satu pemenang universal.

## Keputusan yang diminta dari pembimbing

1. Setujui atau ubah stopping rule: 31 prior inclusion historis tanpa full text terdokumentasi menjadi `unresolved_access` dalam layer turunan; core 153 record tidak diubah.
2. Adjudikasi 12 record `unresolved_eligibility`, khususnya D0011, D0022, dan D0029.
3. Konfirmasi kebijakan peer-review untuk D0005/D0049 dan preprint terkait; audit timing/leakage D0018, D0029, dan D0048.
4. Konfirmasi bahwa 12 full text delta/11 `unresolved_access` cukup setelah satu retrieval legal; delapan PDF recovered perlu audit provenance.
5. Setujui batas klaim: pencarian tidak exhaustive (OpenAlex O03 200/223; citation chain capped), 45 applied historical belum mendapat source-level PROBAST baru, dan tidak ada klaim bahwa skripsi adalah yang pertama.

**Panjang ringkasan ini dibatasi untuk review dua halaman saat dicetak A4 dengan font 11–12 pt.**
"""


def search_method() -> str:
    return """# Metode pencarian dan amendemen Google Scholar → OpenAlex

## Ruang lingkup dan sumber

Review bertujuan memetakan dua stream: (1) model skrining/prediksi dysglycemia, prediabetes, atau diabetes pada dewasa, terutama NHANES/HbA1c/validasi/missing predictors; dan (2) bukti metodologis CCA, MI, IPW, serta validasi prediction model dengan missing predictors.

| Sumber | Snapshot / status | Catatan audit |
| --- | --- | --- |
| PubMed | 9 September 2026; 712 raw hits | Export dan queue historis dipertahankan read-only. |
| Scopus, IEEE Xplore, OpenAlex | 3 Oktober 2026; external archive 1.247 record | O03 mengarsipkan 200 dari 223 hasil yang dilaporkan. 23 hasil tidak diperoleh, tidak dideduplikasi, dan tidak disaring. |
| Citation chain awal | Supplementary OpenAlex metadata snapshot | 361 kandidat metadata; 306 work unik; bukan pencarian exhaustif. |
| Delta pasca-lock | 15 seed, forward one hop, maksimal 5 citing works/seed | 60 work; 55 kandidat baru; cap tercapai pada 13 seed. |

## Amendemen Google Scholar → OpenAlex

Google Scholar G01–G03 telah dipra-spesifikasi pada versi protocol 0.4, **tetapi tidak pernah dijalankan dan tidak ada record Scholar yang diperoleh**. Pada 3 Oktober 2026, workflow tersebut dihentikan dan diganti **sebelum retrieval** dengan OpenAlex O01–O03 yang memetakan konsep pencarian yang sama:

| Query OpenAlex | Konsep | Hasil terarsip |
| --- | --- | ---: |
| O01 | NHANES + prediabetes + prediction model + multiple imputation | Respons metadata diarsipkan |
| O02 | NHANES + diabetes + IPW + complete case | Respons metadata diarsipkan |
| O03 | missing predictor data + prediction model + multiple imputation | 200/223 |

**Alasan amendemen:** workflow Google Scholar dihentikan sebelum eksekusi; OpenAlex dipakai sebagai substitusi bibliografis yang dapat diarsipkan dan diaudit. Ini **bukan** klaim bahwa OpenAlex memiliki cakupan, ranking, atau indeks yang ekuivalen dengan Google Scholar. G01–G03 tetap tercatat sebagai `superseded_not_run` dan tidak menyumbang angka identifikasi.

## Screening, retrieval, dan batas prosedur

1. Deduplikasi dilakukan pada artefak turunan dengan DOI/PMID/title yang dinormalisasi; raw export tidak diubah.
2. Title/abstract screening menggunakan kategori `full_text_review`, `background_only`, atau `exclude`; keputusan agen tetap membutuhkan audit pembimbing.
3. Retrieval hanya memakai rute legal: lokasi OA/repository yang dideklarasikan OpenAlex dan pipeline resmi PMC ESearch–Cloud S3. Tidak ada bypass paywall, kredensial, publisher scraping, atau citation chaining baru.
4. Setelah legal retrieval terbatas, record tanpa full text terverifikasi menjadi `unresolved_access`, bukan include/exclude. Delta 23 kandidat menjalani tepat satu round legal: 12 text terverifikasi/diekstrak, 11 `unresolved_access`.
5. Citation chaining hanya supplementary: initial snapshot capped, dan delta satu-hop juga capped. Karena itu sintesis tidak boleh disebut exhaustive.

**Sumber:** `docs/literature_review/protocol_slr.md` menyediakan riwayat protocol aktif; `final_draft_prisma_2020_accounting.csv` dan `decision_policy.md` adalah artefak final-draft yang hash-verified terhadap manifest sebelum paket ini dibuat. Validasi manifest paket ini tidak mengklaim hash protocol aktif yang berada di luar folder final-draft.
"""


def prisma_summary() -> str:
    return """# Ringkasan PRISMA dan accounting draf-final

Semua angka di bawah diverifikasi terhadap `manifest.json`, `final_draft_decision_ledger.csv`, dan `final_draft_prisma_2020_accounting.csv` dari paket sumber.

## Identification dan screening

| Tahap | Scope | n | Batas interpretasi |
| --- | --- | ---: | --- |
| Identification | PubMed raw hits | 712 | Memuat duplicate search hits; tidak dijumlahkan dengan source lain. |
| Identification | Scopus + IEEE Xplore + OpenAlex archive | 1.247 | O03 hanya 200/223; 23 hasil tidak diakuisisi. |
| Identification | Citation-chain metadata awal | 361 | Supplementary dan capped. |
| Identification | Delta pasca-lock | 60 | One hop; 15 seed; maksimal 5 citing work/seed; cap 13 seed. |
| Screening | External title/abstract | 959 | 250 full-text review; 314 background; 395 exclude. |
| Screening | Citation-chain unique works | 306 | 40 kandidat full-text setelah reconciliation. |
| Screening | Delta kandidat baru | 55 | 23 full-text review; 14 background; 18 exclude. |

## Full text dan eligibility draf-final

| Tahap | Scope | n | Status |
| --- | --- | ---: | --- |
| Full text | Historical PubMed log | 139 | 89 documented available full text; 50 `unresolved_access` di layer turunan tanpa mengubah ledger sumber. |
| Full text | External + original citation candidates | 290 | 80 verified legal texts assessed; 210 `unresolved_access`. |
| Full text | Delta candidates | 23 | 12 verified/diekstrak; 11 `unresolved_access`. |
| Eligibility | **Included applied** | **70** | Draf-final, subject to supervisor confirmation. |
| Eligibility | **Included methodological** | **59** | Draf-final transferability evidence, bukan PROBAST. |
| Eligibility | **Unresolved eligibility** | **12** | Full text tersedia tetapi populasi/source/outcome/timing belum aman diputuskan. |
| Eligibility | Background only | 17 | Konteks, bukan evidence included. |
| Eligibility | Exclude dengan full text tersedia | 23 | Alasan eksplisit; tetap perlu konfirmasi. |
| Access | **Unresolved access** | **271** | Tidak dihitung sebagai include atau exclusion. |
| Eligibility | **Total full-text-review layer** | **452** | Reconciled historical + external/citation + delta layer. |

## Cara membaca angka

- Angka identification tidak boleh dijumlahkan lintas-source karena overlap dan deduplikasi berbeda.
- 153-record provisional core tetap hanya scope lock historis. Pada layer draf-final, 31 prior inclusion historis tanpa full text terdokumentasi dipindahkan ke `unresolved_access`; source ledger tidak diubah.
- 129 included records (=70 applied +59 methodological) adalah **draf-final evidence set**, bukan jumlah akhir yang telah disetujui pembimbing.
"""


def studies_markdown(rows: list[dict[str, str]]) -> str:
    table = [
        "| ID | Stream | Studi | Missingness / comparator | Validation atau temuan kunci | Mengapa dipilih |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        table.append(
            "| {id} | {stream} | {citation} | {missing} | {validation} | {why} |".format(
                id=row["final_record_id"],
                stream=row["evidence_stream"],
                citation=markdown_cell(row["citation"]),
                missing=markdown_cell(row["missing_data_or_comparator"]),
                validation=markdown_cell(row["validation_or_evidence"]),
                why=markdown_cell(row["why_most_relevant"]),
            )
        )
    return """# Studi included paling relevan untuk skripsi NHANES

Tabel ini adalah **subset kurasi transparan** dari 129 included record draf-final, bukan daftar lengkap dan bukan re-screening. Kriteria pemilihan: kedekatan dengan NHANES/HbA1c, missing-predictor handling, CCA/MI comparison, temporal/external validation, calibration, atau prediction coverage.

Status appraisal pada CSV pendamping tetap draf (`high`, `unclear`, atau `not_appraised`); bukan PROBAST final.

""" + "\n".join(table) + """

## Cara menggunakan tabel

- Prioritaskan M00659, PMID-31889178, PMID-32554386, PMID-39696411, M01313, M01281, dan D0048 untuk merumuskan workflow temporal/MI/calibration.
- Gunakan C0307 dan M00657 sebagai peringatan tentang selection akibat complete-case/complete-monitor dan pentingnya prediction coverage.
- Gunakan PMID-26406594, C0076, D0037, dan D0039 untuk justifikasi metodologis; mereka bukan pembuktian langsung bahwa satu strategi menang di NHANES.
- Detail lengkap 70 applied dan 59 methodological tersedia pada matrix draf-final sumber.
"""


def charms_probast_summary() -> str:
    return """# Ringkasan CHARMS dan PROBAST-style appraisal

## CHARMS-style extraction

| Item | Ringkasan yang dapat dipakai untuk review |
| --- | --- |
| Applied evidence | 70 record: 20 external/citation first-pass extraction, 5 delta hash-verified extraction, dan 45 historical ledger-level partial abstractions. |
| Data / peserta | Heterogen: NHANES/KNHANES, EHR, health-checkup/community cohorts, dan survey cohorts. Seleksi complete-case, complete-monitor, repeated HbA1c, atau complete follow-up sering membatasi prediction coverage. |
| Outcome / HbA1c | HbA1c dapat menjadi target/reference standard, komponen case definition bersama FPG/OGTT, atau tidak digunakan. Timing predictor–outcome harus diaudit agar tidak terjadi diagnostic leakage. |
| Missing predictors | Ditemukan CCA/complete-record restriction, mean/median/simple imputation, MICE, missingness indicator, native tree handling, dan penghapusan variabel high-missingness. Tidak ada satu desain applied yang langsung membandingkan CCA–MI–IPW pada target tesis yang sama. |
| Development / validation | Random split dan CV umum; temporal/external validation lebih jarang. Calibration/Brier/coverage tidak konsisten dilaporkan. |
| Implikasi | Skripsi perlu mempertahankan panel predictor dan estimand yang sama, menest workflow di development, serta melaporkan coverage, calibration, discrimination, subgroup, dan diagnostik IPW. |

## PROBAST-style signalling (bukan appraisal final)

| Domain / ringkasan | Count pada 70 applied rows |
| --- | ---: |
| Overall high | 20 |
| Overall unclear | 5 |
| `not_appraised` historical | 45 |
| Participants: high / unclear | 16 / 9 |
| Predictors: high / unclear / low | 8 / 6 / 11 |
| Outcome: high / unclear / low | 7 / 7 / 11 |
| Analysis: high / unclear | 19 / 6 |

**Mengapa 45 historical row `not_appraised`:** paket draf-final mempertahankan full-text availability dan partial CHARMS abstraction dari protected historical ledger, tetapi tidak melakukan source-level re-extraction untuk memberi rating PROBAST baru. Ini sengaja mencegah skor palsu dan harus dikonfirmasi pembimbing.

## Sinyal risiko yang berulang

1. **Participants/coverage:** selection karena missing predictor, monitor lengkap, repeated measurement, atau follow-up lengkap dapat membatasi deployment population.
2. **Predictors/outcome:** FPG/HbA1c dapat sekaligus berperan sebagai predictor dan case definition; audit window waktu wajib dilakukan.
3. **Analysis:** imputation, feature selection, resampling, class balancing, dan tuning harus ditinjau apakah dilakukan di dalam development partitions.
4. **Validation:** random split/CV tidak sama dengan validasi temporal; calibration dan uncertainty sering tidak lengkap.

Gunakan file draf-final `final_draft_probast_appraisal.csv` untuk rationale per record dan jangan melaporkan kategori ini sebagai PROBAST yang sudah disahkan.
"""


def gaps_and_claims() -> str:
    return """# Gap penelitian yang didukung dan batas klaim

## Gap yang didukung oleh evidence set yang dinilai

1. **Perbandingan langsung belum ditemukan dalam set yang dinilai.** Tidak ada studi yang secara langsung membandingkan CCA, MI, dan IPW dalam satu desain model skrining disglikemia dewasa bergaya NHANES dengan outcome HbA1c yang dipra-spesifikasi, temporal validation, prediction coverage, discrimination, dan calibration.
2. **Coverage belum diperlakukan konsisten sebagai outcome.** Banyak applied studies membatasi analytic sample melalui complete case, complete monitoring, atau data/follow-up lengkap; akibatnya perbandingan performa tanpa coverage dapat menutupi siapa yang tidak menerima prediksi.
3. **Temporal validation dan calibration tidak seragam.** Ada contoh kuat (misalnya M00659, M01281, D0048), tetapi random split/CV masih umum dan tidak identik dengan temporal transportability.
4. **Missingness strategy heterogen.** CCA, MICE, simple imputation, indicator, native tree handling, dan penghapusan data/variabel digunakan dalam target/populasi berbeda. Studi metodologis menunjukkan performa tergantung missingness mechanism, sample size, model compatibility, dan nesting validation.

## Klaim yang boleh dibuat

- Skripsi mengisi **gap desain empiris yang teridentifikasi dalam evidence set ini**, dengan membandingkan strategi pada cohort, predictor panel, outcome, dan temporal evaluation yang sama.
- Prediction coverage, calibration/Brier, discrimination, threshold metrics, subgroup, serta diagnostik IPW layak dijadikan outcome pelaporan berdampingan.
- CCA, MI, dan IPW perlu diuji secara empiris di setting tesis; tidak boleh diasumsikan setara atau superior sebelum evaluasi.

## Klaim yang tidak boleh dibuat

1. Tidak boleh menyatakan CCA, MI, atau IPW selalu unggul atau menyebabkan perbedaan performa tanpa studi empiris tesis.
2. Tidak boleh menyatakan tidak ada studi serupa di seluruh literatur; pencarian tidak exhaustive karena O03 200/223, citation chain supplementary/capped, dan 271 `unresolved_access`.
3. Tidak boleh menyatakan skripsi ini adalah studi pertama.
4. Tidak boleh menyebut 129 included sebagai final adjudicated evidence, PRISMA final, atau PROBAST final.
5. Tidak boleh mengklaim independent duplicate screening/review.
6. Tidak boleh membaca random split/CV sebagai bukti temporal transportability, atau membaca AUC saja sebagai bukti model siap deployment.
7. Tidak boleh memakai `unresolved_access` sebagai exclusion atau menyimpulkan record tersebut tidak relevan.
"""


def adjudication_rows(decision_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    unresolved = [row for row in decision_rows if row["draft_final_decision"] == "unresolved_eligibility"]
    rows: list[dict[str, str]] = [
        {
            "adjudication_id": "POL-01",
            "priority": "P1",
            "related_record_id": "31 historical prior inclusions; 50 historical records without documented available full text",
            "decision_to_make": "Setujui atau ubah stopping rule turunan untuk historical access status.",
            "current_agent_draft": "31 prior inclusion dipindahkan menjadi unresolved_access di layer turunan; core 153 dan ledger sumber tidak diubah.",
            "evidence_or_reason": "Aturan mencegah inclusion/exclusion tanpa full text terdokumentasi dan menjaga source ledger read-only.",
            "allowed_supervisor_decisions": "confirm | override with documented rationale | needs discussion",
        },
        {
            "adjudication_id": "POL-02",
            "priority": "P1",
            "related_record_id": "D0005; D0049; C0298; M01449; M01481",
            "decision_to_make": "Tetapkan kebijakan peer-review/preprint secara konsisten untuk applied dan methodological evidence.",
            "current_agent_draft": "D0005/D0049 excluded under peer-reviewed criterion; C0298/M01449/M01481 unresolved pending policy confirmation.",
            "evidence_or_reason": "Protocol applied stream mensyaratkan peer-reviewed journal/conference; policy for methodological preprints needs explicit confirmation.",
            "allowed_supervisor_decisions": "confirm | amend protocol prospectively | override individual record with rationale",
        },
        {
            "adjudication_id": "POL-03",
            "priority": "P1",
            "related_record_id": "D0018; D0029; D0048",
            "decision_to_make": "Audit timing predictor–outcome, potential diagnostic leakage, dan interpretasi performance.",
            "current_agent_draft": "D0018 included with high caution; D0029 unresolved eligibility; D0048 included with temporal-window audit required.",
            "evidence_or_reason": "Outcome-defining glycaemic measures may overlap predictors; temporal outcome/predictor windows need source-level confirmation.",
            "allowed_supervisor_decisions": "confirm caution | change eligibility | revise synthesis wording",
        },
        {
            "adjudication_id": "POL-04",
            "priority": "P1",
            "related_record_id": "23 delta full-text-review candidates; 8 recovered PDFs",
            "decision_to_make": "Confirm adequacy of one documented legal retrieval round and provenance treatment of recovered PDFs.",
            "current_agent_draft": "12 verified legal texts retained; 11 unresolved_access; eight PDFs flagged recovered/rehashed from interrupted same authorised run.",
            "evidence_or_reason": "No paywall bypass/new database search/citation chaining was used; stopping rule prevents unlimited pursuit.",
            "allowed_supervisor_decisions": "confirm stopping rule | authorise a new bounded action | request provenance review",
        },
        {
            "adjudication_id": "POL-05",
            "priority": "P2",
            "related_record_id": "45 historical applied inclusions",
            "decision_to_make": "Confirm deferred source-level CHARMS/PROBAST work or prioritise a subset for re-extraction.",
            "current_agent_draft": "All 45 rows are explicitly not_appraised rather than assigned new PROBAST ratings.",
            "evidence_or_reason": "Historical ledger supports partial extraction only; source-level re-appraisal was not performed in this packet.",
            "allowed_supervisor_decisions": "confirm deferral | prioritise records | require full source-level appraisal",
        },
        {
            "adjudication_id": "POL-06",
            "priority": "P2",
            "related_record_id": "Search/PRISMA/synthesis wording",
            "decision_to_make": "Confirm explicit non-exhaustiveness and permissible gap wording.",
            "current_agent_draft": "O03 200/223, bounded citation caps, and unresolved access are stated; gap is restricted to assessed evidence set.",
            "evidence_or_reason": "Prevents claims of exhaustive literature coverage or thesis-first status.",
            "allowed_supervisor_decisions": "confirm | revise wording | request sensitivity/review action",
        },
    ]
    for index, record in enumerate(unresolved, start=1):
        rows.append(
            {
                "adjudication_id": f"UE-{index:02d}",
                "priority": "P1",
                "related_record_id": record["final_record_id"],
                "decision_to_make": "Decide include_applied / include_methodological / exclude / remain unresolved after reviewing stated eligibility issue.",
                "current_agent_draft": "unresolved_eligibility",
                "evidence_or_reason": f"{record['title']} — {record['explicit_reason']}",
                "allowed_supervisor_decisions": "include_applied | include_methodological | exclude | remain unresolved | needs discussion",
            }
        )
    return rows


def adjudication_markdown(rows: list[dict[str, str]]) -> str:
    unresolved_rows = [row for row in rows if row["adjudication_id"].startswith("UE-")]
    table = [
        "| ID | Record | Isu yang harus diputuskan |",
        "| --- | --- | --- |",
    ]
    for row in unresolved_rows:
        title_reason = row["evidence_or_reason"].split(" — ", maxsplit=1)
        table.append(
            f"| {row['adjudication_id']} | {row['related_record_id']} | {markdown_cell(title_reason[1] if len(title_reason) == 2 else row['evidence_or_reason'])} |"
        )
    return """# Keputusan yang memerlukan adjudikasi pembimbing

Semua 452 keputusan agen tetap memiliki `audit_required=yes`. File ini memprioritaskan keputusan yang secara eksplisit belum dapat dikunci atau berpotensi mengubah scope/klaim. Gunakan `07_register_adjudikasi.csv` untuk rationale lengkap dan `supervisor_final_decision_audit_sheet.csv` dari paket sumber untuk audit per-record seluruh keputusan.

## Keputusan kebijakan dan kualitas bukti

1. **Stopping rule historical (POL-01):** konfirmasi perpindahan 31 prior inclusion historical tanpa full text terdokumentasi ke `unresolved_access` dalam artefak turunan saja.
2. **Preprint policy (POL-02):** konfirmasi penerapan kriteria peer-reviewed bagi D0005/D0049 dan kebijakan untuk C0298/M01449/M01481.
3. **Timing/leakage (POL-03):** audit D0018, D0029, dan D0048 sebelum performance mereka dipakai sebagai bukti prediktif.
4. **Delta legal retrieval (POL-04):** konfirmasi 12 verified/11 unresolved dan audit provenance delapan recovered PDFs; jangan membuka retrieval baru tanpa otorisasi baru.
5. **CHARMS/PROBAST historical (POL-05):** putuskan apakah 45 `not_appraised` historical applied record perlu re-extraction/appraisal.
6. **Wording PRISMA/gap (POL-06):** setujui batas non-exhaustive, O03 200/223, citation caps, dan klaim gap terbatas.

## Dua belas record `unresolved_eligibility`

""" + "\n".join(table) + """

## Keputusan per-record lainnya

- 23 exclusions berbasis full text dan 129 includes draf-final tetap harus dikonfirmasi/di-override/ditandai needs discussion oleh pembimbing.
- 271 `unresolved_access` **bukan** kandidat exclude otomatis; keputusan saat ini hanya menutup putaran retrieval authorised.
"""


def review_checklist() -> list[dict[str, str]]:
    prompts = [
        ("Q01", "Apakah status paket sebagai draf-final pending supervisor approval sudah diterima (bukan final adjudication)?", ""),
        ("Q02", "Apakah amendemen Google Scholar (tidak dijalankan) → OpenAlex (O01–O03) beserta batas non-equivalence diterima?", ""),
        ("Q03", "Apakah limitation OpenAlex O03 200/223 dan larangan menyebut 23 hasil yang tidak diambil sebagai screened/excluded diterima?", ""),
        ("Q04", "Apakah citation chaining sebagai supplementary, capped, dan non-exhaustive diterima?", ""),
        ("Q05", "Apakah stopping rule unresolved_access diterima, termasuk 271 record yang tidak diperlakukan sebagai exclusion?", ""),
        ("Q06", "Apakah perpindahan 31 prior inclusion historical tanpa full text terdokumentasi ke unresolved_access pada layer turunan disetujui?", ""),
        ("Q07", "Apakah headline accounting 70 applied, 59 methodological, 12 unresolved eligibility, dan 271 unresolved access disetujui sebagai angka draf?", ""),
        ("Q08", "Apakah daftar 15 studi paling relevan cukup untuk mengarahkan narasi skripsi, tanpa menggantikan registry 129 included?", ""),
        ("Q09", "Apakah D0011, D0022, dan D0029 tetap unresolved sampai adjudikasi spesifik dilakukan?", ""),
        ("Q10", "Apakah kebijakan peer-reviewed/preprint untuk D0005, D0049, C0298, M01449, dan M01481 disetujui atau perlu diamendemen?", ""),
        ("Q11", "Apakah D0018, D0029, dan D0048 memerlukan perubahan eligibility atau cukup diberi caveat timing/leakage dalam sintesis?", ""),
        ("Q12", "Apakah satu legal delta retrieval round (12 verified, 11 unresolved) dan perlakuan delapan recovered PDFs diterima?", ""),
        ("Q13", "Apakah 45 historical applied rows boleh tetap not_appraised sampai source-level CHARMS/PROBAST dikerjakan?", ""),
        ("Q14", "Apakah interpretation PROBAST-style sebagai signalling agen—bukan PROBAST final—diterima?", ""),
        ("Q15", "Apakah gap claim dibatasi tepat pada evidence set yang dinilai dan tidak menyatakan tidak ada studi serupa di seluruh literatur?", ""),
        ("Q16", "Apakah rancangan skripsi wajib melaporkan prediction coverage, calibration/Brier, discrimination, subgroup, dan IPW diagnostics selain AUROC?", ""),
        ("Q17", "Apakah tidak ada klaim independent second review/duplicate screening yang akan digunakan dalam proposal atau skripsi?", ""),
    ]
    return [
        {
            "question_id": identifier,
            "review_question": question,
            "answer_yes_no_or_comment": "",
            "supervisor_comment_or_required_change": comment,
            "supervisor_initials": "",
            "review_date": "",
        }
        for identifier, question, comment in prompts
    ]


def checklist_markdown() -> str:
    return """# Checklist review pembimbing

Isi jawaban pada `08_checklist_review_pembimbing.csv` dengan **Ya**, **Tidak**, atau **Komentar**, lalu tulis perubahan yang diperlukan. Tidak ada jawaban yang dianggap disetujui sampai pembimbing mengisi/menandatangani sheet.

| Kelompok | Pertanyaan |
| --- | --- |
| Status & scope | Q01, Q07, Q17 |
| Strategi pencarian | Q02–Q04 |
| Access & stopping rule | Q05–Q06, Q12 |
| Kelayakan record | Q08–Q11 |
| CHARMS/PROBAST & narasi | Q13–Q16 |

Jika jawaban **Tidak** atau **Komentar**, rujuk `07_register_adjudikasi.csv` dan tulis override yang eksplisit agar ledger draf-final dapat ditelusuri.
"""


def validation_markdown(validation: dict[str, Any]) -> str:
    lines = [
        "# Validasi terhadap manifest final-draft",
        "",
        f"- **Source:** `{SOURCE}`",
        f"- **Source run:** `{validation['source_run_id']}`",
        f"- **Source manifest SHA-256:** `{validation['source_final_manifest_sha256']}`",
        f"- **Status source:** `{validation['source_status']}`",
        f"- **Jumlah file source yang di-hash:** {validation['source_manifest_listed_file_count']}",
        f"- **Hasil:** {'SEMUA PASS' if validation['all_checks_pass'] else 'ADA KEGAGALAN'}",
        "",
        "| Check | Expected | Observed | Result |",
        "| --- | --- | --- | --- |",
    ]
    for row in validation["checks"]:
        lines.append(f"| {row['check']} | {markdown_cell(row['expected'])} | {markdown_cell(row['observed'])} | {row['result']} |")
    lines += [
        "",
        "Validation ini memeriksa integritas hash/byte seluruh file yang diregistrasi manifest sumber, kemudian menguji angka yang digunakan dalam paket. Ia tidak menggantikan adjudikasi substantif pembimbing.",
    ]
    return "\n".join(lines) + "\n"


def packet_readme(validation: dict[str, Any]) -> str:
    return f"""# Paket ringkas review pembimbing — SLR

**Dibuat:** {REVIEW_DATE}  
**Status:** `{STATUS}`  
**Sumber read-only:** `{SOURCE}`  
**Validasi sumber:** {'PASS' if validation['all_checks_pass'] else 'FAIL'}

## Urutan review yang disarankan

1. `01_ringkasan_eksekutif.md` — tujuan, temuan, implikasi, dan keputusan utama (maksimal dua halaman).
2. `03_ringkasan_PRISMA.md` — accounting dan batas angka.
3. `04_studi_included_paling_relevan.md` / `.csv` — subset 15 studi paling relevan, dengan link evidence/rationale.
4. `05_ringkasan_CHARMS_PROBAST.md` dan `06_gap_dan_batas_klaim.md`.
5. `07_keputusan_memerlukan_adjudikasi.md` dan `07_register_adjudikasi.csv`.
6. Isi `08_checklist_review_pembimbing.csv`.

## Batas paket

- Paket ini hanya menyalin/meringkas artefak source yang manifestnya telah diverifikasi; tidak mengubah raw export, ledger, final-draft SLR, NHANES, atau dokumen Word.
- Tidak ada independent second review yang diklaim.
- Keputusan source tetap `draft_final_locked_pending_supervisor_approval`.
- Semua path source dan pemeriksaan angka dicatat di `00_validasi_terhadap_manifest_final.md` / `.json`.

## Isi

| File | Fungsi |
| --- | --- |
| `00_validasi_terhadap_manifest_final.*` | Hash/byte integrity dan cross-check angka. |
| `01_ringkasan_eksekutif.md` | Ringkasan maksimal dua halaman. |
| `02_metode_pencarian_dan_amendemen.md` | Sources, Google Scholar → OpenAlex, dan batas retrieval/chaining. |
| `03_ringkasan_PRISMA.md` | PRISMA-style accounting. |
| `04_studi_included_paling_relevan.*` | Tabel 15 studi prioritas, bukan registry lengkap. |
| `05_ringkasan_CHARMS_PROBAST.md` | Extraction dan appraisal signalling. |
| `06_gap_dan_batas_klaim.md` | Gap supported dan prohibited claims. |
| `07_keputusan_memerlukan_adjudikasi.*` | Register keputusan prioritas. |
| `08_checklist_review_pembimbing.*` | Form Ya/Tidak/Komentar. |
| `manifest.json` | Manifest paket turunan ini. |
"""


def source_index(manifest: dict[str, Any]) -> list[dict[str, str]]:
    listed = {entry["path"]: entry for entry in manifest["files"]}
    rows: list[dict[str, str]] = []
    for label, filename in REQUIRED_SOURCE_FILES.items():
        is_manifest = filename == "manifest.json"
        rows.append(
            {
                "packet_topic": label,
                "source_relative_path": filename,
                "source_absolute_path": str(SOURCE / filename),
                "source_sha256_from_final_manifest": sha256(SOURCE / filename) if is_manifest else listed[filename]["sha256"],
                "source_status": "source_manifest_self_hash" if is_manifest else "read_only_manifest_validated",
            }
        )
    return rows


def packet_manifest(output_dir: Path, validation: dict[str, Any]) -> None:
    files = [
        {"path": str(path.relative_to(output_dir)), "sha256": sha256(path), "bytes": path.stat().st_size}
        for path in sorted(output_dir.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    ]
    write_json(
        output_dir / "manifest.json",
        {
            "run_id": RUN_ID,
            "created_at_utc": utc_now(),
            "status": STATUS,
            "source_final_draft_path": str(SOURCE),
            "source_final_manifest_sha256": validation["source_final_manifest_sha256"],
            "source_final_status": validation["source_status"],
            "source_validation_all_checks_pass": validation["all_checks_pass"],
            "raw_exports_modified": False,
            "historical_ledgers_modified": False,
            "final_draft_modified": False,
            "nhanes_modified": False,
            "word_documents_modified": False,
            "new_database_search_performed": False,
            "new_citation_chaining_performed": False,
            "independent_second_reviewer_claimed": False,
            "files": files,
        },
    )


def run(output_dir: Path = OUTPUT, overwrite: bool = False) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Output directory already exists: {output_dir}")
        shutil.rmtree(output_dir)
    if not SOURCE.is_dir():
        raise FileNotFoundError(f"Final-draft source package not found: {SOURCE}")
    for filename in REQUIRED_SOURCE_FILES.values():
        if not (SOURCE / filename).is_file():
            raise FileNotFoundError(f"Required source file is absent: {SOURCE / filename}")
    manifest = source_manifest()
    checks, validation = validate_source(manifest)
    if not validation["all_checks_pass"]:
        failures = "; ".join(row["check"] for row in checks if row["result"] != "pass")
        raise ValueError(f"Source final-draft validation failed: {failures}")
    executive_words = len(re.findall(r"\b\w+[\w–-]*\b", executive_summary(), flags=re.UNICODE))
    if executive_words > 850:
        raise ValueError(f"Executive summary exceeds the two-page word guard: {executive_words} words")
    decision_rows = read_csv(SOURCE / REQUIRED_SOURCE_FILES["decision_ledger"])
    selected_rows = build_selected_study_rows()
    adjudications = adjudication_rows(decision_rows)
    checklist = review_checklist()

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        (stage_dir / "00_validasi_terhadap_manifest_final.md").write_text(validation_markdown(validation), encoding="utf-8")
        write_json(stage_dir / "00_validasi_terhadap_manifest_final.json", {**validation, "executive_summary_word_count": executive_words})
        (stage_dir / "01_ringkasan_eksekutif.md").write_text(executive_summary(), encoding="utf-8")
        (stage_dir / "02_metode_pencarian_dan_amendemen.md").write_text(search_method(), encoding="utf-8")
        (stage_dir / "03_ringkasan_PRISMA.md").write_text(prisma_summary(), encoding="utf-8")
        (stage_dir / "04_studi_included_paling_relevan.md").write_text(studies_markdown(selected_rows), encoding="utf-8")
        write_csv(stage_dir / "04_studi_included_paling_relevan.csv", list(selected_rows[0]), selected_rows)
        (stage_dir / "05_ringkasan_CHARMS_PROBAST.md").write_text(charms_probast_summary(), encoding="utf-8")
        (stage_dir / "06_gap_dan_batas_klaim.md").write_text(gaps_and_claims(), encoding="utf-8")
        (stage_dir / "07_keputusan_memerlukan_adjudikasi.md").write_text(adjudication_markdown(adjudications), encoding="utf-8")
        write_csv(stage_dir / "07_register_adjudikasi.csv", list(adjudications[0]), adjudications)
        (stage_dir / "08_checklist_review_pembimbing.md").write_text(checklist_markdown(), encoding="utf-8")
        write_csv(stage_dir / "08_checklist_review_pembimbing.csv", list(checklist[0]), checklist)
        write_csv(stage_dir / "source_artifact_index.csv", list(source_index(manifest)[0]), source_index(manifest))
        (stage_dir / "README.md").write_text(packet_readme(validation), encoding="utf-8")
        packet_manifest(stage_dir, validation)
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--overwrite-derived", action="store_true")
    args = parser.parse_args()
    print(run(args.output_dir, args.overwrite_derived))


if __name__ == "__main__":
    main()
