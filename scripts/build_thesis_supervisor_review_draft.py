#!/usr/bin/env python3
"""Build a standalone thesis-review draft from immutable NHANES v3 and SLR inputs.

The script creates a new derived Markdown manuscript and a separate DOCX for
supervisor review.  It only reads the NHANES/SLR source artifacts.  It never
edits the analytical results, source ledgers, raw exports, final SLR package,
or the legacy proposal DOCX used only as a structural reference.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from PIL import Image


try:
    ROOT = NOTEBOOK_PROJECT_ROOT  # type: ignore[name-defined]
except NameError:
    ROOT = Path(__file__).resolve().parents[1]


DOCS = ROOT / "docs"
OUTPUT = DOCS / "draf_skripsi_review_pembimbing_20261005"
MARKDOWN_NAME = "draf_skripsi_lengkap_review_pembimbing_20261005.md"
DOCX_NAME = "draf_skripsi_lengkap_review_pembimbing_20261005.docx"
VALIDATION_NAME = "validation_report.json"
MANIFEST_NAME = "manifest.json"

RESULT_NARRATIVE = DOCS / "draft_hasil_tahap9_nhanes_rerun_20261003_v3.md"
RESULT_DIR = DOCS / "tahap9_hasil_rerun_20261003_v3"
RESULT_MANIFEST = RESULT_DIR / "report_manifest.json"
PROTOCOL = DOCS / "protocol_analisis.md"
SLR_DIR = DOCS / "literature_review" / "final_draft_review" / "20261005_slr_draft_final_ready_for_supervisor_review"
SLR_MANIFEST = SLR_DIR / "manifest.json"
SUPERVISOR_PACKET = DOCS / "literature_review" / "supervisor_review_packet_20261005"
SUPERVISOR_PACKET_MANIFEST = SUPERVISOR_PACKET / "manifest.json"
# Read-only structural reference; this file is never used as an output/template.
LEGACY_PROPOSAL = ROOT.parent / "proposal_Skripsi_Muhamad Al Fariz_NHANES_Missingness.docx"

RUN_ID = "draf_skripsi_lengkap_review_pembimbing_20261005"
BUILD_DATE = "2026-10-05"
THESIS_TITLE = (
    "PERBANDINGAN COMPLETE-CASE ANALYSIS, MULTIPLE IMPUTATION, DAN "
    "INVERSE-PROBABILITY WEIGHTING TERHADAP KINERJA TEMPORAL MODEL "
    "SKRINING DISGLIKEMIA BERBASIS HbA1c PADA NHANES"
)
STATUS = "DRAF REVIEW PEMBIMBING — BELUM FINAL"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def md_escape(value: str) -> str:
    return clean_text(value).replace("|", "\\|")


def fmt_int(value: str | int | float) -> str:
    return f"{int(round(float(value))):,}".replace(",", ".")


def fmt_decimal(value: str | int | float, digits: int = 4) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",")


def fmt_percent(value: str | int | float, digits: int = 2) -> str:
    return f"{float(value) * 100:.{digits}f}".replace(".", ",") + "%"


def fmt_percent_points(value: str | int | float, digits: int = 2) -> str:
    """Format a value already stored as a percentage rather than a proportion."""
    return f"{float(value):.{digits}f}".replace(".", ",") + "%"


def fmt_delta(value: str | int | float, digits: int = 4) -> str:
    return f"{float(value):+.{digits}f}".replace(".", ",")


def markdown_table(headers: list[str], rows: Iterable[Iterable[str]]) -> str:
    rows = [list(row) for row in rows]
    output = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---:" if index else "---" for index in range(len(headers))) + " |",
    ]
    output.extend("| " + " | ".join(md_escape(cell) for cell in row) + " |" for row in rows)
    return "\n".join(output)


def validate_input_integrity() -> dict[str, Any]:
    """Check hashes/structure of the immutable inputs before drafting."""
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "result": "pass" if passed else "fail", "detail": detail})

    required = [RESULT_NARRATIVE, RESULT_MANIFEST, PROTOCOL, SLR_MANIFEST, SUPERVISOR_PACKET_MANIFEST, LEGACY_PROPOSAL]
    add(
        "required_sources_exist",
        all(path.is_file() for path in required),
        "; ".join(str(path) for path in required),
    )

    try:
        legacy = Document(LEGACY_PROPOSAL)
        legacy_text = "\n".join(paragraph.text.strip() for paragraph in legacy.paragraphs)
        expected_legacy_structure = ["BAB I", "BAB II", "BAB III", "BAB IV", "BAB V", "BAB VI"]
        missing_legacy = [item for item in expected_legacy_structure if item not in legacy_text]
        add(
            "legacy_proposal_read_only_structure_reference",
            not missing_legacy,
            f"opened read-only; missing structural markers={missing_legacy or 'none'}; no legacy document write operation is performed",
        )
    except Exception as error:  # pragma: no cover - retained in validation artifact if legacy changes
        add("legacy_proposal_read_only_structure_reference", False, repr(error))

    slr_manifest = read_json(SLR_MANIFEST)
    slr_bad: list[str] = []
    for entry in slr_manifest["files"]:
        path = SLR_DIR / entry["path"]
        if not path.is_file() or path.stat().st_size != entry["bytes"] or file_hash(path) != entry["sha256"]:
            slr_bad.append(entry["path"])
    add(
        "final_draft_slr_manifest_hashes",
        not slr_bad,
        f"{len(slr_manifest['files']) - len(slr_bad)}/{len(slr_manifest['files'])} files exact; mismatches={', '.join(slr_bad) if slr_bad else 'none'}",
    )

    packet_manifest = read_json(SUPERVISOR_PACKET_MANIFEST)
    packet_bad: list[str] = []
    for entry in packet_manifest["files"]:
        path = SUPERVISOR_PACKET / entry["path"]
        if not path.is_file() or path.stat().st_size != entry["bytes"] or file_hash(path) != entry["sha256"]:
            packet_bad.append(entry["path"])
    add(
        "supervisor_packet_manifest_hashes",
        not packet_bad,
        f"{len(packet_manifest['files']) - len(packet_bad)}/{len(packet_manifest['files'])} files exact; mismatches={', '.join(packet_bad) if packet_bad else 'none'}",
    )

    result_manifest = read_json(RESULT_MANIFEST)
    result_source_bad: list[str] = []
    for source in result_manifest["source_files"].values():
        path = Path(source["path"])
        if not path.is_file() or file_hash(path) != source["sha256"]:
            result_source_bad.append(str(path))
    add(
        "nhanes_v3_upstream_source_hashes",
        not result_source_bad,
        f"{len(result_manifest['source_files']) - len(result_source_bad)}/{len(result_manifest['source_files'])} upstream source hashes exact; mismatches={', '.join(result_source_bad) if result_source_bad else 'none'}",
    )

    expected_result_files = set(result_manifest["files"])
    actual_result_files = {path.name for path in RESULT_DIR.iterdir() if path.is_file()}
    add(
        "nhanes_v3_reporting_file_inventory",
        expected_result_files == actual_result_files,
        f"expected={len(expected_result_files)}; observed={len(actual_result_files)}; missing={sorted(expected_result_files - actual_result_files)}; extra={sorted(actual_result_files - expected_result_files)}",
    )

    figure_bad: list[str] = []
    for figure in sorted(RESULT_DIR.glob("figure_*.png")):
        try:
            with Image.open(figure) as image:
                image.verify()
        except Exception:
            figure_bad.append(figure.name)
    add(
        "nhanes_v3_figures_open_as_png",
        len(figure_bad) == 0 and len(list(RESULT_DIR.glob("figure_*.png"))) == 4,
        f"four expected figures; unreadable={figure_bad or 'none'}",
    )

    decision_counts = slr_manifest["decision_counts"]
    expected_counts = {
        "include_applied": 70,
        "include_methodological": 59,
        "unresolved_eligibility": 12,
        "unresolved_access": 271,
        "background_only": 17,
        "exclude": 23,
    }
    add(
        "slr_headline_counts",
        decision_counts == expected_counts,
        f"observed={decision_counts}",
    )

    ledger = read_csv(SLR_DIR / "final_draft_decision_ledger.csv")
    ledger_counts = dict(Counter(row["draft_final_decision"] for row in ledger))
    add(
        "slr_decision_ledger_counts",
        len(ledger) == 452 and ledger_counts == expected_counts,
        f"rows={len(ledger)}; counts={ledger_counts}",
    )

    table_rows = {
        "table_01_cohort_split.csv": 3,
        "table_02_primary_temporal_strategy_scored.csv": 5,
        "table_03_primary_common_complete_case.csv": 5,
        "table_04_ipw_ess_temporal.csv": 2,
        "table_05_sensitivity_benchmark.csv": 5,
        "table_06_risk_quintile_event_rate_temporal.csv": 5,
    }
    table_bad = []
    for filename, expected_count in table_rows.items():
        observed_count = len(read_csv(RESULT_DIR / filename))
        if observed_count != expected_count:
            table_bad.append(f"{filename}={observed_count}")
    add(
        "nhanes_v3_table_row_counts",
        not table_bad,
        f"six output tables checked; unexpected={table_bad or 'none'}",
    )

    cohort_rows = read_csv(RESULT_DIR / "table_01_cohort_split.csv")
    scored_rows = {row["strategy"]: row for row in read_csv(RESULT_DIR / "table_02_primary_temporal_strategy_scored.csv")}
    common_rows = {row["strategy"]: row for row in read_csv(RESULT_DIR / "table_03_primary_common_complete_case.csv")}
    ess_rows = {row["strategy"]: row for row in read_csv(RESULT_DIR / "table_04_ipw_ess_temporal.csv")}
    quintile_rows = {row["strategy"]: row for row in read_csv(RESULT_DIR / "table_06_risk_quintile_event_rate_temporal.csv")}
    headline_values_pass = (
        sum(int(row["eligible_participants"]) for row in cohort_rows) == 24141
        and scored_rows["mi"]["scored_participants"] == "4698"
        and float(scored_rows["mi"]["coverage"]) == 1.0
        and scored_rows["cca"]["scored_participants"] == "3869"
        and round(float(scored_rows["cca"]["coverage"]), 4) == 0.8235
        and all(common_rows[key]["participants"] == "3869" for key in ("cca", "mi", "ipw", "ipw_trimmed"))
        and {round(float(common_rows[key]["auroc"]), 4) for key in ("cca", "mi", "ipw", "ipw_trimmed")} == {0.7565, 0.7566}
        and round(float(ess_rows["ipw"]["ess_fraction"]), 4) == 0.9983
        and round(float(quintile_rows["cca"]["q1_event_rate_percent"]), 2) == 3.75
        and round(float(quintile_rows["cca"]["q5_event_rate_percent"]), 2) == 54.91
    )
    add(
        "nhanes_v3_headline_values_used_in_narrative",
        headline_values_pass,
        "n=24,141; MI=4,698/4,698; CCA=3,869/4,698; common full-predictor AUROC=0.7565–0.7566; IPW ESS fraction=99.83%; CCA Q1/Q5=3.75%/54.91%",
    )

    def source_label(path: Path) -> str:
        try:
            return str(path.relative_to(ROOT))
        except ValueError:
            return str(path)

    source_hashes = {
        source_label(path): file_hash(path)
        for path in required + [RESULT_DIR / name for name in sorted(expected_result_files)]
        if path.is_file()
    }
    return {
        "validated_at_utc": utc_now(),
        "checks": checks,
        "all_checks_pass": all(check["result"] == "pass" for check in checks),
        "source_hashes": source_hashes,
        "slr_source_status": slr_manifest["status"],
        "slr_assessor": slr_manifest["assessor"],
        "nhanes_reporting_version": result_manifest["reporting_version"],
        "nhanes_temporal_evaluation_label": result_manifest["temporal_evaluation_label"],
    }


def load_results() -> dict[str, list[dict[str, str]]]:
    return {
        "cohort": read_csv(RESULT_DIR / "table_01_cohort_split.csv"),
        "scored": read_csv(RESULT_DIR / "table_02_primary_temporal_strategy_scored.csv"),
        "common": read_csv(RESULT_DIR / "table_03_primary_common_complete_case.csv"),
        "ess": read_csv(RESULT_DIR / "table_04_ipw_ess_temporal.csv"),
        "sensitivity": read_csv(RESULT_DIR / "table_05_sensitivity_benchmark.csv"),
        "quintiles": read_csv(RESULT_DIR / "table_06_risk_quintile_event_rate_temporal.csv"),
    }


def build_result_tables(data: dict[str, list[dict[str, str]]]) -> dict[str, str]:
    cohort = data["cohort"]
    scored = data["scored"]
    common = data["common"]
    ess = data["ess"]
    sensitivity = data["sensitivity"]
    quintiles = data["quintiles"]
    return {
        "cohort": markdown_table(
            ["Split", "Peserta eligible", "Event HbA1c ≥5,7%", "Event HbA1c ≥6,5%", "Complete-case panel primer"],
            [
                [
                    row["split_label"],
                    fmt_int(row["eligible_participants"]),
                    fmt_int(row["events_hba1c_5_7"]),
                    fmt_int(row["events_hba1c_6_5"]),
                    fmt_int(row["complete_case_primary_panel"]),
                ]
                for row in cohort
            ],
        ),
        "scored_a": markdown_table(
            ["Strategi", "Diberi skor / eligible", "Cakupan", "Event", "Laju event", "AUROC", "AUPRC", "Brier"],
            [
                [
                    row["strategy_label"],
                    f"{fmt_int(row['scored_participants'])} / {fmt_int(row['eligible_participants'])}",
                    fmt_percent(row["coverage"]),
                    fmt_int(row["events"]),
                    fmt_percent(row["event_rate"]),
                    fmt_decimal(row["auroc"]),
                    fmt_decimal(row["auprc"]),
                    fmt_decimal(row["brier_score"]),
                ]
                for row in scored
            ],
        ),
        "scored_b": markdown_table(
            ["Strategi", "Sensitivitas", "Spesifisitas", "PPV", "NPV", "Intercept kalibrasi", "Slope kalibrasi"],
            [
                [
                    row["strategy_label"],
                    fmt_percent(row["sensitivity"]),
                    fmt_percent(row["specificity"]),
                    fmt_percent(row["ppv"]),
                    fmt_percent(row["npv"]),
                    fmt_decimal(row["calibration_intercept"]),
                    fmt_decimal(row["calibration_slope"]),
                ]
                for row in scored
            ],
        ),
        "common_a": markdown_table(
            ["Strategi", "Peserta", "AUROC (IK 95%)", "Bootstrap valid", "AUPRC", "Brier"],
            [
                [
                    row["strategy_label"],
                    fmt_int(row["participants"]),
                    f"{fmt_decimal(row['auroc'])} ({fmt_decimal(row['ci_lower_95'])}–{fmt_decimal(row['ci_upper_95'])})",
                    fmt_int(row["valid_bootstrap_samples"]),
                    fmt_decimal(row["auprc"]),
                    fmt_decimal(row["brier_score"]),
                ]
                for row in common
            ],
        ),
        "common_b": markdown_table(
            ["Strategi", "Intercept kalibrasi", "Slope kalibrasi", "Sensitivitas", "Spesifisitas"],
            [
                [
                    row["strategy_label"],
                    fmt_decimal(row["calibration_intercept"]),
                    fmt_decimal(row["calibration_slope"]),
                    fmt_percent(row["sensitivity"]),
                    fmt_percent(row["specificity"]),
                ]
                for row in common
            ],
        ),
        "ess_a": markdown_table(
            ["Strategi", "Complete cases diberi skor", "ESS", "ESS / n"],
            [
                [
                    row["strategy_label"],
                    fmt_int(row["scored_complete_cases"]),
                    fmt_decimal(row["effective_sample_size"], 1),
                    fmt_percent(row["ess_fraction"]),
                ]
                for row in ess
            ],
        ),
        "ess_b": markdown_table(
            ["Strategi", "Minimum", "P1", "Median", "P99", "Maksimum"],
            [
                [
                    row["strategy_label"],
                    fmt_decimal(row["weight_min"]),
                    fmt_decimal(row["weight_p01"]),
                    fmt_decimal(row["weight_median"]),
                    fmt_decimal(row["weight_p99"]),
                    fmt_decimal(row["weight_max"]),
                ]
                for row in ess
            ],
        ),
        "sensitivity_a": markdown_table(
            ["Strategi", "AUROC primer", "AUROC kehamilan ketat", "Δ kehamilan ketat", "AUROC benchmark tanpa regularisasi", "Δ benchmark"],
            [
                [
                    row["strategy_label"],
                    fmt_decimal(row["primary_auroc"]),
                    fmt_decimal(row["strict_pregnancy_auroc"]),
                    fmt_delta(row["delta_strict_pregnancy_auroc"], 5),
                    fmt_decimal(row["unpenalized_benchmark_auroc"]),
                    fmt_delta(row["delta_unpenalized_auroc"], 5),
                ]
                for row in sensitivity
            ],
        ),
        "sensitivity_b": markdown_table(
            ["Strategi", "AUROC outcome HbA1c ≥6,5%", "Event HbA1c ≥6,5%", "Cakupan HbA1c ≥6,5%"],
            [
                [
                    row["strategy_label"],
                    fmt_decimal(row["hba1c_6_5_auroc"]),
                    fmt_int(row["hba1c_6_5_events"]),
                    fmt_percent(row["hba1c_6_5_coverage"]),
                ]
                for row in sensitivity
            ],
        ),
        "quintiles": markdown_table(
            ["Strategi", "Q1 n (%)", "Q2 n (%)", "Q3 n (%)", "Q4 n (%)", "Q5 n (%)"],
            [
                [
                    row["strategy_label"],
                    f"{fmt_int(row['q1_participants'])} ({fmt_percent_points(row['q1_event_rate_percent'], 2)})",
                    f"{fmt_int(row['q2_participants'])} ({fmt_percent_points(row['q2_event_rate_percent'], 2)})",
                    f"{fmt_int(row['q3_participants'])} ({fmt_percent_points(row['q3_event_rate_percent'], 2)})",
                    f"{fmt_int(row['q4_participants'])} ({fmt_percent_points(row['q4_event_rate_percent'], 2)})",
                    f"{fmt_int(row['q5_participants'])} ({fmt_percent_points(row['q5_event_rate_percent'], 2)})",
                ]
                for row in quintiles
            ],
        ),
    }


def manuscript_markdown(data: dict[str, list[dict[str, str]]], validation: dict[str, Any]) -> str:
    tables = build_result_tables(data)
    status = validation["slr_source_status"]
    return f"""# {THESIS_TITLE}

