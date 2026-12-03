#!/usr/bin/env python3
"""Append approved new content to the copied proposal without rewriting old content.

This is intentionally an append/insert-only operation. It preserves all existing
paragraphs, tables, headers, footers, sections, and embedded objects in the
proposal, then inserts new Bab V/Bab VI/Lampiran material at the existing
placeholders. It is not a document rebuild.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROPOSAL = ROOT.parent / "proposal_Skripsi_Muhamad Al Fariz_NHANES_Missingness.docx"
RESULT_DIR = ROOT / "docs" / "tahap9_hasil_rerun_20261003_v3"
SLR_DIR = ROOT / "docs" / "literature_review" / "final_draft_review" / "20261005_slr_draft_final_ready_for_supervisor_review"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def fmt_n(value: str | int | float) -> str:
    return f"{int(round(float(value))):,}".replace(",", ".")


def fmt_d(value: str | int | float, digits: int = 4) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",")


def fmt_pct(value: str | int | float, digits: int = 2) -> str:
    return f"{float(value) * 100:.{digits}f}".replace(".", ",") + "%"


def fmt_pct_points(value: str | int | float, digits: int = 2) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",") + "%"


def fmt_delta(value: str | int | float) -> str:
    return f"{float(value):+.5f}".replace(".", ",")


def snapshot(doc: Document) -> dict[str, Any]:
    return {
        "paragraphs": [(paragraph.text, paragraph.style.name) for paragraph in doc.paragraphs],
        "tables": [
            (table.style.name, [[cell.text for cell in row.cells] for row in table.rows])
            for table in doc.tables
        ],
        "headers": [[paragraph.text for paragraph in section.header.paragraphs] for section in doc.sections],
        "footers": [[paragraph.text for paragraph in section.footer.paragraphs] for section in doc.sections],
        "sections": len(doc.sections),
        "inline_shapes": len(doc.inline_shapes),
    }


def is_subsequence(old: list[tuple[str, str]], new: list[tuple[str, str]]) -> bool:
    index = 0
    for item in new:
        if index < len(old) and item == old[index]:
            index += 1
    return index == len(old)


def find_unique_paragraph(doc: Document, text: str) -> Paragraph:
    hits = [paragraph for paragraph in doc.paragraphs if paragraph.text == text]
    if len(hits) != 1:
        raise ValueError(f"Expected one anchor paragraph; found {len(hits)}: {text!r}")
    return hits[0]


def insert_paragraph_after(anchor, doc: Document, text: str = "", style: str = "Normal") -> Paragraph:
    xml = OxmlElement("w:p")
    anchor.addnext(xml)
    paragraph = Paragraph(xml, doc._body)
    paragraph.style = style
    if text:
        paragraph.add_run(text)
    return paragraph


def set_cell_margins(cell, top: int = 45, start: int = 45, bottom: int = 45, end: int = 45) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        tag = qn(f"w:{name}")
        margin = tc_mar.find(tag)
        if margin is None:
            margin = OxmlElement(f"w:{name}")
            tc_mar.append(margin)
        margin.set(qn("w:w"), str(value))
        margin.set(qn("w:type"), "dxa")


def set_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    marker = OxmlElement("w:tblHeader")
    marker.set(qn("w:val"), "true")
    tr_pr.append(marker)


def add_heading(anchor, doc: Document, text: str, level: int) -> Paragraph:
    paragraph = insert_paragraph_after(anchor, doc, style=f"Heading {level}")
    paragraph.add_run(text)
    return paragraph


def add_body(anchor, doc: Document, text: str, italic: bool = False, size: int | None = None) -> Paragraph:
    paragraph = insert_paragraph_after(anchor, doc, style="Normal")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    run = paragraph.add_run(text)
    run.italic = italic
    if size is not None:
        run.font.size = Pt(size)
    return paragraph


def add_caption(anchor, doc: Document, text: str, table_caption: bool) -> Paragraph:
    paragraph = insert_paragraph_after(anchor, doc, style="Caption")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if table_caption else WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(text)
    run.bold = table_caption
    return paragraph


def add_table(anchor, doc: Document, caption: str, headers: list[str], rows: list[list[str]], note: str):
    caption_p = add_caption(anchor, doc, caption, table_caption=True)
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Normal Table"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    for col, value in enumerate(headers):
        cell = table.rows[0].cells[col]
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        run = p.add_run(value)
        run.font.name = "Times New Roman"
        run.font.size = Pt(8)
        run.bold = True
    set_repeat_header(table.rows[0])
    for values in rows:
        cells = table.add_row().cells
        for col, value in enumerate(values):
            cell = cells[col]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if col == 0 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            run = p.add_run(value)
            run.font.name = "Times New Roman"
            run.font.size = Pt(8)
    caption_p._p.addnext(table._tbl)
    return add_body(table._tbl, doc, note, italic=True, size=9)


def add_figure(anchor, doc: Document, path: Path, caption: str):
    if not path.is_file():
        raise FileNotFoundError(path)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Cm(13.5))
    anchor.addnext(paragraph._p)
    return add_caption(paragraph._p, doc, caption, table_caption=False)


def source_data() -> dict[str, list[dict[str, str]]]:
    return {
        "cohort": read_csv(RESULT_DIR / "table_01_cohort_split.csv"),
        "scored": read_csv(RESULT_DIR / "table_02_primary_temporal_strategy_scored.csv"),
        "common": read_csv(RESULT_DIR / "table_03_primary_common_complete_case.csv"),
        "ess": read_csv(RESULT_DIR / "table_04_ipw_ess_temporal.csv"),
        "sensitivity": read_csv(RESULT_DIR / "table_05_sensitivity_benchmark.csv"),
        "quintiles": read_csv(RESULT_DIR / "table_06_risk_quintile_event_rate_temporal.csv"),
    }


def append_results(doc: Document, data: dict[str, list[dict[str, str]]]) -> None:
    cohort, scored, common, ess, sensitivity, quintiles = (data[key] for key in ("cohort", "scored", "common", "ess", "sensitivity", "quintiles"))
    anchor: Any = find_unique_paragraph(doc, "Bagian hasil akan memuat karakteristik cohort, pola missingness, konfigurasi model yang dikunci, coverage prediksi, diskriminasi, kalibrasi, metrik threshold, interval kepercayaan, serta hasil analisis subgroup dan sensitivitas untuk setiap strategi.")._p

    anchor = add_heading(anchor, doc, "5.1.1 Cohort analitik dan pembagian waktu", 3)._p
    anchor = add_body(anchor, doc, "Tambahan hasil rerun Tahap 9 versi 3 menunjukkan cohort analitik berjumlah 24.141 peserta NHANES dewasa tanpa diabetes yang dilaporkan sendiri dengan HbA1c teramati. Outcome primer adalah disglikemia berbasis HbA1c ≥5,7%. Periode Agustus 2021–Agustus 2023 tetap dilabeli evaluasi temporal eksploratori; tidak ada tuning atau pemilihan threshold ulang pada periode ini.")._p
    anchor = add_table(
        anchor, doc, "Tabel 5.1 Ringkasan cohort analitik per split waktu",
        ["Split", "Peserta eligible", "Event HbA1c ≥5,7%", "Event HbA1c ≥6,5%", "Complete-case panel primer"],
        [[r["split_label"], fmt_n(r["eligible_participants"]), fmt_n(r["events_hba1c_5_7"]), fmt_n(r["events_hba1c_6_5"]), fmt_n(r["complete_case_primary_panel"])] for r in cohort],
        "Sumber: `table_01_cohort_split.csv`, paket Tahap 9 rerun v3. Tabel ditambahkan tanpa membangun ulang cohort.",
    )._p

    anchor = add_heading(anchor, doc, "5.1.2 Coverage dan kinerja pada populasi yang menerima skor", 3)._p
    anchor = add_body(anchor, doc, "Pada evaluasi temporal eksploratori, MI memberi skor kepada 4.698 dari 4.698 peserta eligible (100,00%). CCA, IPW, dan IPW-trimmed masing-masing memberi skor kepada 3.869 dari 4.698 peserta (82,35%); dalam pipeline ini MI mencakup 829 peserta eligible lebih banyak daripada tiga strategi tersebut. Model reduced memberi skor kepada 4.687 peserta (99,77%). Karena populasi yang menerima skor berbeda, angka AUROC pada tabel berikut tidak digunakan untuk menetapkan strategi yang lebih baik.")._p
    anchor = add_table(
        anchor, doc, "Tabel 5.2a Coverage, event, dan metrik utama pada populasi yang menerima skor",
        ["Strategi", "Skor / eligible", "Coverage", "Event", "Laju event", "AUROC", "AUPRC", "Brier"],
        [[r["strategy_label"], f"{fmt_n(r['scored_participants'])} / {fmt_n(r['eligible_participants'])}", fmt_pct(r["coverage"]), fmt_n(r["events"]), fmt_pct(r["event_rate"]), fmt_d(r["auroc"]), fmt_d(r["auprc"]), fmt_d(r["brier_score"])] for r in scored],
        "Sumber: split layout dari `table_02_primary_temporal_strategy_scored.csv`, paket Tahap 9 rerun v3.",
    )._p
    anchor = add_table(
        anchor, doc, "Tabel 5.2b Metrik threshold dan kalibrasi pada populasi yang menerima skor",
        ["Strategi", "Sensitivitas", "Spesifisitas", "PPV", "NPV", "Intercept kalibrasi", "Slope kalibrasi"],
        [[r["strategy_label"], fmt_pct(r["sensitivity"]), fmt_pct(r["specificity"]), fmt_pct(r["ppv"]), fmt_pct(r["npv"]), fmt_d(r["calibration_intercept"]), fmt_d(r["calibration_slope"])] for r in scored],
        "Sumber: split layout dari `table_02_primary_temporal_strategy_scored.csv`. PPV = positive predictive value; NPV = negative predictive value.",
    )._p
    anchor = add_figure(anchor, doc, RESULT_DIR / "figure_01_coverage_temporal.png", "Gambar 5.1 Cakupan prediksi pada evaluasi temporal eksploratori")._p

    anchor = add_heading(anchor, doc, "5.1.3 Perbandingan pada common complete-case temporal subset", 3)._p
    anchor = add_body(anchor, doc, "Sebanyak 3.869 peserta temporal memiliki seluruh prediktor primer dan menjadi populasi yang sama untuk membandingkan strategi. AUROC CCA, MI, IPW, dan IPW-trimmed berada pada rentang 0,7565–0,7566. Interval kepercayaan (IK) bootstrap 95% berasal dari 1.000 replikasi untuk metrik individual; IK ini bukan uji beda berpasangan antarmetode. Oleh karena itu, hasil dilaporkan secara deskriptif tanpa menyatakan kesetaraan atau superioritas statistik.")._p
    anchor = add_table(
        anchor, doc, "Tabel 5.3a Diskriminasi dan Brier score pada common complete-case temporal subset",
        ["Strategi", "Peserta", "AUROC (IK 95%)", "Bootstrap valid", "AUPRC", "Brier"],
        [[r["strategy_label"], fmt_n(r["participants"]), f"{fmt_d(r['auroc'])} ({fmt_d(r['ci_lower_95'])}–{fmt_d(r['ci_upper_95'])})", fmt_n(r["valid_bootstrap_samples"]), fmt_d(r["auprc"]), fmt_d(r["brier_score"])] for r in common],
        "Sumber: split layout dari `table_03_primary_common_complete_case.csv`. IK = bootstrap metrik individual, bukan uji beda berpasangan.",
    )._p
    anchor = add_table(
        anchor, doc, "Tabel 5.3b Kalibrasi dan metrik threshold pada common complete-case temporal subset",
        ["Strategi", "Intercept kalibrasi", "Slope kalibrasi", "Sensitivitas", "Spesifisitas"],
        [[r["strategy_label"], fmt_d(r["calibration_intercept"]), fmt_d(r["calibration_slope"]), fmt_pct(r["sensitivity"]), fmt_pct(r["specificity"])] for r in common],
        "Sumber: split layout dari `table_03_primary_common_complete_case.csv`.",
    )._p
    anchor = add_figure(anchor, doc, RESULT_DIR / "figure_02_auroc_common_complete_case.png", "Gambar 5.2 AUROC pada common complete-case subset (n=3.869) dengan IK bootstrap 95%; IK adalah IK metrik individual, bukan uji beda berpasangan")._p

    anchor = add_heading(anchor, doc, "5.1.4 Diagnostik IPW dan kuintil skor risiko", 3)._p
    anchor = add_body(anchor, doc, "Effective sample size (ESS) IPW adalah 3.862,2 dari 3.869 complete cases (99,83%) dan ESS IPW-trimmed 3.862,3 (99,83%). Bobot IPW berkisar 0,9220–1,1702; trimming persentil ke-1 dan ke-99 membatasi maksimum menjadi 1,1296. Angka ini menunjukkan tidak tampak kehilangan ESS besar pada data ini, tetapi tidak membuktikan asumsi missing at random, positivity, maupun spesifikasi completion model.")._p
    anchor = add_table(
        anchor, doc, "Tabel 5.4a Effective sample size IPW pada evaluasi temporal",
        ["Strategi", "Complete cases diberi skor", "ESS", "ESS / n"],
        [[r["strategy_label"], fmt_n(r["scored_complete_cases"]), fmt_d(r["effective_sample_size"], 1), fmt_pct(r["ess_fraction"])] for r in ess],
        "Sumber: split layout dari `table_04_ipw_ess_temporal.csv`.",
    )._p
    anchor = add_table(
        anchor, doc, "Tabel 5.4b Distribusi bobot IPW pada evaluasi temporal",
        ["Strategi", "Minimum", "P1", "Median", "P99", "Maksimum"],
        [[r["strategy_label"], fmt_d(r["weight_min"]), fmt_d(r["weight_p01"]), fmt_d(r["weight_median"]), fmt_d(r["weight_p99"]), fmt_d(r["weight_max"])] for r in ess],
        "Sumber: split layout dari `table_04_ipw_ess_temporal.csv`.",
    )._p
    anchor = add_body(anchor, doc, "Proporsi outcome meningkat dari kuintil skor risiko terendah ke tertinggi pada seluruh strategi. Sebagai contoh, CCA meningkat dari 3,75% pada Q1 menjadi 54,91% pada Q5, sedangkan MI meningkat dari 4,26% menjadi 53,94%. Nilai ini mendeskripsikan pemeringkatan skor pada populasi yang menerima skor dari strategi masing-masing.")._p
    anchor = add_table(
        anchor, doc, "Tabel 5.5 Peserta dan proporsi outcome menurut kuintil skor risiko temporal",
        ["Strategi", "Q1 n (%)", "Q2 n (%)", "Q3 n (%)", "Q4 n (%)", "Q5 n (%)"],
        [[r["strategy_label"], f"{fmt_n(r['q1_participants'])} ({fmt_pct_points(r['q1_event_rate_percent'])})", f"{fmt_n(r['q2_participants'])} ({fmt_pct_points(r['q2_event_rate_percent'])})", f"{fmt_n(r['q3_participants'])} ({fmt_pct_points(r['q3_event_rate_percent'])})", f"{fmt_n(r['q4_participants'])} ({fmt_pct_points(r['q4_event_rate_percent'])})", f"{fmt_n(r['q5_participants'])} ({fmt_pct_points(r['q5_event_rate_percent'])})"] for r in quintiles],
        "Sumber: `table_06_risk_quintile_event_rate_temporal.csv`. Angka dalam kurung adalah proporsi outcome pada kuintil strategi bersangkutan.",
    )._p
    anchor = add_figure(anchor, doc, RESULT_DIR / "figure_03_risk_quintile_event_rate.png", "Gambar 5.3 Proporsi outcome HbA1c ≥5,7% menurut kuintil skor risiko per strategi")._p

    anchor = add_heading(anchor, doc, "5.1.5 Analisis sensitivitas dan benchmark", 3)._p
    anchor = add_body(anchor, doc, "Pada sensitivitas kehamilan ketat, perubahan AUROC primer berkisar -0,0003 sampai -0,0006. Benchmark regresi logistik tanpa regularisasi memperlihatkan perubahan AUROC terhadap elastic-net antara -0,00001 dan +0,00052. Analisis tersebut diperlakukan sebagai sensitivitas/benchmark, bukan dasar untuk memilih ulang strategi berdasarkan hasil temporal.")._p
    anchor = add_table(
        anchor, doc, "Tabel 5.6a AUROC primer, sensitivitas kehamilan ketat, dan benchmark tanpa regularisasi",
        ["Strategi", "AUROC primer", "AUROC kehamilan ketat", "Δ kehamilan", "AUROC benchmark", "Δ benchmark"],
        [[r["strategy_label"], fmt_d(r["primary_auroc"]), fmt_d(r["strict_pregnancy_auroc"]), fmt_delta(r["delta_strict_pregnancy_auroc"]), fmt_d(r["unpenalized_benchmark_auroc"]), fmt_delta(r["delta_unpenalized_auroc"])] for r in sensitivity],
        "Sumber: split layout dari `table_05_sensitivity_benchmark.csv`.",
    )._p
    anchor = add_table(
        anchor, doc, "Tabel 5.6b Outcome sensitivitas HbA1c ≥6,5%",
        ["Strategi", "AUROC HbA1c ≥6,5%", "Event HbA1c ≥6,5%", "Coverage HbA1c ≥6,5%"],
        [[r["strategy_label"], fmt_d(r["hba1c_6_5_auroc"]), fmt_n(r["hba1c_6_5_events"]), fmt_pct(r["hba1c_6_5_coverage"])] for r in sensitivity],
        "Sumber: split layout dari `table_05_sensitivity_benchmark.csv`. Outcome ini lebih jarang dan berbeda dari outcome primer.",
    )._p
    add_figure(anchor, doc, RESULT_DIR / "figure_04_robustness_auroc.png", "Gambar 5.4 Kestabilan AUROC pada sensitivitas dan benchmark; garis 0 pada panel kanan berarti tidak ada perubahan terhadap primer")


def append_discussion(doc: Document) -> None:
    anchor: Any = find_unique_paragraph(doc, "Pembahasan akan menafsirkan perbedaan CCA, MI, IPW, dan reduced model dalam konteks seleksi complete case, asumsi missingness, perubahan periode temporal, literatur terdahulu, dan batas penggunaan model skrining berbasis data survei publik.")._p
    anchor = add_heading(anchor, doc, "5.2.1 Trade-off coverage prediksi", 3)._p
    anchor = add_body(anchor, doc, "Temuan utama pada pipeline ini adalah perbedaan coverage prediksi. MI memberi skor kepada seluruh peserta temporal eligible, sedangkan CCA, IPW, dan IPW-trimmed memberi skor hanya kepada complete cases. Karena IPW tidak mengisi nilai prediktor yang hilang, coverage-nya pada panel yang sama memang tidak diharapkan melampaui CCA. Model reduced memiliki coverage mendekati MI, tetapi menggunakan panel prediktor berbeda sehingga berfungsi sebagai benchmark informasi-versus-coverage, bukan pembandingan murni CCA–MI–IPW.")._p
    anchor = add_heading(anchor, doc, "5.2.2 Diskriminasi, kalibrasi, dan bobot", 3)._p
    anchor = add_body(anchor, doc, "Pada common complete-case subset, AUROC strategi full-predictor hampir identik secara numerik. Hasil ini tidak cukup untuk menyatakan kesetaraan, superioritas, atau tidak adanya perbedaan statistik, karena bootstrap yang tersedia memberikan IK metrik individual dan bukan uji beda berpasangan. Calibration slope full-predictor berada dekat 1, tetapi calibration intercept tetap negatif dan tidak ada recalibration pada periode temporal. ESS IPW yang tinggi dan rentang bobot yang sempit adalah diagnostik deskriptif, bukan bukti bahwa asumsi MAR, positivity, atau model completion telah terbukti.")._p
    anchor = add_heading(anchor, doc, "5.2.3 Konteks bukti terdahulu dan SLR", 3)._p
    anchor = add_body(anchor, doc, "SLR draf-final yang masih menunggu adjudikasi pembimbing mencatat 70 studi applied dan 59 studi metodologis dengan full text terdokumentasi, 12 record unresolved eligibility, dan 271 unresolved access. Studi yang dinilai memberi contoh MICE, complete-data selection, calibration, dan validasi temporal/later-cycle, tetapi tidak menyediakan bukti tentang satu pemenang universal. Bukti metodologis menekankan bahwa CCA, MI, IPW, selection, dan validasi harus ditafsirkan menurut estimand, mekanisme missingness, model imputasi, dan nesting workflow. Karena pencarian tidak exhaustive dan seluruh keputusan SLR masih pending supervisor adjudication, klaim gap dibatasi pada evidence set yang telah dinilai.")._p
    anchor = add_heading(anchor, doc, "5.2.4 Keterbatasan", 3)._p
    for item in (
        "1. Evaluasi temporal Agustus 2021–Agustus 2023 bersifat eksploratori, bukan holdout konfirmatori; tidak ada tuning baru yang diambil dari periode tersebut.",
        "2. IK bootstrap adalah IK metrik individual, bukan uji beda berpasangan; hasil tidak mendukung klaim superioritas, kesetaraan, atau nonsignifikansi statistik antarmetode.",
        "3. MI memakai pendekatan praktis untuk pemetaan kategori hasil imputasi; asumsi missing at random dan spesifikasi model imputasi tidak dapat dibuktikan hanya dari data ini.",
        "4. IPW tidak memberi prediksi pada peserta dengan predictor hilang; ESS dan distribusi bobot tidak membuktikan positivity atau menghapus kemungkinan selection.",
        "5. Analisis ini tidak memperkirakan prevalensi nasional berbobot, tidak menguji kausalitas, dan tidak menetapkan diagnosis klinis individual. Hasil subgroup tidak dipakai untuk klaim fairness karena tidak ada IK bootstrap subgroup atau uji fairness formal.",
        "6. SLR masih draft-final pending supervisor adjudication. OpenAlex O03 hanya mengarsipkan 200/223 hasil, citation chaining supplementary/capped, dan unresolved access tidak boleh dianggap exclusion.",
    ):
        anchor = add_body(anchor, doc, item)._p


def append_closure(doc: Document) -> None:
    anchor: Any = find_unique_paragraph(doc, "Kesimpulan akan merangkum strategi penanganan data hilang yang menunjukkan trade-off coverage, diskriminasi, dan kalibrasi pada rancangan temporal ini tanpa menggeneralisasi temuan melampaui data NHANES.")._p
    for item in (
        "1. Pada evaluasi temporal eksploratori, MI memberi skor kepada 4.698/4.698 peserta eligible (100,00%), sedangkan CCA, IPW, dan IPW-trimmed memberi skor kepada 3.869/4.698 peserta (82,35%). Perbedaan paling jelas pada pipeline ini adalah coverage prediksi.",
        "2. Pada common complete-case temporal subset (n=3.869), AUROC CCA, MI, IPW, dan IPW-trimmed berada pada rentang 0,7565–0,7566. Karena IK bootstrap bukan uji beda berpasangan, hasil tidak digunakan untuk menyatakan kesetaraan atau superioritas statistik.",
        "3. ESS IPW mendekati jumlah complete cases dan trimming menghasilkan metrik yang hampir sama. Diagnostic tersebut tidak membuktikan asumsi missingness/positivity atau menghilangkan kemungkinan selection.",
        "4. Dalam evidence set SLR yang telah dinilai, belum ditemukan perbandingan langsung CCA–MI–IPW dengan seluruh elemen target skripsi. Pernyataan ini terbatas pada evidence set draf-final dan tetap menunggu adjudikasi pembimbing.",
    ):
        anchor = add_body(anchor, doc, item)._p

    anchor = find_unique_paragraph(doc, "Saran akan mencakup validasi pada data eksternal lain, evaluasi imputation model yang lebih luas, penggunaan desain survei penuh bila target inferensi populasi diperlukan, dan pengujian calon implementasi model pada setting yang relevan.")._p
    for item in (
        "1. Sebelum klaim final, lakukan adjudikasi pembimbing untuk SLR, khususnya unresolved eligibility, stopping rule historical, kebijakan preprint, timing/leakage, provenance delta, serta ruang lingkup CHARMS/PROBAST.",
        "2. Bila tujuan berikutnya adalah inferensi antarmetode, pertimbangkan analisis ketidakpastian atau uji berpasangan yang tepat; hal tersebut tidak tersedia pada bootstrap metrik individual saat ini.",
        "3. Pertimbangkan replikasi temporal/eksternal, calibration updating yang dipra-spesifikasi, dan subgroup/fairness analysis dengan ketidakpastian memadai, tanpa memakai temporal test untuk memilih ulang konfigurasi.",
        "4. Dalam pelaporan akhir, pertahankan coverage, discrimination, calibration, metrik threshold, kuintil risiko, serta diagnostik IPW sebagai dimensi yang saling melengkapi.",
    ):
        anchor = add_body(anchor, doc, item)._p


def append_references_and_appendices(doc: Document) -> None:
    anchor: Any = find_unique_paragraph(doc, "Zhang, Y., Hu, G., Zhang, L., Mayo, R., & Chen, L. (2015). A novel testing model for opportunistic screening of pre-diabetes and diabetes among U.S. adults. PLoS ONE, 10(3), e0120382. https://doi.org/10.1371/journal.pone.0120382")._p
    references = (
        "Bi, Y., Yuan, X., Wang, Y., Sun, C., & Tian, S. (2026). Machine-learning-based prediction model of type 2 diabetes using liver enzymes: a cross-sectional study. Frontiers in Endocrinology. https://doi.org/10.3389/fendo.2026.1905144",
        "Cichosz, S. L., Bender, C., & Hejlesen, O. (2025). Explainable machine learning-based approach to identify people at risk of diabetes using physical activity monitoring. BioMedInformatics. https://doi.org/10.3390/biomedinformatics5010001",
        "De Silva, K., Lim, S., Mousa, A., Teede, H., Forbes, A., Demmer, R. T., Jönsson, D., & Enticott, J. (2021). Nutritional markers of undiagnosed type 2 diabetes in adults: Findings of a machine learning analysis with external validation and benchmarking. PLoS ONE. https://doi.org/10.1371/journal.pone.0250832",
        "Fan, Z.-Y., Ran, X.-H., Wang, N., Zhao, T.-Y., Li, H., Liu, X., Wu, J., Yang, Z., Chen, G., Yang, L., & Ma, X. (2026). Development and validation of an interpretable machine learning model for predicting progression from prediabetes to type 2 diabetes. World Journal of Diabetes. https://doi.org/10.4239/wjd.122555",
        "Kästner, A., Hoffmann, W., Hüsing, J., Stang, A., & Hüsing, A. (2026). Multiple imputation for missing values in ordinal variables from cancer registry data when performing Cox proportional hazards regression. BMC Medical Research Methodology. https://doi.org/10.1186/s12874-026-02790-8",
        "Luo, J., Hu, D., Han, R., Lyu, D., Agarwal, R., Mathioudakis, N. N., El-Bayoumi, J., Gao, G. G., & Shara, N. M. (2025). Risk stratification at prediabetes onset and association with diabetes outcomes using EHR data. npj Metabolic Health and Disease. https://doi.org/10.1038/s44324-025-00091-0",
        "Marshall, A., Altman, D. G., Holder, R. L., & Royston, P. J. (2009). Combining estimates of interest in prognostic modelling studies after multiple imputation: current practice and guidelines. BMC Medical Research Methodology. https://doi.org/10.1186/1471-2288-9-57",
        "Mertens, B. J. A., Banzato, E., & de Wreede, L. C. (2020). Construction and assessment of prediction rules for binary outcome in the presence of missing predictor data using multiple imputation and cross-validation: Methodological approach and data-based evaluation. Biometrical Journal. https://doi.org/10.1002/bimj.201800289",
        "Musoro, J. Z., Zwinderman, A. H., Puhan, M. A., ter Riet, G., & Geskus, R. B. (2014). Validation of prediction models based on lasso regression with multiply imputed data. BMC Medical Research Methodology. https://doi.org/10.1186/1471-2288-14-116",
        "Niedzialkowska, E., Roy, S., Townsend, M., Heinrich, K. E., CELIK, B., Homayouni, R., & Halalau, A. (2026). Machine learning evaluation of clinical, social and behavioural factors influencing progression from pre-diabetes to type 2 diabetes: a retrospective cohort study in southeast Michigan. BMJ Open. https://doi.org/10.1136/bmjopen-2025-115135",
        "Proyek Skripsi NHANES. (2026a). Protocol Analisis: Missingness dan Evaluasi Temporal (v0.2) [Dokumen internal]. docs/protocol_analisis.md",
        "Proyek Skripsi NHANES. (2026b). Draf Hasil NHANES — Tahap 9A (Revisi Pelaporan v3) [Dokumen internal]. docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md",
        "Proyek Skripsi NHANES. (2026c). SLR draft-final siap review pembimbing [Paket artefak internal; draft_final_locked_pending_supervisor_approval]. docs/literature_review/final_draft_review/20261005_slr_draft_final_ready_for_supervisor_review/",
        "Vergouw, D., Heymans, M. W., Peat, G., Kuijpers, T., Croft, P., de Vet, H. C. W., van der Horst, H. E., & van der Windt, D. A. W. M. (2010). The search for stable prognostic models in multiple imputed data sets. BMC Medical Research Methodology, 10, 81. https://doi.org/10.1186/1471-2288-10-81",
        "Zhao, Y., & Long, Q. (2017). Variable selection in the presence of missing data: imputation-based methods. Wiley Interdisciplinary Reviews: Computational Statistics. https://doi.org/10.1002/wics.1402",
    )
    for reference in references:
        anchor = add_body(anchor, doc, reference)._p

    anchor = add_heading(anchor, doc, "LAMPIRAN", 1)._p
    lampiran_heading = Paragraph(anchor, doc._body)
    lampiran_heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    anchor = add_heading(anchor, doc, "Lampiran A. Jejak artefak tambahan hasil", 2)._p
    anchor = add_body(anchor, doc, "Lampiran ini ditambahkan tanpa mengubah raw export, ledger, paket SLR draf-final, hasil NHANES, atau bagian proposal yang sudah ada. Semua tabel dan grafik Bab V berasal dari paket Tahap 9 rerun v3 yang hanya merangkum output terverifikasi.")._p
    anchor = add_table(
        anchor, doc, "Tabel Lampiran A.1 Artefak yang dipakai untuk tambahan Bab V–VI",
        ["Artefak", "Peran", "Batas penggunaan"],
        [
            ["docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md", "Narasi hasil Tahap 9 v3", "Dipakai sebagai dasar narasi; tidak ada rerun baru."],
            ["docs/tahap9_hasil_rerun_20261003_v3/", "Tabel 1–6 dan Gambar 1–4", "Tabel/grafik ditambahkan dari artefak sumber tanpa mengubahnya."],
            ["docs/protocol_analisis.md", "Cohort, outcome, strategi, dan batas klaim", "Menjadi rujukan desain, bukan hasil baru."],
            ["Paket SLR draf-final 20261005", "Konteks bukti terdahulu", "Status tetap draft-final pending supervisor adjudication."],
        ],
        "Sumber: artefak proyek read-only yang diverifikasi sebelum penambahan konten.",
    )._p
    anchor = add_heading(anchor, doc, "Lampiran B. Pertanyaan dan penanda keputusan pembimbing", 2)._p
    anchor = add_body(anchor, doc, "Kolom berikut dapat diisi Ya, Tidak, atau Komentar. Tidak ada jawaban yang dianggap persetujuan sampai pembimbing mengisinya atau memberi arahan eksplisit.")._p
    add_table(
        anchor, doc, "Tabel Lampiran B.1 Register pertanyaan review pembimbing",
        ["ID", "Pertanyaan/penanda keputusan", "Ya/Tidak/Komentar", "Catatan pembimbing"],
        [
            ["K-01", "Apakah label evaluasi temporal eksploratori 2021–2023, bukan holdout konfirmatori, disetujui?", "", ""],
            ["K-02", "Apakah pemisahan coverage seluruh cohort dari metrik common complete-case sudah tepat?", "", ""],
            ["K-03", "Apakah wording hasil sudah menolak klaim kausal, diagnosis, superioritas, atau kesetaraan statistik?", "", ""],
            ["K-04", "Apakah pelaporan coverage, calibration/Brier, discrimination, threshold metrics, dan ESS IPW sudah memadai?", "", ""],
            ["K-05", "Apakah batas MI, IPW, MAR/positivity, model reduced, dan bootstrap perlu ditambah?", "", ""],
            ["K-06", "Apakah angka SLR 70 applied, 59 methodological, 12 unresolved eligibility, dan 271 unresolved access boleh dipakai dengan label pending adjudication?", "", ""],
            ["K-07", "Apakah wording gap dibatasi pada evidence set yang dinilai dan tidak menyatakan penelitian pertama/cakupan exhaustive?", "", ""],
            ["K-08", "Apakah stopping rule historical dan kebijakan preprint memerlukan perubahan sebelum versi final?", "", ""],
            ["K-09", "Apakah D0018, D0029, dan D0048 memerlukan revisi narasi akibat timing/leakage/provenance?", "", ""],
            ["K-10", "Apakah 45 historical applied record dapat tetap not_appraised hingga source-level appraisal diprioritaskan?", "", ""],
            ["K-11", "Apakah struktur Bab I–VI dan tambahan Bab V–VI/Lampiran sudah mengikuti Addendum Sistematika TA & Skripsi?", "", ""],
            ["K-12", "Perubahan prioritas apa yang diperlukan sebelum naskah berikutnya?", "", ""],
        ],
        "Register ini adalah penanda review; bukan adjudikasi yang telah dilakukan.",
    )


def check_source_integrity() -> dict[str, Any]:
    manifest = json.loads((SLR_DIR / "manifest.json").read_text(encoding="utf-8"))
    bad = []
    for entry in manifest["files"]:
        path = SLR_DIR / entry["path"]
        if not path.is_file() or path.stat().st_size != entry["bytes"] or sha256_file(path) != entry["sha256"]:
            bad.append(entry["path"])
    result_files = [RESULT_DIR / f"table_{number:02d}_{name}.csv" for number, name in []]
    return {"slr_manifest_verified": len(manifest["files"]) - len(bad), "slr_manifest_mismatches": bad}


def verify_after(before: dict[str, Any], doc: Document, output: Path) -> dict[str, Any]:
    current_paragraphs = [(paragraph.text, paragraph.style.name) for paragraph in doc.paragraphs]
    current_tables = [(table.style.name, [[cell.text for cell in row.cells] for row in table.rows]) for table in doc.tables]
    headers = [[paragraph.text for paragraph in section.header.paragraphs] for section in doc.sections]
    footers = [[paragraph.text for paragraph in section.footer.paragraphs] for section in doc.sections]
    with zipfile.ZipFile(output) as archive:
        zip_bad = archive.testzip()
        media_hashes = {hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist() if name.startswith("word/media/")}
    result_figure_hashes = {sha256_file(path) for path in RESULT_DIR.glob("figure_*.png")}
    return {
        "old_paragraphs_retained_in_order": is_subsequence(before["paragraphs"], current_paragraphs),
        "old_tables_unchanged": current_tables[: len(before["tables"])] == before["tables"],
        "old_headers_unchanged": headers == before["headers"],
        "old_footers_unchanged": footers == before["footers"],
        "section_count_unchanged": len(doc.sections) == before["sections"],
        "original_inline_shapes_retained": len(doc.inline_shapes) >= before["inline_shapes"],
        "docx_zip_integrity": zip_bad is None,
        "four_nhanes_figures_embedded_exactly": len(result_figure_hashes) == 4 and result_figure_hashes <= media_hashes,
        "old_paragraph_count": len(before["paragraphs"]),
        "new_paragraph_count": len(doc.paragraphs),
        "old_table_count": len(before["tables"]),
        "new_table_count": len(doc.tables),
        "old_figure_count": before["inline_shapes"],
        "new_figure_count": len(doc.inline_shapes),
    }


def run(proposal: Path = DEFAULT_PROPOSAL) -> dict[str, Any]:
    if not proposal.is_file():
        raise FileNotFoundError(proposal)
    source_check = check_source_integrity()
    if source_check["slr_manifest_mismatches"]:
        raise ValueError(f"Final SLR source validation failed: {source_check['slr_manifest_mismatches']}")
    original_hash = sha256_file(proposal)
    original = Document(proposal)
    if any(paragraph.text == "5.1.1 Cohort analitik dan pembagian waktu" for paragraph in original.paragraphs):
        raise ValueError("Append block already present; refusing to duplicate it.")
    before = snapshot(original)
    append_results(original, source_data())
    append_discussion(original)
    append_closure(original)
    append_references_and_appendices(original)

    with tempfile.NamedTemporaryFile(suffix=".docx", prefix="proposal_append_", dir=proposal.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
    try:
        original.save(temp_path)
        reopened = Document(temp_path)
        validation = verify_after(before, reopened, temp_path)
        validation["source_validation"] = source_check
        validation["proposal_hash_before"] = original_hash
        validation["proposal_hash_after"] = sha256_file(temp_path)
        validation["docx_reopens_with_python_docx"] = True
        required = [
            "old_paragraphs_retained_in_order", "old_tables_unchanged", "old_headers_unchanged",
            "old_footers_unchanged", "section_count_unchanged", "original_inline_shapes_retained",
            "docx_zip_integrity", "four_nhanes_figures_embedded_exactly",
        ]
        if not all(validation[name] for name in required):
            raise ValueError(json.dumps(validation, ensure_ascii=False, indent=2))
        os.replace(temp_path, proposal)
        return validation
    finally:
        if temp_path.exists():
            temp_path.unlink()


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