**{STATUS}**  
**Tanggal draf:** {BUILD_DATE}  
**Sistematika:** mengikuti Addendum Sistematika TA & Skripsi (Bab I–VI).  
**Kontrol sumber:** tabel/grafik NHANES v3 dan SLR dipakai read-only; tidak ada raw export, ledger, paket SLR final-draft, hasil NHANES, atau proposal Word lama yang diubah.

<!-- pagebreak -->

# ABSTRAK

**Status dokumen:** {STATUS}. Naskah ini dibuat untuk review pembimbing. Angka hasil NHANES bersumber dari rerun Tahap 9 versi 3 yang telah diverifikasi secara teknis. Sintesis literatur sistematis (SLR) yang dipakai sebagai konteks masih berstatus `{status}` dan seluruh keputusan kelayakannya menunggu adjudikasi pembimbing.

## Latar belakang

Prediktor yang hilang dapat mengubah siapa yang dapat menerima skor dari model skrining, selain berpotensi memengaruhi estimasi kinerja model. Complete-case analysis (CCA), multiple imputation (MI), dan inverse-probability weighting (IPW) menangani masalah tersebut dengan mekanisme berbeda. Penelitian ini membandingkan ketiganya dalam model skrining disglikemia berbasis HbA1c pada data NHANES dengan evaluasi pada periode yang lebih baru.

## Metode

Studi kuantitatif komparatif ini menggunakan peserta NHANES dewasa tanpa diabetes yang dilaporkan sendiri, dengan HbA1c teramati. Outcome primer adalah HbA1c ≥5,7%; outcome sensitivitas adalah HbA1c ≥6,5%. Data 2011–2016 digunakan untuk pengembangan, 2017–Maret 2020 untuk locking validation, dan Agustus 2021–Agustus 2023 untuk evaluasi temporal eksploratori. Model primer adalah elastic-net logistic regression. Strategi yang dibandingkan adalah CCA, MI 20 imputasi chained-equation, IPW pada complete cases, IPW dengan trimming persentil 1/99, serta model reduced sebagai benchmark cakupan tinggi. Coverage, AUROC, AUPRC, Brier score, kalibrasi, metrik threshold, kuintil risiko, dan diagnostik bobot IPW dilaporkan.

## Hasil

Pada evaluasi temporal eksploratori, MI memberi skor kepada 4.698/4.698 peserta (100,00%), sedangkan CCA, IPW, dan IPW-trimmed memberi skor kepada 3.869/4.698 peserta (82,35%). Pada common complete-case subset yang sama (n=3.869), AUROC CCA, MI, IPW, dan IPW-trimmed berkisar 0,7565–0,7566. IK bootstrap 95% untuk setiap metrik individual tumpang tindih secara luas dan bukan uji beda berpasangan. ESS IPW adalah 3.862,2/3.869 (99,83%).

## Kesimpulan

Dalam pipeline ini, perbedaan yang paling jelas berada pada cakupan prediksi: MI menghasilkan skor untuk lebih banyak peserta eligible. Pada subset complete-case yang sama, angka diskriminasi strategi full-predictor serupa secara numerik; desain ini tidak menyediakan uji untuk menyatakan kesetaraan atau superioritas statistik. Hasil tidak mendukung klaim kausal, diagnosis klinis, atau generalisasi prevalensi nasional.

**Kata kunci:** NHANES; disglikemia; HbA1c; data hilang; complete-case analysis; multiple imputation; inverse-probability weighting; validasi temporal.

<!-- pagebreak -->

# ABSTRACT

**Document status:** {STATUS}. This manuscript is prepared for supervisor review. NHANES results are taken from the technically verified Stage 9 version 3 rerun. The systematic literature review (SLR) used for context remains `{status}`; its eligibility decisions await supervisor adjudication.

## Background

Missing predictors can change who receives a screening-model score as well as potentially affect estimated performance. Complete-case analysis (CCA), multiple imputation (MI), and inverse-probability weighting (IPW) address this issue differently. This study compares these strategies for an HbA1c-based dysglycaemia screening model in NHANES using evaluation in a more recent time period.

## Methods

This comparative quantitative study included adult NHANES participants without self-reported diabetes and with observed HbA1c. The primary outcome was HbA1c ≥5.7%, with HbA1c ≥6.5% as a sensitivity outcome. The 2011–2016 period was used for development, 2017–March 2020 for locking validation, and August 2021–August 2023 for exploratory temporal evaluation. The primary model was elastic-net logistic regression. CCA, 20 chained-equation MI datasets, complete-case IPW, 1st/99th percentile trimmed IPW, and a reduced high-coverage benchmark were reported using coverage, discrimination, calibration, threshold metrics, risk-score quintiles, and IPW weight diagnostics.

## Results and conclusion

MI generated scores for 4,698/4,698 eligible temporal participants (100.00%), whereas CCA, IPW, and trimmed IPW generated scores for 3,869/4,698 (82.35%). On the common complete-case subset, full-predictor AUROC values ranged from 0.7565 to 0.7566. Individual-metric bootstrap confidence intervals are not paired tests. In this pipeline, the clearest difference concerns prediction coverage. No causal, diagnostic, national-prevalence, statistical-superiority, or equivalence claim is made.

**Keywords:** NHANES; dysglycaemia; HbA1c; missing data; complete-case analysis; multiple imputation; inverse-probability weighting; temporal evaluation.

<!-- pagebreak -->

# DAFTAR SINGKATAN

| Singkatan | Makna |
| --- | --- |
| AUPRC | Area under the precision–recall curve |
| AUROC | Area under the receiver operating characteristic curve |
| CCA | Complete-case analysis |
| ESS | Effective sample size |
| HbA1c | Hemoglobin terglikasi |
| IPW | Inverse-probability weighting |
| MI | Multiple imputation |
| MICE | Multiple imputation by chained equations |
| NHANES | National Health and Nutrition Examination Survey |
| SLR | Systematic literature review |

<!-- pagebreak -->

# DAFTAR ISI

Dokumen DOCX memuat field daftar isi otomatis. Di Microsoft Word, klik kanan pada daftar isi lalu pilih **Update Field** sebelum naskah dicetak. Struktur mengikuti *Addendum Sistematika TA & Skripsi*: Bab I Pendahuluan; Bab II Tinjauan Pustaka; Bab III Metode Penelitian; Bab IV Perencanaan; Bab V Hasil dan Pembahasan; Bab VI Penutup.

<!-- pagebreak -->

# BAB I PENDAHULUAN

## 1.1 Latar Belakang Masalah

Model skrining berbasis data dapat membantu mengelompokkan peserta ke dalam tingkat risiko berdasarkan informasi yang tersedia sebelum outcome dinilai. Pada data survei dan layanan kesehatan, prediktor tidak selalu lengkap. Keputusan untuk hanya menganalisis peserta dengan seluruh prediktor teramati, mengimputasi nilai yang hilang, atau memberi bobot pada peserta lengkap dapat mengubah populasi yang memperoleh prediksi dan angka kinerja yang dilaporkan. Karena itu, perbandingan strategi missing-data perlu menilai lebih dari satu ukuran diskriminasi.

Penelitian ini berfokus pada outcome skrining disglikemia berbasis HbA1c, yaitu HbA1c ≥5,7%, pada peserta NHANES dewasa tanpa diabetes yang dilaporkan sendiri dan dengan HbA1c teramati. HbA1c diperlakukan sebagai outcome/reference standard, bukan sebagai prediktor. Target penelitian adalah prediksi individual pada cohort eligible, bukan estimasi prevalensi nasional, pembuktian kausal, atau penetapan diagnosis klinis.

SLR draf-final menemukan bukti applied dan metodologis yang relevan tentang CCA, MI, model screening diabetes/prediabetes, validasi temporal, serta calibration. Contoh NHANES yang relevan antara lain penggunaan MICE dan validasi temporal/later-cycle (De Silva et al., 2021 [M00659]), MICE pada model prediabetes (A combined strategy of feature selection and machine learning to identify predictors of prediabetes, 2020 [PMID-31889178]), dan complete-case restriction pada model diabetes noninvasif (Ensemble Learning Models Based on Noninvasive Features for Type 2 Diabetes Screening, 2020 [PMID-32554386]). Namun, dalam evidence set yang telah dinilai, belum ditemukan satu desain yang langsung membandingkan CCA, MI, dan IPW pada model screening disglikemia dewasa bergaya NHANES dengan outcome HbA1c yang dipra-spesifikasi, pemisahan waktu predictor–outcome, validasi temporal, coverage prediksi, diskriminasi, dan kalibrasi secara bersamaan.

Pernyataan gap tersebut dibatasi oleh status SLR. Paket SLR berstatus `{status}`, bukan independent second review dan bukan adjudikasi final pembimbing. Evidence set draf berisi 70 studi applied serta 59 studi metodologis yang didukung full text terdokumentasi, 12 record `unresolved_eligibility`, dan 271 record `unresolved_access`. Record unresolved tidak diperlakukan sebagai evidence included maupun exclusion. Karena itu, naskah ini tidak menyatakan bahwa tidak ada studi serupa di seluruh literatur atau bahwa penelitian ini adalah yang pertama.

## 1.2 Identifikasi Masalah

1. Prediktor hilang dapat membatasi jumlah peserta eligible yang menerima skor bila hanya complete cases yang dipakai.
2. CCA, MI, dan IPW memiliki konsekuensi berbeda terhadap cohort yang dianalisis, asumsi missingness, dan cara model diterapkan.
3. AUROC saja tidak menggambarkan cakupan prediksi, kalibrasi, atau stabilitas bobot IPW.
4. Perbandingan kinerja dapat menyesatkan bila strategi dinilai pada populasi yang menerima skor berbeda.
5. Studi terdahulu yang dinilai heterogen dalam target outcome, sumber data, model, handling missingness, dan bentuk validasinya; bukti tidak dapat dipool untuk menetapkan satu pemenang universal.

## 1.3 Tujuan Penelitian

### 1.3.1 Tujuan umum

Mendeskripsikan dan membandingkan cakupan prediksi, diskriminasi, kalibrasi, metrik threshold, dan diagnostik pembobotan dari CCA, MI, dan IPW untuk model skrining disglikemia berbasis HbA1c pada evaluasi temporal eksploratori NHANES.

### 1.3.2 Tujuan khusus

1. Menghitung coverage setiap strategi pada seluruh peserta temporal eligible dengan HbA1c teramati.
2. Membandingkan AUROC, AUPRC, Brier score, calibration intercept, calibration slope, sensitivitas, dan spesifisitas pada common complete-case temporal subset.
3. Melaporkan distribusi bobot dan ESS untuk strategi IPW serta dampak trimming yang telah dipra-spesifikasi.
4. Mendeskripsikan hasil sensitivitas aturan kehamilan ketat, outcome HbA1c ≥6,5%, benchmark regresi logistik tanpa regularisasi, dan panel reduced high-coverage.
5. Menempatkan temuan secara hati-hati dalam evidence set SLR draf-final yang masih menunggu adjudikasi pembimbing.

## 1.4 Manfaat Penelitian

Secara metodologis, penelitian ini menyediakan contoh workflow yang memisahkan development, locking validation, dan evaluasi temporal eksploratori ketika prediktor tidak lengkap. Secara pelaporan, penelitian ini menempatkan coverage prediksi bersama diskriminasi dan kalibrasi, sehingga peserta yang tidak memperoleh prediksi tidak tersembunyi di balik satu angka AUROC. Secara praktis, hasil dapat menjadi bahan diskusi tentang trade-off desain model skrining berbasis data publik, tanpa menyatakan manfaat klinis atau keputusan diagnosis.

## 1.5 Kebaruan

Kebaruan yang dapat diklaim bersifat **gap desain empiris yang terbatas pada evidence set SLR yang dinilai**, bukan klaim algoritma baru atau studi pertama. Rancangan menggabungkan: (1) cohort NHANES dewasa dengan outcome HbA1c yang telah dipra-spesifikasi; (2) CCA, MI, dan IPW pada panel prediktor/estimand yang sama; (3) pemisahan periodik antara development, locking validation, dan evaluasi temporal; (4) pelaporan coverage, discrimination, calibration, threshold metrics, kuintil risiko, dan diagnostik IPW; serta (5) batas klaim yang eksplisit.

**Penanda keputusan pembimbing [K-01].** Konfirmasi bahwa wording kebaruan tetap dibatasi pada evidence set SLR yang dinilai dan tidak menyatakan prioritas global atau superioritas metode.

## 1.6 Kerangka Penulisan

Bab I menjelaskan konteks, masalah, tujuan, manfaat, kebaruan, serta batas klaim. Bab II menyajikan pencapaian terdahulu, status SLR, dan landasan teoretis. Bab III menerangkan paradigma dan metode penelitian. Bab IV memaparkan langkah pelaksanaan serta rancangan pengujian yang dikunci. Bab V menyajikan hasil Tahap 9 versi 3 dan pembahasannya. Bab VI memuat kesimpulan dan saran. Lampiran memuat peta artefak, catatan pelaporan, dan daftar pertanyaan review pembimbing.

<!-- pagebreak -->

# BAB II TINJAUAN PUSTAKA

## 2.1 Pencapaian Terdahulu

### 2.1.1 Status dan batas SLR sebagai landasan konteks

SLR menggunakan dua stream: studi applied tentang model skrining/prediksi disglikemia/diabetes dan studi metodologis tentang CCA, MI, IPW, serta validasi prediction model dengan prediktor hilang. Google Scholar G01–G03 telah dipra-spesifikasi, tetapi tidak dijalankan dan tidak menghasilkan record. Sebelum retrieval, workflow tersebut diamendemen menjadi OpenAlex O01–O03 untuk konsep yang sama karena respons metadata dapat diarsipkan dan diaudit. Amendemen ini tidak mengklaim bahwa OpenAlex setara dengan Google Scholar dalam cakupan, ranking, atau indeks.

Paket draf-final mendokumentasikan 712 raw PubMed hits, 1.247 record arsip eksternal (Scopus, IEEE Xplore, dan OpenAlex), 361 kandidat metadata citation-chain awal, serta 60 works delta pasca-lock. Identification lintas sumber tidak dijumlahkan karena overlap dan batas deduplikasinya berbeda. Citation chaining bersifat supplementary dan capped; delta memakai satu hop ke depan pada 15 seed dengan maksimum lima citing works per seed, dan cap tercapai pada 13 seed. OpenAlex O03 hanya mengarsipkan 200 dari 223 hasil yang dilaporkan; 23 hasil tidak diakuisisi, tidak dideduplikasi, dan tidak disaring.

Pada full-text-review layer, paket draf-final memuat 452 record: 70 `include_applied`, 59 `include_methodological`, 12 `unresolved_eligibility`, 17 `background_only`, 23 `exclude`, dan 271 `unresolved_access`. Layer ini bersifat draf dan tidak menggantikan provisional core historis. Satu putaran retrieval legal delta menghasilkan 12 full text terverifikasi dan 11 `unresolved_access`. Seluruh keputusan, termasuk inclusion dan exclusion, tetap menunggu adjudikasi pembimbing.

### 2.1.2 Studi terpilih yang paling relevan

Tabel 2.1 merangkum studi yang paling dekat dengan pertanyaan skripsi. Tabel ini merupakan subset transparan dari 129 included record draf-final, bukan daftar lengkap maupun screening baru. Rating PROBAST-style yang tercantum pada sumber merupakan signalling draf, bukan appraisal final yang telah disahkan.

**Tabel 2.1. Studi terpilih yang paling relevan dengan rancangan skripsi.**

| Studi / audit ID | Setting dan rancangan | Missingness / validasi | Relevansi dan batas |
| --- | --- | --- | --- |
| De Silva et al. (2021) [M00659] | NHANES 2007–2016; outcome undiagnosed T2D mencakup HbA1c/FPG/OGTT; development dan temporal validation | Variabel ≥30% missing dihapus; sisanya MICE; validation 2013–2016 | Contoh langsung NHANES, HbA1c, MICE, dan temporal validation; nesting imputation/resampling tetap perlu diaudit. |
| *A combined strategy…* (2020) [PMID-31889178] | NHANES prediabetes; validation pada siklus lain | MICE setelah variabel high-missingness dikeluarkan | Mendukung relevansi MICE serta cross-cycle validation; abstraksi historical belum PROBAST source-level baru. |
| *Ensemble Learning Models…* (2020) [PMID-32554386] | NHANES diabetes screening noninvasif | Complete-case restriction; later-cycle validation | Menunjukkan konsekuensi seleksi complete records dan pentingnya coverage. |
| *Development, validation and recalibration…* (2024) [PMID-39696411] | EHR development, NHANES external validation/recalibration; HbA1c ≥5,7% | Complete cases; tidak membandingkan strategi missingness | Menunjukkan external validation dan calibration, namun data/prediktor tidak sepenuhnya sama. |
| *Risk stratification…* (2025) [D0048] | EHR; prediabetes onset dan outcome satu tahun kemudian; temporal test | Median training-cohort + missingness indicator | Analogi temporal HbA1c dan calibration; selection follow-up/transportability perlu kehati-hatian. |
| Vergouw et al. (2010) [C0076] | Prognosis nyeri bahu | CCA, MICE, bootstrap, dan nested MI-bootstrap | Menggarisbawahi bahwa missingness, feature selection, dan validasi harus dinest; bukan studi diabetes/IPW. |
| *Accommodating the Analysis Model…* (2026) [D0037] | Simulasi/prognosis mixture-cure | CCA versus MI compatible dengan model analisis | Mendukung kebutuhan kompatibilitas imputation–analysis; bukan pembuktian langsung untuk NHANES. |
| *Multiple imputation for missing values…* (2026) [D0039] | Simulasi registry kanker | CCA versus beberapa MICE di bawah MCAR/MAR/MNAR | Tidak ada keunggulan universal MI; hasil bergantung pada sampel, prevalensi kategori, dan mekanisme missingness. |

*Sumber: disarikan dari `04_studi_included_paling_relevan.csv` pada paket review pembimbing; semua studi/penilaian tetap draf pending adjudikasi.*

### 2.1.3 CHARMS dan PROBAST-style appraisal

CHARMS-style extraction pada 70 applied record menunjukkan setting yang heterogen: NHANES/KNHANES, EHR, health-checkup/community cohorts, dan survey cohorts. Strategi missing-predictor yang ditemukan meliputi complete-record restriction, mean/median/simple imputation, MICE, missingness indicator, native tree handling, serta penghapusan variabel high-missingness. Random split dan cross-validation lebih umum daripada validasi temporal atau eksternal; calibration, Brier score, dan prediction coverage juga tidak selalu dilaporkan.

PROBAST-style signalling pada 70 applied row mencatat 20 overall high, 5 overall unclear, dan 45 historical applied rows `not_appraised`. Pada domain participants terdapat 16 high dan 9 unclear; predictors 8 high, 6 unclear, dan 11 low; outcome 7 high, 7 unclear, dan 11 low; analysis 19 high dan 6 unclear. Empat puluh lima historical row tidak diberi skor palsu karena tidak dilakukan source-level re-extraction baru. Oleh karena itu, appraisal ini tidak boleh disebut PROBAST final.

## 2.2 Tinjauan Teoritis

### 2.2.1 Disglikemia berbasis HbA1c sebagai outcome skrining

Outcome primer didefinisikan sebagai HbA1c ≥5,7% dan outcome sensitivitas sebagai HbA1c ≥6,5%. Definisi ini digunakan sebagai label/reference outcome analitis untuk tujuan skrining berbasis data. Outcome tersebut bukan diagnosis klinis individual, dan penelitian ini tidak menilai manfaat klinis atau kausalitas faktor risiko.

### 2.2.2 Prediction modelling dan evaluasi temporal

Prediction modelling menghubungkan seperangkat prediktor dengan peluang outcome pada individu. Validasi temporal mengevaluasi pipeline yang telah dikunci pada periode yang lebih baru. Dalam penelitian ini, periode Agustus 2021–Agustus 2023 diberi label evaluasi temporal **eksploratori**, bukan holdout konfirmatori. Tidak ada tuning, pemilihan threshold, imputation fitting, completion model fitting, standardisasi, atau kalibrasi primer yang diambil dari outcome periode tersebut.

### 2.2.3 Data prediktor hilang dan complete-case analysis

CCA membatasi development dan pemberian skor pada peserta dengan panel prediktor lengkap. Keunggulan operasionalnya adalah kesederhanaan, tetapi ia dapat mengurangi coverage prediksi dan mengubah populasi yang menerima skor. CCA tidak diasumsikan secara otomatis bias atau buruk; dampaknya perlu diamati dalam dataset dan estimand yang ditetapkan.

### 2.2.4 Multiple imputation

MI menghasilkan beberapa dataset lengkap melalui model imputasi, membangun prediksi pada tiap imputasi, lalu merata-ratakan prediksi. MI primer pada penelitian ini menggunakan 20 imputasi stochastic chained-equation dengan `IterativeImputer` dan `BayesianRidge`, `sample_posterior=True`, serta maksimum 20 iterasi. Model imputasi di-fit pada development saja; outcome validation/temporal tidak digunakan agar alur mendekati penggunaan skrining. Pemetaan nilai kategori hasil imputasi ke kategori valid terdekat adalah pendekatan praktis dan dinyatakan sebagai keterbatasan, bukan model imputasi kategorik khusus.

### 2.2.5 Inverse-probability weighting

IPW mempertahankan complete cases tetapi memberi bobot berdasarkan peluang kelengkapan yang diperkirakan. Pada pipeline ini, model completion menggunakan usia, jenis kelamin, dan ras/etnis, di-fit pada development saja. IPW tidak mengisi prediktor yang hilang sehingga tidak memperluas siapa yang menerima skor dibanding CCA. Distribusi bobot, ESS, dan sensitivitas trimming dilaporkan karena bobot yang tidak stabil dapat memengaruhi interpretasi. ESS tinggi tidak membuktikan asumsi missing at random (MAR) atau positivity.

### 2.2.6 Coverage, diskriminasi, kalibrasi, dan metrik threshold

Coverage adalah proporsi peserta dengan outcome teramati yang menerima prediksi. AUROC dan AUPRC menggambarkan diskriminasi/ranking; Brier score dan calibration intercept/slope menggambarkan aspek akurasi probabilistik dan kesesuaian risiko prediksi dengan outcome. Sensitivitas, spesifisitas, PPV, dan NPV dihitung menggunakan threshold yang dipilih dari prediksi out-of-fold development setelah hyperparameter bersama dikunci. Tidak satu pun metrik tunggal diposisikan sebagai bukti kesiapan deployment.

### 2.2.7 Kerangka konseptual

```text
Peserta NHANES eligible dengan HbA1c teramati
                    │
                    ├── Panel prediktor lengkap (R=1) ──► CCA / IPW / IPW-trimmed
                    │
                    └── Prediktor tidak lengkap (R=0) ──► MI (bila auxiliary variables tersedia)
                                                           │
Development 2011–2016 → locking validation 2017–Maret 2020 → evaluasi temporal eksploratori 2021–2023
                                                           │
          Coverage + discrimination + calibration + threshold metrics + ESS/weight diagnostics
```

<!-- pagebreak -->

# BAB III METODE PENELITIAN

## 3.1 Paradigma Penelitian

Penelitian ini adalah studi kuantitatif komparatif dalam kerangka prediction modelling. Unit analisis adalah peserta eligible, sedangkan objek perbandingan adalah strategi penanganan prediktor hilang di dalam pipeline yang sama. Pertanyaan penelitian menilai perbedaan coverage dan metrik prediktif yang diamati, bukan hubungan sebab-akibat, diagnosis klinis, atau manfaat intervensi.

## 3.2 Metode Penelitian

### 3.2.1 Desain dan sumber data

Rerun menggunakan komponen XPT NHANES resmi dari lima periode. Data 2011–2012, 2013–2014, dan 2015–2016 membentuk development; 2017–Maret 2020 menjadi locking validation; dan Agustus 2021–Agustus 2023 menjadi evaluasi temporal eksploratori. Hasil yang digunakan dalam naskah ini hanya berasal dari paket pelaporan `docs/tahap9_hasil_rerun_20261003_v3/`, yang secara eksplisit merupakan ringkasan output rerun terverifikasi dan tidak membangun ulang cohort/model.

### 3.2.2 Cohort dan outcome

Kriteria cohort primer ialah usia ≥20 tahun, tidak melaporkan diagnosis diabetes (`DIQ010 == 2`), HbA1c teramati, dan bukan kehamilan yang diketahui (`RIDEXPRG == 1` dikeluarkan). Missing predictor bukan kriteria exclusion cohort. Outcome primer adalah `dysglycemia_hba1c_5_7` dari `LBXGH ≥5,7`; outcome sensitivitas adalah `diabetes_hba1c_6_5` dari `LBXGH ≥6,5`. Sensitivitas kehamilan ketat juga membuang perempuan usia 20–44 tahun yang tidak memiliki status eksplisit tidak hamil (`RIDEXPRG != 2`).

### 3.2.3 Prediktor dan definisi missingness

Panel kandidat terdiri dari usia, jenis kelamin, ras/etnis, pendidikan, income-to-poverty ratio, indeks massa tubuh, lingkar pinggang, rerata tekanan darah sistolik/diastolik, riwayat hipertensi, dan riwayat merokok. Kode nonrespons 7 dan 9 untuk pendidikan, hipertensi, dan merokok direkode sebagai missing. Rerata tekanan darah dihitung dari pembacaan tersedia sebelum strategi missing-data diterapkan. Indikator kelengkapan `R=1` bila seluruh panel primer teramati dan `R=0` bila sekurang-kurangnya satu prediktor hilang. Usia, jenis kelamin, dan ras/etnis dipra-spesifikasi sebagai auxiliary variables.

### 3.2.4 Strategi yang dibandingkan

| Strategi | Development | Pemberian skor temporal | Konsekuensi coverage |
| --- | --- | --- | --- |
| CCA | Hanya R=1 | Hanya R=1 | Peserta dengan prediktor hilang tidak menerima skor. |
| MI | Semua peserta eligible | Imputasi prediktor hilang dan rata-rata prediksi dari 20 imputasi | Dapat memberi skor ketika auxiliary variables tersedia. |
| IPW | Hanya R=1 dengan bobot completion | Hanya R=1 | IPW tidak mengisi prediktor; coverage sama dengan CCA pada panel yang sama. |
| IPW-trimmed | Sama seperti IPW, bobot dibatasi P1/P99 development | Hanya R=1 | Sensitivitas stabilitas bobot. |
| Reduced | Panel reduced yang dipra-spesifikasi | Sesuai kelengkapan panel reduced | Benchmark nilai informasi versus coverage. |

### 3.2.5 Model primer dan pencegahan leakage

Model primer adalah elastic-net logistic regression; regresi logistik tanpa regularisasi digunakan sebagai benchmark sensitivitas, bukan kompetitor algoritma utama. Encoding kategori, standardisasi numerik, imputasi, dan tuning dilakukan dari data training saja. Hyperparameter bersama dipilih satu kali pada complete cases development melalui stratified cross-validation dan AUROC sebagai metrik pemilihan. Setelah itu, prediksi 5-fold out-of-fold development dipakai untuk memilih threshold terpisah per strategi dengan target sensitivitas minimal 80%. Threshold dikunci sebelum locking validation dan tidak dipilih ulang dari temporal test.

HbA1c tidak menjadi fitur ataupun auxiliary variable pada alur prediksi primer. Outcome dari locking validation dan temporal test tidak digunakan dalam imputasi, completion model, standardisasi, tuning, atau kalibrasi primer. Workflow tersebut mencegah pemakaian informasi periode evaluasi untuk memilih konfigurasi yang tampak terbaik pada periode itu, tetapi tidak mengubah status evaluasi 2021–2023 sebagai eksploratori.

### 3.2.6 Evaluasi dan analisis sensitivitas

Dua populasi evaluasi dipisahkan. Pertama, seluruh peserta temporal dengan outcome teramati dipakai untuk melaporkan coverage. Kedua, common complete-case temporal subset dipakai untuk membandingkan CCA, MI, IPW, dan IPW-trimmed pada peserta yang sama. Metrik yang dilaporkan mencakup coverage; AUROC; AUPRC; Brier score; calibration intercept dan slope; sensitivitas, spesifisitas, PPV, NPV; kuintil skor risiko; serta ESS dan distribusi bobot IPW.

Bootstrap 1.000 replikasi menghasilkan IK 95% untuk metrik individual. Bootstrap tersebut bukan uji beda berpasangan antarmetode; karena itu, IK yang tumpang tindih tidak ditafsirkan sebagai uji formal kesetaraan maupun nonsignifikansi. Analisis sensitivitas mencakup outcome HbA1c ≥6,5%, aturan kehamilan ketat, IPW trimming, benchmark tanpa regularisasi, dan model reduced high-coverage.

### 3.2.7 Reproduksibilitas, etika, dan batas klaim

Paket Tahap 9 v3 mengunci manifest serta hash dari upstream cohort/hasil primer, bootstrap, ESS, kuintil, sensitivitas kehamilan, outcome sensitivitas, dan benchmark. Naskah ini menyalin tabel/grafik dari paket pelaporan tersebut tanpa menjalankan ulang cohort atau model. NHANES adalah data publik terdeidentifikasi; kebutuhan penetapan etika/administratif institusional tetap perlu dikonfirmasi sesuai kebijakan program studi. Analisis ini tidak memperkirakan prevalensi nasional berbobot, tidak menguji efek kausal, dan tidak menetapkan diagnosis atau keputusan klinis individual.

<!-- pagebreak -->

# BAB IV PERENCANAAN

## 4.1 Langkah-Langkah Penelitian

Bab ini mengikuti struktur adendum dan mendokumentasikan langkah kerja yang telah dikunci untuk menafsirkan hasil Bab V. Status pelaksanaan harus dibedakan dari aktivitas yang masih membutuhkan persetujuan pembimbing.

| Tahap | Kegiatan | Status pada draf ini |
| --- | --- | --- |
| 1 | Menetapkan pertanyaan, outcome, cohort, panel kandidat, split waktu, dan metrik inti | Dikunci pada protocol analisis v0.2. |
| 2 | Membangun/mengecek cohort dari XPT resmi | Selesai dan direferensikan oleh manifest rerun. |
| 3 | Mengembangkan pipeline CCA, MI, IPW, IPW-trimmed, dan reduced | Selesai pada rerun primer yang mendasari Tahap 9 v3. |
| 4 | Mengunci hyperparameter dan threshold pada development | Selesai; tidak diulang pada temporal test. |
| 5 | Menjalankan locking validation dan evaluasi temporal eksploratori | Selesai; hasil dilaporkan pada Bab V. |
| 6 | Menjalankan bootstrap, sensitivitas, ESS, dan kuintil risiko | Selesai; hasil dilaporkan pada Bab V. |
| 7 | Menyusun/mengecek SLR dan mengintegrasikan konteks | Draf-final siap review, tetapi adjudikasi pembimbing masih pending. |
| 8 | Menetapkan wording final, policy preprint, dan keputusan unresolved | Belum final; membutuhkan keputusan pembimbing. |

## 4.2 Rancangan Pengujian

Rancangan pengujian mengharuskan pemisahan pengembangan dari evaluasi temporal. Semua strategi full-predictor dibandingkan pada panel prediktor dan model dasar yang sama; yang berbeda ialah penanganan prediktor hilang dan, pada IPW, pembobotan completion. CCA/IPW/IPW-trimmed diberikan skor hanya pada R=1, sedangkan MI dapat memberi skor pada peserta eligible dengan prediktor hilang bila auxiliary variables tersedia. Model reduced sengaja diposisikan sebagai benchmark tinggi-coverage dengan informasi predictor lebih sedikit, bukan pembanding langsung untuk menetapkan strategi missing-data terbaik.

Interpretasi mengikuti rancangan berikut:

1. Coverage dihitung pada semua 4.698 peserta temporal eligible untuk menjawab siapa yang menerima skor.
2. Perbandingan discrimination/kalibrasi CCA, MI, IPW, dan IPW-trimmed difokuskan pada 3.869 common complete cases agar populasi evaluasi sama.
3. Metrik pada populasi scored masing-masing strategi tetap dilaporkan secara deskriptif, tetapi tidak dipakai untuk menyatakan strategi unggul karena populasi berbeda.
4. Bootstrap digunakan untuk IK metrik individual, bukan uji beda berpasangan.
5. Sensitivitas dan benchmark dipisahkan dari hasil primer dan tidak dipakai untuk memilih ulang strategi berdasarkan temporal test.

**Penanda keputusan pembimbing [K-02].** Konfirmasi apakah istilah *evaluasi temporal eksploratori* dan batas bahwa ia bukan holdout konfirmatori tetap dipertahankan dalam naskah final.

<!-- pagebreak -->

# BAB V HASIL DAN PEMBAHASAN

## 5.1 Hasil

### 5.1.1 Cohort analitik dan split waktu

Cohort analitik terdiri dari 24.141 peserta NHANES dewasa tanpa diabetes yang dilaporkan sendiri dengan HbA1c teramati. Ukuran cohort, jumlah event, dan complete cases per split waktu ditampilkan pada Tabel 5.1. Periode Agustus 2021–Agustus 2023 tetap disebut evaluasi temporal eksploratori.

**Tabel 5.1. Ringkasan cohort analitik per split waktu.**

{tables['cohort']}

*Sumber: `table_01_cohort_split.csv`, Tahap 9 rerun v3. Tabel disalin tanpa rerun cohort.*

### 5.1.2 Coverage dan kinerja pada populasi yang menerima skor

Pada evaluasi temporal eksploratori, MI menghasilkan skor untuk semua 4.698 peserta eligible (100,00%). CCA, IPW, dan IPW-trimmed masing-masing menghasilkan skor untuk 3.869 peserta (82,35%), sehingga dalam pipeline ini MI mencakup 829 peserta eligible lebih banyak daripada tiga strategi tersebut. Model reduced menghasilkan skor untuk 4.687 peserta (99,77%).

Tabel 5.2a dan 5.2b adalah pemisahan layout dari tabel sumber v3 yang sama; seluruh angka sumber dipertahankan. Karena strategi memiliki populasi scored yang berbeda, AUROC pada bagian ini tidak dipakai untuk menetapkan strategi yang lebih baik.

**Tabel 5.2a. Coverage, event, dan metrik utama pada populasi yang menerima skor.**

{tables['scored_a']}

**Tabel 5.2b. Metrik threshold dan kalibrasi pada populasi yang menerima skor.**

{tables['scored_b']}

*Sumber: `table_02_primary_temporal_strategy_scored.csv`, Tahap 9 rerun v3. PPV = positive predictive value; NPV = negative predictive value.*

![Gambar 5.1. Cakupan prediksi pada evaluasi temporal eksploratori.](../tahap9_hasil_rerun_20261003_v3/figure_01_coverage_temporal.png)

### 5.1.3 Perbandingan pada common complete-case temporal subset

Sebanyak 3.869 peserta temporal memiliki seluruh prediktor primer dan menjadi populasi yang sama untuk membandingkan strategi. AUROC CCA, MI, IPW, dan IPW-trimmed berada pada rentang 0,7565–0,7566. IK bootstrap 95% berasal dari 1.000 replikasi untuk metrik individual; IK tersebut bukan uji beda berpasangan antarstrategi. Karena itu, hasil hanya menunjukkan kesamaan angka secara deskriptif pada subset yang sama, tanpa klaim kesetaraan atau superioritas statistik.

**Tabel 5.3a. Diskriminasi dan Brier score pada common complete-case temporal subset.**

{tables['common_a']}

**Tabel 5.3b. Kalibrasi dan metrik threshold pada common complete-case temporal subset.**

{tables['common_b']}

*Sumber: `table_03_primary_common_complete_case.csv`, Tahap 9 rerun v3. IK = interval kepercayaan bootstrap metrik individual.*

![Gambar 5.2. AUROC pada common complete-case subset (n=3.869) dengan IK bootstrap 95%. IK adalah IK metrik individual, bukan uji beda berpasangan.](../tahap9_hasil_rerun_20261003_v3/figure_02_auroc_common_complete_case.png)

### 5.1.4 Diagnostik IPW dan kuintil skor risiko

Pada evaluasi temporal, ESS IPW adalah 3.862,2 dari 3.869 complete cases (99,83%) dan ESS IPW-trimmed 3.862,3 (99,83%). Bobot IPW berkisar 0,9220–1,1702; trimming P1/P99 membatasi maksimum menjadi 1,1296. Angka ini menggambarkan tidak adanya penurunan ESS yang besar pada data tersebut, tetapi tidak membuktikan asumsi MAR atau positivity.

**Tabel 5.4a. Effective sample size IPW pada evaluasi temporal.**

{tables['ess_a']}

**Tabel 5.4b. Distribusi bobot IPW pada evaluasi temporal.**

{tables['ess_b']}

*Sumber: `table_04_ipw_ess_temporal.csv`, Tahap 9 rerun v3.*

Proporsi outcome meningkat dari kuintil skor risiko terendah ke tertinggi pada semua strategi. Misalnya, CCA meningkat dari 3,75% pada Q1 menjadi 54,91% pada Q5; MI meningkat dari 4,26% menjadi 53,94% pada kuintil yang dihitung dalam populasi scored masing-masing.

**Tabel 5.5. Peserta dan proporsi outcome menurut kuintil skor risiko temporal.**

{tables['quintiles']}

*Sumber: `table_06_risk_quintile_event_rate_temporal.csv`, Tahap 9 rerun v3. Angka dalam kurung adalah proporsi outcome pada kuintil strategi bersangkutan.*

![Gambar 5.3. Proporsi outcome HbA1c ≥5,7% menurut kuintil skor risiko per strategi.](../tahap9_hasil_rerun_20261003_v3/figure_03_risk_quintile_event_rate.png)

### 5.1.5 Analisis sensitivitas dan benchmark

Pada sensitivitas kehamilan ketat, perubahan AUROC primer berkisar -0,0003 sampai -0,0006. Benchmark regresi logistik tanpa regularisasi memperlihatkan perubahan AUROC terhadap elastic-net antara -0,00001 dan +0,00052. Hasil tersebut dilaporkan sebagai sensitivitas/benchmark dan tidak digunakan untuk memilih ulang strategi berdasarkan temporal test.

Pada outcome HbA1c ≥6,5%, jumlah event temporal adalah 94 untuk CCA/IPW/IPW-trimmed dan 116 untuk MI/reduced. AUROC CCA/IPW/IPW-trimmed sekitar 0,8024, MI 0,7932, dan reduced 0,6728. Outcome lebih jarang dan definisinya berbeda dari outcome primer; angka tersebut tidak ditafsirkan sebagai perubahan performa primer atau klaim diagnostik.

**Tabel 5.6a. AUROC primer, sensitivitas kehamilan ketat, dan benchmark tanpa regularisasi.**

{tables['sensitivity_a']}

**Tabel 5.6b. Outcome sensitivitas HbA1c ≥6,5%.**

{tables['sensitivity_b']}

*Sumber: `table_05_sensitivity_benchmark.csv`, Tahap 9 rerun v3.*

![Gambar 5.4. Kestabilan AUROC pada sensitivitas dan benchmark. Panel kiri menunjukkan AUROC elastic-net primer; panel kanan menunjukkan perubahan terhadap primer (garis 0 = tidak ada perubahan).](../tahap9_hasil_rerun_20261003_v3/figure_04_robustness_auroc.png)

## 5.2 Pembahasan

### 5.2.1 Jawaban terhadap pertanyaan penelitian

Dalam pipeline yang dilaporkan, strategi berbeda terutama pada **coverage prediksi**. MI memberi skor kepada seluruh peserta temporal eligible, sedangkan CCA/IPW/IPW-trimmed memberi skor kepada complete cases. IPW tidak dirancang untuk mengisi prediktor yang hilang, sehingga coverage-nya sesuai dengan CCA pada panel yang sama. Model reduced hampir mencapai coverage MI, tetapi memakai panel predictor yang berbeda dan karenanya tidak dapat diposisikan sebagai uji murni antarstrategi missing-data full-predictor.

Pada common complete-case subset, AUROC full-predictor berada dalam rentang sempit secara numerik. Hasil itu tidak memberikan dasar untuk menyatakan salah satu strategi lebih unggul, setara, atau tidak berbeda secara statistik karena tidak dilakukan uji beda berpasangan dan IK bootstrap yang tersedia adalah IK metrik individual. Brier score serta calibration slope juga perlu dibaca bersama dengan population coverage, bukan sebagai sertifikat kesiapan aplikasi.

### 5.2.2 Kaitan dengan evidence set SLR

Temuan coverage konsisten secara konseptual dengan SLR draf-final: complete-record restriction dapat mengubah siapa yang memperoleh prediksi, sedangkan MI dapat mempertahankan peserta dengan predictor hilang bila model dan auxiliary information mendukung. Namun, SLR tidak memberikan dasar untuk menyatakan MI selalu lebih baik. Bukti metodologis yang dinilai menunjukkan hasil CCA versus MI dapat bergantung pada mekanisme/proposi missingness, ukuran sampel, compatibilitas model imputasi dengan model analisis, penalisation, dan nesting validation (Vergouw et al., 2010 [C0076]; *Accommodating the Analysis Model…*, 2026 [D0037]; *Multiple imputation for missing values…*, 2026 [D0039]).

Contoh applied NHANES memperlihatkan MICE dan validasi temporal/later-cycle, tetapi juga memberi perhatian pada restriction karena kelengkapan data atau ketersediaan predictor (De Silva et al., 2021 [M00659]; *Ensemble Learning Models…*, 2020 [PMID-32554386]). Studi EHR D0048 menggunakan imputation/missingness indicators dan temporal test, tetapi berbeda dalam populasi, predictor window, dan follow-up. Dengan demikian, studi-studi tersebut memberi konteks desain, bukan pembanding hasil secara langsung.

### 5.2.3 Kalibrasi, bobot IPW, dan boundary interpretasi

Calibration slope strategi full-predictor pada common subset berada dekat 1, sedangkan calibration intercept tetap negatif. Tidak dilakukan recalibration pada evaluasi temporal; hasil tidak boleh disebut kalibrasi sempurna. ESS IPW yang mendekati jumlah complete cases dan rentang bobot yang sempit menunjukkan bahwa di data ini tidak tampak kehilangan ESS yang besar. Akan tetapi, diagnostic tersebut tidak membuktikan MAR, positivity, spesifikasi completion model, atau eliminasi selection bias.

Kenaikan proporsi outcome dari kuintil skor rendah ke tinggi adalah deskripsi pemeringkatan pada data evaluasi. Ia tidak membuktikan adanya hubungan kausal predictor–outcome, tidak menggantikan external clinical validation, dan tidak menetapkan cut-off diagnosis.

### 5.2.4 Kekuatan penelitian

Kekuatan rancangan meliputi cohort dan outcome yang dipra-spesifikasi, HbA1c yang tidak dijadikan prediktor, pemisahan waktu, penguncian threshold sebelum temporal test, pembandingan strategi pada panel/model dasar sama, pelaporan common complete-case subset, dan penyajian coverage bersama metrik kinerja. Paket v3 juga melaporkan bootstrap individual, kuintil risiko, sensitivitas kehamilan, benchmark tanpa regularisasi, outcome sensitivitas, serta diagnostik bobot IPW.

### 5.2.5 Keterbatasan

1. Evaluasi temporal 2021–2023 bersifat eksploratori dan bukan holdout konfirmatori; tidak ada tuning baru yang diambil dari periode itu, tetapi hasil tetap membutuhkan replikasi/validasi selanjutnya.
2. Bootstrap memberikan IK metrik individual, bukan uji beda berpasangan; naskah tidak dapat mendukung klaim kesetaraan, nonsignifikansi, atau superioritas statistik antarmetode.
3. MI menggunakan pendekatan praktis untuk pemetaan kategori yang diimputasi; asumsi MAR dan spesifikasi model imputasi tidak dapat dibuktikan hanya dari data ini.
4. IPW hanya memberi skor pada complete cases; ESS/rentang bobot tidak membuktikan positivity, MAR, atau spesifikasi completion model.
5. Tidak ada klaim estimasi prevalensi nasional berbobot, kausalitas, diagnosis, clinical utility, atau fairness formal. Hasil subgroup tidak dipakai untuk membuat klaim perbedaan kelompok karena tidak ada IK bootstrap subgroup atau uji fairness formal dalam narasi ini.
6. Model reduced memiliki predictor panel berbeda, sehingga perbandingannya adalah benchmark informasi-versus-coverage, bukan pembandingan murni CCA–MI–IPW.
7. SLR masih `{status}`. Pencarian tidak exhaustive: OpenAlex O03 hanya mengarsipkan 200/223 hasil, citation chaining bersifat supplementary/capped, dan 271 record `unresolved_access` tidak boleh dianggap exclusion. Tidak ada independent duplicate screening/extraction/appraisal yang diklaim.
8. Dua belas `unresolved_eligibility`, kebijakan preprint tertentu, potential leakage/timing pada beberapa studi, provenance delapan recovered PDF delta, serta 45 historical applied record `not_appraised` masih membutuhkan adjudikasi atau arahan pembimbing.

**Penanda keputusan pembimbing [K-03].** Konfirmasi bahwa semua limitation SLR tetap tercantum hingga audit/adjudikasi pembimbing selesai.

<!-- pagebreak -->

# BAB VI PENUTUP

## 6.1 Kesimpulan

1. Pada evaluasi temporal eksploratori 2021–2023, MI menghasilkan skor untuk 4.698/4.698 peserta eligible (100,00%), sedangkan CCA, IPW, dan IPW-trimmed menghasilkan skor untuk 3.869/4.698 peserta (82,35%). Dalam pipeline ini, perbedaan yang paling jelas adalah coverage prediksi.
2. Pada common complete-case temporal subset (n=3.869), AUROC CCA, MI, IPW, dan IPW-trimmed berada pada rentang 0,7565–0,7566. Karena IK bootstrap adalah IK metrik individual dan bukan uji beda berpasangan, hasil tidak digunakan untuk menyatakan kesetaraan atau superioritas statistik.
3. ESS IPW mendekati jumlah complete cases dan trimming menghasilkan angka yang serupa pada hasil ini. Diagnostic bobot tersebut tidak membuktikan asumsi missingness/positivity atau menghapus kemungkinan selection.
4. Evidence set SLR draf-final mendukung gap desain empiris yang terbatas: belum ditemukan dalam record yang dinilai suatu perbandingan langsung CCA–MI–IPW dengan seluruh elemen target skripsi. Pernyataan ini tidak merupakan klaim bahwa tidak ada studi serupa di seluruh literatur dan tetap menunggu adjudikasi pembimbing.

## 6.2 Saran

1. Pembimbing perlu mengadjudikasi SLR, terutama stopping rule historical, 12 record `unresolved_eligibility`, kebijakan preprint, audit timing/leakage, provenance delta, dan ruang lingkup CHARMS/PROBAST.
2. Sebelum klaim final, pertimbangkan analisis ketidakpastian atau uji berpasangan yang tepat bila akan membandingkan perbedaan antarmetode secara inferensial.
3. Pengembangan berikutnya dapat mengevaluasi external temporal replication, survey-weighted descriptive target yang terpisah, calibration updating yang dipra-spesifikasi, serta subgroup/fairness analysis dengan ketidakpastian yang memadai.
4. Pelaporan akhir sebaiknya mempertahankan coverage, calibration, discrimination, metric threshold, dan diagnostik IPW sebagai dimensi yang saling melengkapi.

<!-- pagebreak -->

# DAFTAR PUSTAKA

*Catatan: Daftar ini memuat sumber yang dirujuk dalam draf ini dan artefak proyek yang menjadi dasar angka. Metadata studi applied/metodologis ditarik dari paket SLR draf-final; ia bukan daftar pustaka final yang telah diadjudikasi.*

1. A combined strategy of feature selection and machine learning to identify predictors of prediabetes. (2020). *Journal of the American Medical Informatics Association: JAMIA*. https://doi.org/10.1093/jamia/ocz204 [PMID-31889178].
2. Accommodating the Analysis Model in Multiple Imputation for the Weibull Mixture Cure Model: Performance Under Penalized Likelihood. (2026). *Statistics in Medicine*. https://doi.org/10.1002/sim.70437 [D0037].
3. Cichosz, S. L., Bender, C., & Hejlesen, O. (2025). Explainable machine learning-based approach to identify people at risk of diabetes using physical activity monitoring. *BioMedInformatics*. https://doi.org/10.3390/biomedinformatics5010001 [M00657].
4. De Silva, K., Lim, S., Mousa, A., Teede, H., Forbes, A., Demmer, R. T., Jönsson, D., & Enticott, J. (2021). Nutritional markers of undiagnosed type 2 diabetes in adults: Findings of a machine learning analysis with external validation and benchmarking. *PLoS ONE*. https://doi.org/10.1371/journal.pone.0250832 [M00659].
5. Development, validation and recalibration of a prediction model for prediabetes: an EHR and NHANES-based study. (2024). *BMC Medical Informatics and Decision Making*. https://doi.org/10.1186/s12911-024-02803-w [PMID-39696411].
6. Ensemble Learning Models Based on Noninvasive Features for Type 2 Diabetes Screening: Model Development and Validation. (2020). *JMIR Medical Informatics*. https://doi.org/10.2196/15431 [PMID-32554386].
7. Effects of Different Missing Data Imputation Techniques on the Performance of Undiagnosed Diabetes Risk Prediction Models in a Mixed-Ancestry Population of South Africa. (2015). *PLoS ONE*. https://doi.org/10.1371/journal.pone.0139210 [PMID-26406594].
8. Fan, Z.-Y., Ran, X.-H., Wang, N., Zhao, T.-Y., Li, H., Liu, X., Wu, J., Yang, Z., Chen, G., Yang, L., & Ma, X. (2026). Development and validation of an interpretable machine learning model for predicting progression from prediabetes to type 2 diabetes. *World Journal of Diabetes*. https://doi.org/10.4239/wjd.122555 [M01281].
9. Multiple imputation for missing values in ordinal variables from cancer registry data when performing Cox proportional hazards regression. (2026). *BMC Medical Research Methodology*. https://doi.org/10.1186/s12874-026-02790-8 [D0039].
10. Risk stratification at prediabetes onset and association with diabetes outcomes using EHR data. (2025). *npj Metabolic Health and Disease*. https://doi.org/10.1038/s44324-025-00091-0 [D0048].
11. Vergouw, D., Heymans, M. W., Peat, G., Kuijpers, T., Croft, P., de Vet, H. C. W., van der Horst, H. E., & van der Windt, D. A. W. M. (2010). The search for stable prognostic models in multiple imputed data sets. *BMC Medical Research Methodology, 10*, 81. https://doi.org/10.1186/1471-2288-10-81 [C0076].
12. Bi, Y., Yuan, X., Wang, Y., Sun, C., & Tian, S. (2026). Machine-learning-based prediction model of type 2 diabetes using liver enzymes: a cross-sectional study. *Frontiers in Endocrinology*. https://doi.org/10.3389/fendo.2026.1905144 [M01313].
13. Proyek Skripsi NHANES. (2026a). *Protocol Analisis: Missingness dan Evaluasi Temporal* (v0.2) [Dokumen internal]. `docs/protocol_analisis.md`.
14. Proyek Skripsi NHANES. (2026b). *Draf Hasil NHANES — Tahap 9A (Revisi Pelaporan v3)* [Dokumen internal]. `docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md`.
15. Proyek Skripsi NHANES. (2026c). *Tabel dan Grafik Hasil NHANES — Tahap 9B (Revisi Pelaporan v3)* [Paket artefak internal]. `docs/tahap9_hasil_rerun_20261003_v3/`.
16. Proyek Skripsi NHANES. (2026d). *SLR draft-final siap review pembimbing* [Paket artefak internal; status pending supervisor adjudication]. `docs/literature_review/final_draft_review/20261005_slr_draft_final_ready_for_supervisor_review/`.
17. Proyek Skripsi NHANES. (2026e). *Paket ringkas review pembimbing — SLR* [Paket artefak internal]. `docs/literature_review/supervisor_review_packet_20261005/`.

<!-- pagebreak -->

# LAMPIRAN

## Lampiran A. Peta artefak sumber dan batas penggunaan

| Artefak | Peran dalam draf | Batas penggunaan |
| --- | --- | --- |
| `docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md` | Narasi hasil Tahap 9 v3 | Dipakai untuk narasi; bukan rerun baru. |
| `docs/tahap9_hasil_rerun_20261003_v3/` | Tabel 1–6 dan Gambar 1–4 | Tabel/gambar dicantumkan tanpa mengubah artefak sumber. |
| `docs/protocol_analisis.md` | Definisi cohort/outcome/strategi/evaluasi | Rujukan desain dan batas klaim. |
| `docs/literature_review/final_draft_review/20261005_slr_draft_final_ready_for_supervisor_review/` | Evidence set, SLR narrative, CHARMS/PROBAST, PRISMA | Status draf-final pending supervisor adjudication. |
| `docs/literature_review/supervisor_review_packet_20261005/` | Ringkasan SLR dan register adjudikasi | Bukan pengganti audit/keputusan pembimbing. |

## Lampiran B. Catatan pembacaan tabel dan grafik NHANES v3

1. Tabel 5.2a–5.2b adalah split layout dari `table_02_primary_temporal_strategy_scored.csv`; tidak ada nilai yang diubah.
2. Tabel 5.3a–5.3b adalah split layout dari `table_03_primary_common_complete_case.csv`; IK adalah bootstrap 1.000 replikasi untuk metrik individual.
3. Tabel 5.4a–5.4b adalah split layout dari `table_04_ipw_ess_temporal.csv`.
4. Tabel 5.6a–5.6b adalah split layout dari `table_05_sensitivity_benchmark.csv`.
5. Tabel 5.5 berasal dari `table_06_risk_quintile_event_rate_temporal.csv`.
6. Gambar 5.1–5.4 adalah embedding langsung dari empat PNG dalam paket Tahap 9 v3; caption dipertahankan sesuai makna artefak sumber.

## Lampiran C. Register pertanyaan dan penanda keputusan pembimbing

Isi kolom jawaban dengan **Ya**, **Tidak**, atau **Komentar**. Jawaban tidak dianggap persetujuan sampai diisi/diparaf pembimbing.

| ID | Pertanyaan/penanda keputusan | Jawaban Ya/Tidak/Komentar | Catatan/perubahan yang diminta | Paraf/tanggal |
| --- | --- | --- | --- | --- |
| K-01 | Apakah wording gap/kebaruan dibatasi pada evidence set SLR yang dinilai dan tidak menyatakan penelitian pertama atau cakupan literatur exhaustif? |  |  |  |
| K-02 | Apakah label “evaluasi temporal eksploratori” untuk 2021–2023, bukan holdout konfirmatori, disetujui? |  |  |  |
| K-03 | Apakah seluruh batas SLR tetap ditulis sampai adjudikasi selesai? |  |  |  |
| K-04 | Apakah angka draf SLR 70 applied, 59 methodological, 12 unresolved eligibility, dan 271 unresolved access dapat dipakai dengan label pending adjudication? |  |  |  |
| K-05 | Apakah stopping rule yang memindahkan 31 prior inclusion historical tanpa full text terdokumentasi menjadi unresolved_access pada layer turunan disetujui? |  |  |  |
| K-06 | Bagaimana kebijakan peer-review/preprint untuk D0005, D0049, C0298, M01449, dan M01481 akan ditetapkan? |  |  |  |
| K-07 | Apakah audit timing/leakage untuk D0018, D0029, dan D0048 memerlukan perubahan narasi/eligibility? |  |  |  |
| K-08 | Apakah satu putaran legal retrieval delta (12 verified, 11 unresolved) dan audit provenance delapan recovered PDF diterima? |  |  |  |
| K-09 | Apakah 45 applied historical row dapat tetap `not_appraised` hingga source-level CHARMS/PROBAST diprioritaskan? |  |  |  |
| K-10 | Apakah interpretasi Bab V sudah memisahkan coverage seluruh cohort dari metrik common complete-case? |  |  |  |
| K-11 | Apakah kalimat tentang AUROC/IK sudah cukup menolak klaim superioritas, kesetaraan, atau uji beda statistik? |  |  |  |
| K-12 | Apakah limitation MI, IPW, MAR/positivity, calibration, dan status eksploratori sudah cukup untuk review ini? |  |  |  |
| K-13 | Apakah hasil perlu ditambah analisis pasangan/ketidakpastian sebelum naskah final? |  |  |  |
| K-14 | Apakah struktur Bab I–VI sudah sesuai Addendum Sistematika TA & Skripsi? |  |  |  |
| K-15 | Perubahan prioritas apa yang harus dilakukan sebelum draf berikutnya? |  |  |  |

---

**Pernyataan kontrol dokumen.** Draf ini tidak mengubah raw export, ledger, paket SLR final-draft, artefak NHANES, atau dokumen Word proposal lama. Naskah dan DOCX dibuat sebagai artefak turunan baru untuk review pembimbing.
"""


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def set_cell_margins(cell, top: int = 60, start: int = 60, bottom: int = 60, end: int = 60) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def add_field(paragraph, instruction: str) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction_text = OxmlElement("w:instrText")
    instruction_text.set(qn("xml:space"), "preserve")
    instruction_text.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "Perbarui field di Microsoft Word"
    separate.append(text)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction_text, separate, end])


def set_update_fields_on_open(document: Document) -> None:
    settings = document.settings.element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")


def setup_document_styles(document: Document) -> None:
    section = document.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(4)
    section.right_margin = Cm(3)
    section.top_margin = Cm(3)
    section.bottom_margin = Cm(3)
    section.header_distance = Cm(1.25)
    section.footer_distance = Cm(1.25)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.font.size = Pt(12)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(0)

    for name, size, alignment in (("Heading 1", 14, WD_ALIGN_PARAGRAPH.CENTER), ("Heading 2", 12, WD_ALIGN_PARAGRAPH.LEFT), ("Heading 3", 12, WD_ALIGN_PARAGRAPH.LEFT)):
        style = document.styles[name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        style.font.size = Pt(size)
        style.font.bold = True
        style.paragraph_format.alignment = alignment
        style.paragraph_format.space_before = Pt(10 if name == "Heading 1" else 8)
        style.paragraph_format.space_after = Pt(5)
        style.paragraph_format.line_spacing = 1.15

    if "Caption" not in document.styles:
        document.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
    caption = document.styles["Caption"]
    caption.font.name = "Times New Roman"
    caption._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    caption.font.size = Pt(10)
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.line_spacing = 1.0
    caption.paragraph_format.space_before = Pt(4)
    caption.paragraph_format.space_after = Pt(4)

    if "Table Text" not in document.styles:
        document.styles.add_style("Table Text", WD_STYLE_TYPE.PARAGRAPH)
    table_text = document.styles["Table Text"]
    table_text.font.name = "Times New Roman"
    table_text._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    table_text.font.size = Pt(8)
    table_text.paragraph_format.line_spacing = 1.0
    table_text.paragraph_format.space_after = Pt(0)
    table_text.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    for section in document.sections:
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        footer.add_run("Halaman ")
        add_field(footer, "PAGE")

    document.core_properties.title = THESIS_TITLE
    document.core_properties.subject = "Draf skripsi lengkap untuk review pembimbing"
    document.core_properties.author = "[Nama mahasiswa diisi sebelum pengajuan]"
    document.core_properties.comments = "Derived review draft; not final; no source artifacts modified."
    set_update_fields_on_open(document)


def add_inline_markdown(paragraph, text: str) -> None:
    """Add lightweight bold/italic/code formatting without interpreting citations."""
    pattern = re.compile(r"(\*\*.*?\*\*|`.*?`|\*.*?\*)")
    cursor = 0
    for match in pattern.finditer(text):
        if match.start() > cursor:
            paragraph.add_run(text[cursor : match.start()])
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            run.bold = True
        elif token.startswith("`"):
            run = paragraph.add_run(token[1:-1])
            run.font.name = "Courier New"
            run.font.size = Pt(10)
        else:
            run = paragraph.add_run(token[1:-1])
            run.italic = True
        cursor = match.end()
    if cursor < len(text):
        paragraph.add_run(text[cursor:])


def parse_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    table_lines: list[str] = []
    index = start
    while index < len(lines) and lines[index].strip().startswith("|"):
        table_lines.append(lines[index].strip())
        index += 1
    rows: list[list[str]] = []
    for line_index, line in enumerate(table_lines):
        cells = [cell.strip().replace("\\|", "|") for cell in line.strip().strip("|").split("|")]
        if line_index == 1 and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
            continue
        rows.append(cells)
    return rows, index


def add_docx_table(document: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    table = document.add_table(rows=0, cols=width)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for row_index, values in enumerate(normalized):
        cells = table.add_row().cells
        for column_index, value in enumerate(values):
            cell = cells[column_index]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            p = cell.paragraphs[0]
            p.style = "Table Text"
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if column_index > 0 else WD_ALIGN_PARAGRAPH.LEFT
            add_inline_markdown(p, value)
            if row_index == 0:
                set_cell_shading(cell, "D9EAF7")
                for run in p.runs:
                    run.bold = True
        if row_index == 0:
            set_repeat_table_header(table.rows[0])
    document.add_paragraph()


def add_cover(document: Document) -> None:
    document.add_paragraph().paragraph_format.space_after = Pt(36)
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(20)
    run = title.add_run(THESIS_TITLE)
    run.bold = True
    run.font.name = "Times New Roman"
    run.font.size = Pt(15)

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.paragraph_format.space_after = Pt(18)
    r = subtitle.add_run("DRAF SKRIPSI LENGKAP UNTUK REVIEW PEMBIMBING")
    r.bold = True
    r.font.size = Pt(13)
    r.font.color.rgb = RGBColor(192, 0, 0)

    status = document.add_paragraph()
    status.alignment = WD_ALIGN_PARAGRAPH.CENTER
    status.paragraph_format.space_after = Pt(44)
    status.add_run("Status: ").bold = True
    status.add_run("belum final; SLR masih draft-final pending supervisor adjudication.")

    identity = [
        "Nama mahasiswa  : [isi sebelum pengajuan]",
        "NIM             : [isi sebelum pengajuan]",
        "Program studi   : [isi sebelum pengajuan]",
        "Pembimbing      : [isi sebelum pengajuan]",
        "Tanggal draf    : 5 Oktober 2026",
    ]
    for item in identity:
        p = document.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(item)

    document.add_paragraph().paragraph_format.space_after = Pt(40)
    note = document.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note.paragraph_format.left_indent = Cm(1)
    note.paragraph_format.right_indent = Cm(1)
    note.add_run("Kontrol dokumen. ").bold = True
    note.add_run(
        "Draf ini adalah artefak turunan baru. Ia tidak mengubah raw export, ledger, SLR final-draft, "
        "artefak NHANES, atau proposal Word lama."
    )
    document.add_page_break()


def add_toc(document: Document) -> None:
    heading = document.add_paragraph(style="Heading 1")
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    heading.add_run("DAFTAR ISI")
    note = document.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note.add_run("Perbarui field daftar isi di Microsoft Word sebelum dicetak.").italic = True
    toc = document.add_paragraph()
    add_field(toc, 'TOC \\o "1-3" \\h \\z \\u')
    document.add_page_break()


def add_figure(document: Document, markdown_path: Path, alt_text: str, relative_path: str) -> None:
    figure_path = (markdown_path.parent / relative_path).resolve()
    if not figure_path.is_file():
        raise FileNotFoundError(f"Referenced figure not found: {figure_path}")
    image_paragraph = document.add_paragraph()
    image_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    image_paragraph.add_run().add_picture(str(figure_path), width=Inches(6.05))
    caption = document.add_paragraph(style="Caption")
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_inline_markdown(caption, alt_text)


def render_markdown_to_docx(markdown_path: Path, output_path: Path) -> None:
    document = Document()
    setup_document_styles(document)
    add_cover(document)

    lines = markdown_path.read_text(encoding="utf-8").splitlines()
    # The Markdown has a visible cover/provenance block. DOCX receives a
    # separately formatted cover, so its body starts from the abstract.
    try:
        lines = lines[lines.index("# ABSTRAK") :]
    except ValueError as error:
        raise ValueError("Markdown manuscript lacks the ABSTRAK start marker") from error
    current: list[str] = []
    pending_toc = False
    started_body = False

    def flush_paragraph() -> None:
        nonlocal current
        if not current:
            return
        text = clean_text(" ".join(current))
        if text:
            if text.startswith("**Tabel "):
                paragraph = document.add_paragraph(style="Caption")
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            elif text.startswith("*Sumber:") or text.startswith("*Catatan:"):
                paragraph = document.add_paragraph(style="Caption")
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            elif text.startswith("**Penanda keputusan pembimbing"):
                paragraph = document.add_paragraph()
                paragraph.paragraph_format.left_indent = Cm(0.5)
                paragraph.paragraph_format.right_indent = Cm(0.5)
            else:
                paragraph = document.add_paragraph()
            add_inline_markdown(paragraph, text)
        current = []

    index = 0
    while index < len(lines):
        raw = lines[index]
        stripped = raw.strip()
        if pending_toc and not stripped.startswith("# "):
            # Markdown retains a reader instruction for its static TOC; DOCX
            # replaces the entire block with a Word TOC field.
            index += 1
            continue
        if stripped == "<!-- pagebreak -->":
            flush_paragraph()
            document.add_page_break()
            index += 1
            continue
        if stripped.startswith("# "):
            flush_paragraph()
            heading_text = stripped[2:].strip()
            if heading_text == "DAFTAR ISI":
                pending_toc = True
                index += 1
                continue
            toc_inserted = False
            if pending_toc:
                add_toc(document)
                pending_toc = False
                toc_inserted = True
            if started_body and not toc_inserted and (heading_text.startswith("BAB ") or heading_text in {"DAFTAR PUSTAKA", "LAMPIRAN"}):
                document.add_page_break()
            paragraph = document.add_paragraph(style="Heading 1")
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.add_run(heading_text)
            started_body = True
            index += 1
            continue
        if stripped.startswith("## "):
            flush_paragraph()
            paragraph = document.add_paragraph(style="Heading 2")
            add_inline_markdown(paragraph, stripped[3:].strip())
            index += 1
            continue
        if stripped.startswith("### "):
            flush_paragraph()
            paragraph = document.add_paragraph(style="Heading 3")
            add_inline_markdown(paragraph, stripped[4:].strip())
            index += 1
            continue
        if stripped.startswith("|"):
            flush_paragraph()
            table, index = parse_table(lines, index)
            add_docx_table(document, table)
            continue
        image_match = re.fullmatch(r"!\[(.+)]\((.+)\)", stripped)
        if image_match:
            flush_paragraph()
            add_figure(document, markdown_path, image_match.group(1), image_match.group(2))
            index += 1
            continue
        if stripped.startswith("```"):
            flush_paragraph()
            index += 1
            code_lines = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            code = document.add_paragraph()
            code.paragraph_format.left_indent = Cm(0.75)
            code.paragraph_format.right_indent = Cm(0.75)
            code.paragraph_format.line_spacing = 1.0
            run = code.add_run("\n".join(code_lines))
            run.font.name = "Courier New"
            run.font.size = Pt(9)
            index += 1
            continue
        bullet_match = re.match(r"^[-*]\s+(.+)$", stripped)
        ordered_match = re.match(r"^\d+\.\s+(.+)$", stripped)
        if bullet_match or ordered_match:
            flush_paragraph()
            paragraph = document.add_paragraph(style="List Bullet" if bullet_match else "List Number")
            add_inline_markdown(paragraph, (bullet_match or ordered_match).group(1))
            index += 1
            continue
        if not stripped:
            flush_paragraph()
            index += 1
            continue
        current.append(stripped)
        index += 1
    flush_paragraph()
    if pending_toc:
        add_toc(document)
    document.save(output_path)


def output_manifest(output_dir: Path, validation: dict[str, Any]) -> dict[str, Any]:
    files = [
        {
            "path": str(path.relative_to(output_dir)),
            "sha256": file_hash(path),
            "bytes": path.stat().st_size,
        }
        for path in sorted(output_dir.rglob("*"))
        if path.is_file() and path.name != MANIFEST_NAME
    ]
    manifest = {
        "run_id": RUN_ID,
        "created_at_utc": utc_now(),
        "status": "derived_full_thesis_draft_pending_supervisor_review",
        "document_status": STATUS,
        "input_validation_all_checks_pass": validation["all_checks_pass"],
        "slr_status": validation["slr_source_status"],
        "raw_exports_modified": False,
        "historical_ledgers_modified": False,
        "final_draft_slr_modified": False,
        "nhanes_results_modified": False,
        "legacy_proposal_word_modified": False,
        "new_database_search_performed": False,
        "new_citation_chaining_performed": False,
        "independent_second_reviewer_claimed": False,
        "files": files,
    }
    (output_dir / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def validate_output(output_dir: Path, validation: dict[str, Any]) -> dict[str, Any]:
    markdown_path = output_dir / MARKDOWN_NAME
    docx_path = output_dir / DOCX_NAME
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "result": "pass" if passed else "fail", "detail": detail})

    markdown = markdown_path.read_text(encoding="utf-8")
    expected_sections = [
        "# BAB I PENDAHULUAN",
        "# BAB II TINJAUAN PUSTAKA",
        "# BAB III METODE PENELITIAN",
        "# BAB IV PERENCANAAN",
        "# BAB V HASIL DAN PEMBAHASAN",
        "# BAB VI PENUTUP",
        "# DAFTAR PUSTAKA",
        "# LAMPIRAN",
        "Lampiran C. Register pertanyaan dan penanda keputusan pembimbing",
    ]
    missing_sections = [item for item in expected_sections if item not in markdown]
    add("markdown_required_sections", not missing_sections, f"missing={missing_sections or 'none'}")
    headline_texts = ["70 studi applied", "59 studi metodologis", "12 record `unresolved_eligibility`", "271 record `unresolved_access`"]
    missing_headlines = [item for item in headline_texts if item not in markdown]
    add("markdown_slr_status_and_counts", not missing_headlines and "draft_final_locked_pending_supervisor_approval" in markdown, f"missing={missing_headlines or 'none'}")
    for filename in ["table_01_cohort_split.csv", "table_02_primary_temporal_strategy_scored.csv", "table_03_primary_common_complete_case.csv", "table_04_ipw_ess_temporal.csv", "table_05_sensitivity_benchmark.csv", "table_06_risk_quintile_event_rate_temporal.csv"]:
        add(f"markdown_references_{filename}", filename in markdown, "source table reference included")
    for filename in ["figure_01_coverage_temporal.png", "figure_02_auroc_common_complete_case.png", "figure_03_risk_quintile_event_rate.png", "figure_04_robustness_auroc.png"]:
        add(f"markdown_embeds_{filename}", filename in markdown, "source figure reference included")

    try:
        with zipfile.ZipFile(docx_path) as archive:
            bad_member = archive.testzip()
            media = [name for name in archive.namelist() if name.startswith("word/media/")]
            media_hashes = {file_hash_value for file_hash_value in (hashlib.sha256(archive.read(name)).hexdigest() for name in media)}
        add("docx_zip_integrity", bad_member is None, f"bad_member={bad_member}; embedded_media={len(media)}")
        expected_figure_hashes = {file_hash(path) for path in RESULT_DIR.glob("figure_*.png")}
        add(
            "docx_embeds_exact_nhanes_v3_figures",
            expected_figure_hashes <= media_hashes and len(expected_figure_hashes) == 4,
            f"expected_source_figures={len(expected_figure_hashes)}; exact_embedded_matches={len(expected_figure_hashes & media_hashes)}",
        )
    except Exception as error:  # pragma: no cover - validation detail is retained
        add("docx_zip_integrity", False, repr(error))
        add("docx_embeds_exact_nhanes_v3_figures", False, repr(error))
        media = []

    try:
        reopened = Document(docx_path)
        doc_text = "\n".join(paragraph.text for paragraph in reopened.paragraphs)
        doc_missing = [item for item in expected_sections[:8] if item[2:] not in doc_text]
        caption_count = sum("Tabel 5." in paragraph.text or "Gambar 5." in paragraph.text for paragraph in reopened.paragraphs)
        add(
            "docx_opens_with_python_docx",
            not doc_missing and len(reopened.inline_shapes) == 4 and len(reopened.tables) >= 15,
            f"missing_headings={doc_missing or 'none'}; inline_shapes={len(reopened.inline_shapes)}; tables={len(reopened.tables)}; captions={caption_count}",
        )
    except Exception as error:  # pragma: no cover
        add("docx_opens_with_python_docx", False, repr(error))

    output_manifest_data = read_json(output_dir / MANIFEST_NAME)
    manifest_bad = []
    for entry in output_manifest_data["files"]:
        path = output_dir / entry["path"]
        if not path.is_file() or path.stat().st_size != entry["bytes"] or file_hash(path) != entry["sha256"]:
            manifest_bad.append(entry["path"])
    add(
        "derived_output_manifest_hashes",
        not manifest_bad,
        f"{len(output_manifest_data['files']) - len(manifest_bad)}/{len(output_manifest_data['files'])} exact; mismatches={manifest_bad or 'none'}",
    )

    return {
        "validated_at_utc": utc_now(),
        "input_validation_all_checks_pass": validation["all_checks_pass"],
        "checks": checks,
        "all_checks_pass": all(check["result"] == "pass" for check in checks),
        "docx_path": DOCX_NAME,
        "markdown_path": MARKDOWN_NAME,
        "output_source_integrity_note": "Only output directory and this builder script were written; listed source artifacts were read-only.",
    }


def run(output_dir: Path = OUTPUT, overwrite_derived: bool = False) -> Path:
    output_dir = output_dir.resolve()
    if output_dir.exists() and not overwrite_derived:
        raise FileExistsError(f"Derived output already exists: {output_dir}")
    validation = validate_input_integrity()
    if not validation["all_checks_pass"]:
        failed = "; ".join(check["check"] for check in validation["checks"] if check["result"] != "pass")
        raise ValueError(f"Immutable input validation failed: {failed}")
    data = load_results()
    markdown = manuscript_markdown(data, validation)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        markdown_path = stage_dir / MARKDOWN_NAME
        markdown_path.write_text(markdown, encoding="utf-8")
        render_markdown_to_docx(markdown_path, stage_dir / DOCX_NAME)
        (stage_dir / "README.md").write_text(
            "# Draf skripsi lengkap untuk review pembimbing\n\n"
            f"- **Status:** `{STATUS}`\n"
            "- **Struktur:** mengikuti Addendum Sistematika TA & Skripsi (Bab I–VI).\n"
            "- **SLR:** `draft_final_locked_pending_supervisor_approval`; bukan adjudikasi final atau independent second review.\n"
            "- **NHANES:** tabel/grafik bersumber langsung dari Tahap 9 rerun v3 tanpa rerun analisis.\n"
            "- **Kontrol:** tidak ada raw export, ledger, SLR final-draft, hasil NHANES, atau proposal Word lama yang diubah.\n\n"
            f"Artefak utama: `{MARKDOWN_NAME}` dan `{DOCX_NAME}`. Lihat `{VALIDATION_NAME}` untuk validasi integritas dan pembukaan DOCX.\n",
            encoding="utf-8",
        )
        (stage_dir / "input_validation_report.json").write_text(json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        output_manifest(stage_dir, validation)
        output_validation = validate_output(stage_dir, validation)
        (stage_dir / VALIDATION_NAME).write_text(json.dumps(output_validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # Recreate manifest so it includes the output validation report.
        output_manifest(stage_dir, validation)
        # The prior validation predates the final manifest rewrite; validate once more with final hashes.
        output_validation = validate_output(stage_dir, validation)
        (stage_dir / VALIDATION_NAME).write_text(json.dumps(output_validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        output_manifest(stage_dir, validation)
        # The report's own content is intentionally not self-hashed. All non-manifest output files are in the final manifest.
        if not output_validation["all_checks_pass"]:
            failed = "; ".join(check["check"] for check in output_validation["checks"] if check["result"] != "pass")
            raise ValueError(f"Output validation failed: {failed}")
        if output_dir.exists():
            # Only remove a prior derived folder when explicitly requested.
            prior_manifest = output_dir / MANIFEST_NAME
            if not overwrite_derived or not prior_manifest.is_file():
                raise FileExistsError(f"Refusing to replace non-derived output: {output_dir}")
            prior = read_json(prior_manifest)
            if prior.get("run_id") != RUN_ID:
                raise ValueError(f"Refusing to replace unrelated directory: {output_dir}")
            shutil.rmtree(output_dir)
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--overwrite-derived", action="store_true", help="Replace only a prior folder produced by this script.")
    args = parser.parse_args()
    print(run(args.output_dir, args.overwrite_derived))


if __name__ == "__main__":
    main()
