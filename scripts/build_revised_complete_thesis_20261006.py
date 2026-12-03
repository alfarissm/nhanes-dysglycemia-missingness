#!/usr/bin/env python3
"""Create a new complete thesis-review draft while preserving the Word template.

The source proposal DOCX is opened read-only and copied to a dated derived
output. Text is revised in place and, when explicitly requested, the derived
append-era result/appendix tables are normalized for readable widths and the
legacy template header treatment. Page layout, styles, section properties,
headers, footers, captions, figures, and source artifacts remain preserved.
No NHANES/SLR source artifact is edited.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Twips


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
RUN_ID = "draf_skripsi_lengkap_siap_review_pembimbing_20261006"
BUILD_DATE = "6 Oktober 2026"
OUTPUT = DOCS / RUN_ID
MARKDOWN_NAME = f"{RUN_ID}.md"
DOCX_NAME = f"{RUN_ID}.docx"
AUDIT_NAME = "audit_revisi_naskah.md"
CHANGELOG_NAME = "change_log_revisi_skripsi.md"
FORMAT_CHECK_NAME = "format_preservation_check.md"
VALIDATION_NAME = "laporan_validasi_akhir.md"
VALIDATION_JSON_NAME = "validation_report.json"
INPUT_VALIDATION_NAME = "input_validation_report.json"
MANIFEST_NAME = "manifest.json"

SOURCE_PROPOSAL = ROOT.parent / "proposal_Skripsi_Muhamad Al Fariz_NHANES_Missingness.docx"
PREVIOUS_DRAFT_DIR = DOCS / "draf_skripsi_review_pembimbing_20261005"
PREVIOUS_MARKDOWN = PREVIOUS_DRAFT_DIR / "draf_skripsi_lengkap_review_pembimbing_20261005.md"
PREVIOUS_DOCX = PREVIOUS_DRAFT_DIR / "draf_skripsi_lengkap_review_pembimbing_20261005.docx"
RESULT_NARRATIVE = DOCS / "draft_hasil_tahap9_nhanes_rerun_20261003_v3.md"
RESULT_DIR = DOCS / "tahap9_hasil_rerun_20261003_v3"
RESULT_MANIFEST = RESULT_DIR / "report_manifest.json"
PROTOCOL = DOCS / "protocol_analisis.md"
SLR_DIR = DOCS / "literature_review" / "final_draft_review" / "20261005_slr_draft_final_ready_for_supervisor_review"
SLR_MANIFEST = SLR_DIR / "manifest.json"
SUPERVISOR_DIR = DOCS / "literature_review" / "supervisor_review_packet_20261005"
SUPERVISOR_MANIFEST = SUPERVISOR_DIR / "manifest.json"
CORE_PAPERS = SUPERVISOR_DIR / "paper_rujukan_inti_untuk_pembimbing.md"

TITLE = (
    "PERBANDINGAN COMPLETE-CASE ANALYSIS, MULTIPLE IMPUTATION, DAN "
    "INVERSE-PROBABILITY WEIGHTING TERHADAP KINERJA TEMPORAL MODEL "
    "SKRINING DISGLIKEMIA BERBASIS HbA1c PADA NHANES"
)
SLR_STATUS = "draft_final_locked_pending_supervisor_approval"
DOCUMENT_STATUS = "DRAF SKRIPSI LENGKAP — SIAP REVIEW PEMBIMBING (BELUM FINAL)"

# The first eight tables belong to the original proposal template. Tables 9–20
# were created in the append-only phase and use inconsistent narrow cell widths
# and a blue header. The user explicitly requested a readable, template-matched
# presentation, so only these derived tables are reformatted in new outputs.
TABLE_CONTENT_WIDTH_TWIPS = 7938  # 14 cm; matches the legacy template tables.
TABLE_HEADER_FILL = "E7E6E6"  # Legacy template header gray.
TABLE_FORMAT_SPECS: dict[int, dict[str, Any]] = {
    # table_number: widths in proportional units (or exact twips where useful);
    # body-column alignments; font size selected so long headers wrap only at
    # word boundaries.
    9: {"units": [320, 240, 260, 260, 320], "body": ["left", "center", "center", "center", "center"], "font_size": 9},
    10: {"units": [1150, 1310, 935, 680, 963, 947, 947, 1006], "body": ["left", "center", "center", "center", "center", "center", "center", "center"], "font_size": 8.5},
    11: {"units": [1050, 1150, 1150, 950, 950, 1344, 1344], "body": ["left", "center", "center", "center", "center", "center", "center"], "font_size": 8.5},
    12: {"units": [1150, 907, 2251, 1304, 1134, 1192], "body": ["left", "center", "center", "center", "center", "center"], "font_size": 8.5},
    13: {"units": [210, 300, 270, 310, 310], "body": ["left", "center", "center", "center", "center"], "font_size": 9},
    14: {"units": [250, 500, 300, 350], "body": ["left", "center", "center", "center"], "font_size": 9},
    15: {"units": [230, 234, 234, 234, 234, 234], "body": ["left", "center", "center", "center", "center", "center"], "font_size": 9},
    16: {"units": [230, 234, 234, 234, 234, 234], "body": ["left", "center", "center", "center", "center", "center"], "font_size": 8.5},
    17: {"units": [200, 190, 340, 170, 310, 190], "body": ["left", "center", "center", "center", "center", "center"], "font_size": 8.5},
    18: {"units": [200, 400, 370, 430], "body": ["left", "center", "center", "center"], "font_size": 8.5},
    19: {"units": [430, 350, 620], "body": ["left", "left", "left"], "font_size": 9},
    20: {"units": [120, 600, 300, 380], "body": ["center", "left", "center", "left"], "font_size": 9},
}


def configure_run_id(run_id: str) -> Path:
    """Set the derived package identity without changing any source artifact."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("run_id may contain only letters, numbers, underscores, and hyphens")
    global RUN_ID, OUTPUT, MARKDOWN_NAME, DOCX_NAME
    RUN_ID = run_id
    OUTPUT = DOCS / RUN_ID
    MARKDOWN_NAME = f"{RUN_ID}.md"
    DOCX_NAME = f"{RUN_ID}.docx"
    return OUTPUT


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def fmt_int(value: str | int | float) -> str:
    return f"{int(round(float(value))):,}".replace(",", ".")


def fmt_decimal(value: str | int | float, digits: int = 4) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",")


def fmt_percent(value: str | int | float, digits: int = 2) -> str:
    return f"{float(value) * 100:.{digits}f}".replace(".", ",") + "%"


def fmt_percent_points(value: str | int | float, digits: int = 2) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",") + "%"


def fmt_delta(value: str | int | float, digits: int = 5) -> str:
    return f"{float(value):+.{digits}f}".replace(".", ",")


def table_widths_twips(table_number: int) -> list[int]:
    """Return exact full-width column sizes for one user-authorised table."""
    units = TABLE_FORMAT_SPECS[table_number]["units"]
    total_units = sum(units)
    widths = [TABLE_CONTENT_WIDTH_TWIPS * unit // total_units for unit in units]
    widths[-1] += TABLE_CONTENT_WIDTH_TWIPS - sum(widths)
    return widths


def get_or_add_child(parent, tag: str):
    child = parent.find(qn(tag))
    if child is None:
        child = OxmlElement(tag)
        parent.append(child)
    return child


def set_cell_shading(cell, fill: str | None) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for shading in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(shading)
    if fill is not None:
        shading = OxmlElement("w:shd")
        shading.set(qn("w:val"), "clear")
        shading.set(qn("w:color"), "auto")
        shading.set(qn("w:fill"), fill)
        tc_pr.append(shading)


def set_cell_margins(cell, top: int = 30, start: int = 60, bottom: int = 30, end: int = 60) -> None:
    """Set compact, readable cell margins in twips."""
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = get_or_add_child(tc_pr, "w:tcMar")
    for side, width in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        element = get_or_add_child(margins, f"w:{side}")
        element.set(qn("w:w"), str(width))
        element.set(qn("w:type"), "dxa")


def set_table_borders(table, size: int = 4, color: str = "000000") -> None:
    tbl_pr = table._tbl.tblPr
    borders = get_or_add_child(tbl_pr, "w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = get_or_add_child(borders, f"w:{edge}")
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), str(size))
        border.set(qn("w:space"), "0")
        border.set(qn("w:color"), color)


def set_table_width_and_columns(table, widths_twips: list[int]) -> None:
    """Synchronise table grid and every cell width so Word cannot compress it."""
    if len(table.columns) != len(widths_twips):
        raise ValueError(
            f"Table has {len(table.columns)} columns but received {len(widths_twips)} display widths"
        )
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl_pr = table._tbl.tblPr
    table_width = get_or_add_child(tbl_pr, "w:tblW")
    table_width.set(qn("w:w"), str(sum(widths_twips)))
    table_width.set(qn("w:type"), "dxa")
    layout = get_or_add_child(tbl_pr, "w:tblLayout")
    layout.set(qn("w:type"), "fixed")

    grid_columns = list(table._tbl.tblGrid.gridCol_lst)
    if len(grid_columns) != len(widths_twips):
        raise ValueError(
            f"Table grid has {len(grid_columns)} columns but received {len(widths_twips)} display widths"
        )
    for grid_column, width in zip(grid_columns, widths_twips):
        grid_column.w = Twips(width)

    for row in table.rows:
        for column_index, cell in enumerate(row.cells):
            width = widths_twips[column_index]
            cell.width = Twips(width)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_width = get_or_add_child(tc_pr, "w:tcW")
            tc_width.set(qn("w:w"), str(width))
            tc_width.set(qn("w:type"), "dxa")


def format_table_cell_text(cell, alignment, font_size: float, bold: bool) -> None:
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    for paragraph in cell.paragraphs:
        paragraph.alignment = alignment
        paragraph_format = paragraph.paragraph_format
        # The append-era table paragraphs inherited a 35.45 pt first-line
        # indent. In narrow numeric columns that left barely any printable
        # area and caused mid-word wrapping (for example, "Interce / pt").
        # Tables in the original proposal have no paragraph indentation.
        paragraph_format.left_indent = Pt(0)
        paragraph_format.right_indent = Pt(0)
        paragraph_format.first_line_indent = Pt(0)
        paragraph_format.space_before = Pt(0)
        paragraph_format.space_after = Pt(0)
        paragraph_format.line_spacing = 1.0
        for run in paragraph.runs:
            run.bold = bold
            run.font.size = Pt(font_size)


def format_derived_tables(document: Document) -> None:
    """Apply a consistent, readable display format to derived result/appendix tables."""
    alignment_by_name = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
    }
    for table_number, spec in TABLE_FORMAT_SPECS.items():
        table = document.tables[table_number - 1]
        widths = table_widths_twips(table_number)
        if len(table.rows) < 1 or len(table.columns) != len(spec["body"]):
            raise ValueError(f"Unexpected geometry for formatted table {table_number}")

        set_table_width_and_columns(table, widths)
        set_table_borders(table)
        for row_index, row in enumerate(table.rows):
            for column_index, cell in enumerate(row.cells):
                is_header = row_index == 0
                set_cell_shading(cell, TABLE_HEADER_FILL if is_header else None)
                set_cell_margins(cell)
                format_table_cell_text(
                    cell,
                    WD_ALIGN_PARAGRAPH.CENTER if is_header else alignment_by_name[spec["body"][column_index]],
                    spec["font_size"],
                    is_header,
                )


def cell_fill(cell) -> str | None:
    tc_pr = cell._tc.tcPr
    if tc_pr is None:
        return None
    shading = tc_pr.find(qn("w:shd"))
    return shading.get(qn("w:fill")) if shading is not None else None


def cell_width_twips(cell) -> int | None:
    tc_pr = cell._tc.tcPr
    if tc_pr is None:
        return None
    tc_width = tc_pr.find(qn("w:tcW"))
    if tc_width is None or tc_width.get(qn("w:type")) != "dxa":
        return None
    try:
        return int(tc_width.get(qn("w:w")))
    except (TypeError, ValueError):
        return None


def derived_table_format_checks(document: Document) -> dict[str, bool]:
    """Validate the user-authorised readability normalization deterministically."""
    alignment_by_name = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
    }
    width_checks = []
    header_checks = []
    body_checks = []
    for table_number, spec in TABLE_FORMAT_SPECS.items():
        table = document.tables[table_number - 1]
        expected_widths = table_widths_twips(table_number)
        table_width = table._tbl.tblPr.find(qn("w:tblW"))
        table_layout = table._tbl.tblPr.find(qn("w:tblLayout"))
        grid_widths = [grid_column.w.twips for grid_column in table._tbl.tblGrid.gridCol_lst]
        width_checks.append(
            len(table.columns) == len(expected_widths)
            and table.autofit is False
            and table_width is not None
            and table_width.get(qn("w:type")) == "dxa"
            and table_width.get(qn("w:w")) == str(TABLE_CONTENT_WIDTH_TWIPS)
            and table_layout is not None
            and table_layout.get(qn("w:type")) == "fixed"
            and grid_widths == expected_widths
            and all(
                [cell_width_twips(cell) for cell in row.cells] == expected_widths
                for row in table.rows
            )
        )
        header_checks.append(
            all(
                cell_fill(cell) == TABLE_HEADER_FILL
                and all(paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER for paragraph in cell.paragraphs)
                and all(
                    paragraph.paragraph_format.left_indent == Pt(0)
                    and paragraph.paragraph_format.right_indent == Pt(0)
                    and paragraph.paragraph_format.first_line_indent == Pt(0)
                    for paragraph in cell.paragraphs
                )
                and all(
                    run.bold is True and run.font.size is not None and abs(run.font.size.pt - spec["font_size"]) < 0.01
                    for paragraph in cell.paragraphs
                    for run in paragraph.runs
                )
                for cell in table.rows[0].cells
            )
        )
        body_checks.append(
            all(
                cell_fill(cell) is None
                and all(
                    paragraph.alignment == alignment_by_name[spec["body"][column_index]]
                    and paragraph.paragraph_format.left_indent == Pt(0)
                    and paragraph.paragraph_format.right_indent == Pt(0)
                    and paragraph.paragraph_format.first_line_indent == Pt(0)
                    for paragraph in cell.paragraphs
                )
                and all(
                    run.bold is False and run.font.size is not None and abs(run.font.size.pt - spec["font_size"]) < 0.01
                    for paragraph in cell.paragraphs
                    for run in paragraph.runs
                )
                for row in table.rows[1:]
                for column_index, cell in enumerate(row.cells)
            )
        )
    return {
        "formatted_tables_full_width_fixed_layout": all(width_checks),
        "formatted_tables_use_template_gray_headers": all(header_checks),
        "formatted_tables_have_consistent_text_alignment_and_size": all(body_checks),
    }


def md_escape(value: str) -> str:
    return clean_text(value).replace("|", "\\|")


def markdown_table(headers: list[str], rows: Iterable[Iterable[str]]) -> str:
    prepared = [list(row) for row in rows]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---:" if index else "---" for index in range(len(headers))) + " |",
    ]
    lines.extend("| " + " | ".join(md_escape(value) for value in row) + " |" for row in prepared)
    return "\n".join(lines)


# The citation key is kept separate from the rendered bibliography so the
# validation can prove that every cited source has a real reference entry.
REFERENCES: list[dict[str, str]] = [
    {
        "key": "ada2024",
        "token": "American Diabetes Association Professional Practice Committee, 2024",
        "full": "American Diabetes Association Professional Practice Committee. (2024). 2. Diagnosis and classification of diabetes: Standards of care in diabetes—2024. Diabetes Care, 47(Suppl. 1), S20–S42. https://doi.org/10.2337/dc24-S002",
        "kind": "source_template",
    },
    {
        "key": "akinbami2022",
        "token": "Akinbami et al., 2022",
        "full": "Akinbami, L. J., Chen, T. C., Davy, O., Ogden, C. L., Fink, S., Clark, J., Riddles, M. K., & Mohadjer, L. K. (2022). National Health and Nutrition Examination Survey, 2017–March 2020 prepandemic file: Sample design, estimation, and analytic guidelines. National Center for Health Statistics. https://doi.org/10.15620/cdc:115434",
        "kind": "source_template",
    },
    {
        "key": "bi2026",
        "token": "Bi et al., 2026",
        "full": "Bi, Y., Yuan, X., Wang, Y., Sun, C., & Tian, S. (2026). Machine-learning-based prediction model of type 2 diabetes using liver enzymes: a cross-sectional study. Frontiers in Endocrinology. https://doi.org/10.3389/fendo.2026.1905144",
        "kind": "core_included",
    },
    {
        "key": "cichosz2025",
        "token": "Cichosz et al., 2025",
        "full": "Cichosz, S. L., Bender, C., & Hejlesen, O. (2025). Explainable machine learning-based approach to identify people at risk of diabetes using physical activity monitoring. BioMedInformatics. https://doi.org/10.3390/biomedinformatics5010001",
        "kind": "core_included",
    },
    {
        "key": "desilva2021",
        "token": "De Silva et al., 2021",
        "full": "De Silva, K., Lim, S., Mousa, A., Teede, H., Forbes, A., Demmer, R. T., Jönsson, D., & Enticott, J. (2021). Nutritional markers of undiagnosed type 2 diabetes in adults: Findings of a machine learning analysis with external validation and benchmarking. PLoS ONE. https://doi.org/10.1371/journal.pone.0250832",
        "kind": "core_included",
    },
    {
        "key": "fan2026",
        "token": "Fan et al., 2026",
        "full": "Fan, Z.-Y., Ran, X.-H., Wang, N., Zhao, T.-Y., Li, H., Liu, X., Wu, J., Yang, Z., Chen, G., Yang, L., & Ma, X. (2026). Development and validation of an interpretable machine learning model for predicting progression from prediabetes to type 2 diabetes. World Journal of Diabetes. https://doi.org/10.4239/wjd.122555",
        "kind": "core_included",
    },
    {
        "key": "kastner2026",
        "token": "Kästner et al., 2026",
        "full": "Kästner, A., Hoffmann, W., Hüsing, J., Stang, A., & Hüsing, A. (2026). Multiple imputation for missing values in ordinal variables from cancer registry data when performing Cox proportional hazards regression. BMC Medical Research Methodology. https://doi.org/10.1186/s12874-026-02790-8",
        "kind": "core_included",
    },
    {
        "key": "luo2025",
        "token": "Luo et al., 2025",
        "full": "Luo, J., Hu, D., Han, R., Lyu, D., Agarwal, R., Mathioudakis, N. N., El-Bayoumi, J., Gao, G. G., & Shara, N. M. (2025). Risk stratification at prediabetes onset and association with diabetes outcomes using EHR data. npj Metabolic Health and Disease. https://doi.org/10.1038/s44324-025-00091-0",
        "kind": "core_included",
    },
    {
        "key": "marshall2009",
        "token": "Marshall et al., 2009",
        "full": "Marshall, A., Altman, D. G., Holder, R. L., & Royston, P. J. (2009). Combining estimates of interest in prognostic modelling studies after multiple imputation: current practice and guidelines. BMC Medical Research Methodology. https://doi.org/10.1186/1471-2288-9-57",
        "kind": "core_included",
    },
    {
        "key": "mertens2020",
        "token": "Mertens et al., 2020",
        "full": "Mertens, B. J. A., Banzato, E., & de Wreede, L. C. (2020). Construction and assessment of prediction rules for binary outcome in the presence of missing predictor data using multiple imputation and cross-validation: Methodological approach and data-based evaluation. Biometrical Journal. https://doi.org/10.1002/bimj.201800289",
        "kind": "core_included",
    },
    {
        "key": "musoro2014",
        "token": "Musoro et al., 2014",
        "full": "Musoro, J. Z., Zwinderman, A. H., Puhan, M. A., ter Riet, G., & Geskus, R. B. (2014). Validation of prediction models based on lasso regression with multiply imputed data. BMC Medical Research Methodology. https://doi.org/10.1186/1471-2288-14-116",
        "kind": "core_included",
    },
    {
        "key": "niedzialkowska2026",
        "token": "Niedzialkowska et al., 2026",
        "full": "Niedzialkowska, E., Roy, S., Townsend, M., Heinrich, K. E., CELIK, B., Homayouni, R., & Halalau, A. (2026). Machine learning evaluation of clinical, social and behavioural factors influencing progression from pre-diabetes to type 2 diabetes: a retrospective cohort study in southeast Michigan. BMJ Open. https://doi.org/10.1136/bmjopen-2025-115135",
        "kind": "core_included",
    },
    {
        "key": "nchs2021",
        "token": "NCHS, 2021",
        "full": "National Center for Health Statistics. (2021). 2017–March 2020 data documentation, codebook, and frequencies: Glycohemoglobin (P_GHB). https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_GHB.htm",
        "kind": "source_template",
    },
    {
        "key": "nchs2024a",
        "token": "NCHS, 2024a",
        "full": "National Center for Health Statistics. (2024a). Brief overview of sample design, nonresponse bias assessment, and analytic guidelines for NHANES August 2021–August 2023. https://wwwn.cdc.gov/nchs/nhanes/continuousnhanes/overviewbrief.aspx?Cycle=2021-2023",
        "kind": "source_template",
    },
    {
        "key": "nchs2024b",
        "token": "NCHS, 2024b",
        "full": "National Center for Health Statistics. (2024b). August 2021–August 2023 data documentation, codebook, and frequencies: Glycohemoglobin (GHB_L). https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/GHB_L.htm",
        "kind": "source_template",
    },
    {
        "key": "protocol2026",
        "token": "Proyek Skripsi NHANES, 2026a",
        "full": "Proyek Skripsi NHANES. (2026a). Protocol Analisis: Missingness dan Evaluasi Temporal (v0.2) [Dokumen internal]. docs/protocol_analisis.md",
        "kind": "project_artifact",
    },
    {
        "key": "hasil2026",
        "token": "Proyek Skripsi NHANES, 2026b",
        "full": "Proyek Skripsi NHANES. (2026b). Draf Hasil NHANES — Tahap 9A (Revisi Pelaporan v3) [Dokumen internal]. docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md",
        "kind": "project_artifact",
    },
    {
        "key": "tahap9v3",
        "token": "Proyek Skripsi NHANES, 2026c",
        "full": "Proyek Skripsi NHANES. (2026c). Tabel dan Grafik Hasil NHANES — Tahap 9B (Revisi Pelaporan v3) [Paket artefak internal]. docs/tahap9_hasil_rerun_20261003_v3/",
        "kind": "project_artifact",
    },
    {
        "key": "slr2026",
        "token": "Proyek Skripsi NHANES, 2026d",
        "full": "Proyek Skripsi NHANES. (2026d). SLR draft-final siap review pembimbing [Paket artefak internal; status draft_final_locked_pending_supervisor_approval]. docs/literature_review/final_draft_review/20261005_slr_draft_final_ready_for_supervisor_review/",
        "kind": "project_artifact",
    },
    {
        "key": "packet2026",
        "token": "Proyek Skripsi NHANES, 2026e",
        "full": "Proyek Skripsi NHANES. (2026e). Paket ringkas review pembimbing — SLR [Paket artefak internal]. docs/literature_review/supervisor_review_packet_20261005/",
        "kind": "project_artifact",
    },
    {
        "key": "vergouw2010",
        "token": "Vergouw et al., 2010",
        "full": "Vergouw, D., Heymans, M. W., Peat, G., Kuijpers, T., Croft, P., de Vet, H. C. W., van der Horst, H. E., & van der Windt, D. A. W. M. (2010). The search for stable prognostic models in multiple imputed data sets. BMC Medical Research Methodology, 10, 81. https://doi.org/10.1186/1471-2288-10-81",
        "kind": "core_included",
    },
    {
        "key": "zhao2017",
        "token": "Zhao & Long, 2017",
        "full": "Zhao, Y., & Long, Q. (2017). Variable selection in the presence of missing data: imputation-based methods. Wiley Interdisciplinary Reviews: Computational Statistics. https://doi.org/10.1002/wics.1402",
        "kind": "core_included",
    },
]
REFERENCE_BY_KEY = {entry["key"]: entry for entry in REFERENCES}


def ref(key: str) -> str:
    return REFERENCE_BY_KEY[key]["token"]


def build_method_tables() -> dict[int, list[list[str]]]:
    """Text-only replacements for the eight legacy proposal tables."""
    return {
        1: [
            ["Aspek", "Kesenjangan/temuan pada evidence set", "Implikasi untuk skripsi"],
            ["Eligibility dan coverage", "Pembatasan complete record/complete monitor dapat mengubah siapa yang menerima skor.", "Coverage dilaporkan pada seluruh peserta temporal eligible."],
            ["CCA", "CCA tetap dipakai dalam studi metodologis dan applied, tetapi bergantung pada konteks missingness dan estimand.", "CCA menjadi pembanding transparan, bukan asumsi bahwa ia otomatis bias atau buruk."],
            ["MI", "MICE/imputasi dipakai secara heterogen; kompatibilitas model dan nesting validasi tetap penting.", "MI memakai 20 imputasi outcome-blind dan prediksi dirata-ratakan."],
            ["IPW", "IPW memerlukan model completion serta diagnostik bobot; bukti head-to-head pada pertanyaan skripsi terbatas.", "IPW, trimming, ESS, dan coverage dilaporkan berdampingan dengan CCA/MI."],
            ["Validasi dan klaim", "Temporal validation, calibration, dan coverage tidak konsisten pada studi applied.", "Evaluasi 2021–2023 diperlakukan eksploratori; tidak ada klaim pemenang universal."],
        ],
        2: [
            ["No.", "Studi included/terverifikasi", "Fokus missingness/validasi", "Relevansi dan batas untuk skripsi"],
            ["1", "De Silva et al. (2021) [M00659]", "NHANES; MICE; development dan validasi later-cycle.", "Contoh NHANES/HbA1c dan MICE; bukan perbandingan langsung CCA–MI–IPW."],
            ["2", "Bi et al. (2026) [M01313]", "NHANES; MICE; AUC, Brier, kalibrasi, dan validasi lintas-cohort.", "Mendukung pelaporan kalibrasi/Brier bersama diskriminasi; tidak menetapkan MI selalu unggul."],
            ["3", "Cichosz et al. (2025) [M00657]", "NHANES; complete-monitor/HbA1c eligibility.", "Menunjukkan selection akibat kelengkapan data dan perlunya coverage."],
            ["4", "Luo et al. (2025) [D0048]", "EHR; temporal test; median imputation, indikator missingness, dan kalibrasi.", "Analogi workflow temporal; populasi, window, dan follow-up berbeda dari NHANES."],
            ["5", "Niedzialkowska et al. (2026) [D0026]", "EHR; native missing-value handling; cross-validation internal.", "Mendukung pelaporan missingness/coverage; bukan validasi temporal atau pembanding CCA–MI–IPW."],
            ["6", "Fan et al. (2026) [M01281]", "MICE; temporal test dan external validation; Brier/kalibrasi.", "Contoh validasi dan pelaporan; progression cohort berbeda dari outcome skrining ini."],
            ["7", "Vergouw et al. (2010) [C0076]", "CCA, MICE, bootstrap selection, dan nesting MI-bootstrap.", "Mendukung penempatan selection/validasi di dalam workflow; bukan studi diabetes atau IPW."],
            ["8", "Zhao & Long (2017) [C0143]", "Peta CCA, IPW, MI, mekanisme missingness, dan variable selection.", "Mendukung alasan tidak mencari pemenang universal antara CCA, MI, dan IPW."],
            ["9", "Mertens et al. (2020) [M01443]", "MI, cross-validation, pooling prediksi, dan evaluasi outcome biner.", "Mendukung nesting imputasi/resampling dan pelaporan cara pooling prediksi."],
            ["10", "Musoro et al. (2014) [M01444]", "LASSO, MICE, dan bootstrap validation.", "Relevan untuk elastic-net; temporal test tidak dipakai memilih konfigurasi."],
            ["11", "Marshall et al. (2009) [C0104]", "Penggabungan koefisien, prediksi, diskriminasi, dan kalibrasi setelah MI.", "Mendukung dokumentasi eksplisit ringkasan prediksi/metrik lintas imputasi."],
            ["12", "Kästner et al. (2026) [D0039]", "CCA versus beberapa MICE pada MCAR/MAR/MNAR dan kovariat ordinal.", "Menunjukkan ketergantungan pada tipe variabel, sampel, dan mekanisme; bukan bukti langsung NHANES."],
        ],
        3: [
            ["Strategi", "Pengembangan dan pemberian skor", "Trade-off yang dilaporkan", "Batas interpretasi"],
            ["CCA", "Complete cases (R=1) untuk training dan skor temporal.", "Sederhana; coverage terbatas pada R=1.", "Tidak otomatis bias/buruk; dievaluasi empiris."],
            ["MI", "20 imputasi chained-equation outcome-blind; prediksi dirata-ratakan.", "Dapat memberi skor pada peserta dengan auxiliary variables.", "MAR dan spesifikasi imputasi tidak terbukti oleh data ini."],
            ["IPW/IPW-trimmed", "Complete cases dengan bobot completion; trimming P1/P99 dipra-spesifikasi.", "Tidak menambah coverage; ESS dan bobot dipantau.", "Positivity/model completion tidak dibuktikan oleh ESS."],
            ["Reduced", "Panel prediktor availability tinggi yang dipra-spesifikasi.", "Coverage tinggi dengan informasi lebih sedikit.", "Benchmark informasi-versus-coverage, bukan uji murni CCA–MI–IPW."],
        ],
        4: [
            ["Komponen", "Variabel utama", "Peran pada rerun"],
            ["DEMO", "RIDAGEYR, RIAGENDR, RIDRETH3, DMDEDUC2, INDFMPIR, RIDEXPRG", "Eligibility, demografi, sosial-ekonomi, dan kehamilan."],
            ["DIQ", "DIQ010", "Mengecualikan peserta yang melaporkan diagnosis diabetes."],
            ["GHB", "LBXGH", "Reference outcome HbA1c; bukan prediktor."],
            ["BMX", "BMXBMI, BMXWAIST", "Prediktor antropometri."],
            ["BPXO", "BPXSY/BPXOSY dan BPXDI/BPXODI", "Rerata tekanan darah sistolik dan diastolik."],
            ["BPQ", "BPQ020", "Riwayat hipertensi terlapor."],
            ["SMQ", "SMQ020", "Riwayat pernah merokok."],
        ],
        5: [
            ["Periode", "Peran", "Keluaran audit/rerun terdokumentasi"],
            ["2011–2016", "Development", "Peserta eligible, event primer, missingness, dan complete cases tercatat pada artefak rerun."],
            ["2017–Maret 2020", "Locking validation", "Pipeline yang terkunci diperiksa tanpa pemilihan ulang threshold."],
            ["Agustus 2021–Agustus 2023", "Evaluasi temporal eksploratori", "Coverage dan metrik temporal dilaporkan tanpa tuning ulang."],
        ],
        6: [
            ["Kelompok", "Variabel harmonisasi", "Aturan yang diterapkan"],
            ["Demografi", "age_years, sex_code, race_ethnicity_code", "Usia numerik; jenis kelamin dan RIDRETH3 sebagai kategorik."],
            ["Sosial-ekonomi", "education_code, income_to_poverty_ratio", "DMDEDUC2 kategorik; INDFMPIR kontinu; nilai hilang dipertahankan."],
            ["Antropometri", "bmi, waist_cm", "Numerik; tidak ada winsorization pra-spesifikasi."],
            ["Tekanan darah", "systolic_bp_mean, diastolic_bp_mean", "Rerata pembacaan valid yang tersedia pada BPXO."],
            ["Riwayat", "hypertension_history_code, ever_smoked_code", "BPQ020 dan SMQ020; kode 7/9 direkode sebagai missing."],
        ],
        7: [
            ["Strategi", "Pelatihan dan prediksi yang dijalankan", "Audit/batas utama"],
            ["CCA", "Complete-case training dan prediction.", "Peserta/event tanpa prediksi tetap dihitung dalam coverage."],
            ["MI", "20 imputasi chained-equation outcome-blind; probabilitas dirata-ratakan.", "Pemetaan kode kategori valid terdekat merupakan keterbatasan praktis."],
            ["IPW/IPW-trimmed", "Complete-case training dengan IPW; trimming P1/P99 pada sensitivitas.", "Distribusi bobot, ESS, positivity, dan model completion dibatasi secara eksplisit."],
            ["Reduced", "Panel prediktor dengan missingness development ≤0,5%.", "Benchmark trade-off coverage dan informasi."],
        ],
        8: [
            ["Dimensi", "Metrik", "Interpretasi yang dipakai"],
            ["Coverage", "Proporsi peserta eligible dengan prediksi", "Menjelaskan siapa yang menerima skor."],
            ["Diskriminasi", "AUROC dan AUPRC", "Kemampuan ranking pada populasi yang diperjelas."],
            ["Kalibrasi", "Brier score, intercept, dan slope", "Kesesuaian probabilitas dan outcome teramati; bukan sertifikat kesiapan klinis."],
            ["Threshold", "Sensitivitas, spesifisitas, PPV, NPV", "Threshold dikunci dari development out-of-fold, bukan temporal test."],
            ["Presisi", "IK bootstrap 95% (1.000 replikasi)", "IK metrik individual, bukan uji beda berpasangan."],
            ["Distribusi skor", "Kuintil dan proporsi outcome", "Deskripsi pemeringkatan pada peserta yang mendapat skor."],
            ["IPW", "Distribusi bobot dan ESS", "Diagnostik stabilitas bobot; bukan bukti MAR/positivity."],
            ["Subgroup", "Artefak subgroup tersedia", "Tidak dipakai untuk klaim fairness/perbedaan kelompok tanpa IK atau uji formal."],
        ],
        19: [
            ["Artefak/path", "Peran dalam draf revisi", "Status audit dan batas penggunaan"],
            ["docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md", "Narasi hasil Tahap 9 v3.", "Read-only; dasar narasi, bukan rerun baru."],
            ["docs/tahap9_hasil_rerun_20261003_v3/ dan report_manifest.json", "Tabel 1–6, Gambar 1–4, serta jejak upstream source.", "Versi v3; source hash diverifikasi sebelum revisi."],
            ["docs/protocol_analisis.md", "Cohort, outcome, strategi, split, evaluasi, dan batas klaim.", "Rujukan desain yang telah dijalankan; bukan hasil baru."],
            ["docs/literature_review/final_draft_review/... dan supervisor_review_packet_20261005/", "Evidence set, PRISMA, appraisal draf, dan register adjudikasi.", "Status tetap draft_final_locked_pending_supervisor_approval; manifest paket diverifikasi."],
        ],
        20: [
            ["ID", "Pertanyaan/keputusan untuk pembimbing", "Keputusan/adjudikasi", "Catatan/bukti pembimbing"],
            ["K-01", "Apakah gap/kebaruan tetap dibatasi pada evidence set yang dinilai dan tidak menyatakan studi pertama?", "", ""],
            ["K-02", "Apakah label evaluasi temporal eksploratori 2021–2023, bukan holdout konfirmatori, disetujui?", "", ""],
            ["K-03", "Apakah pemisahan coverage seluruh cohort dari metrik common complete-case sudah tepat?", "", ""],
            ["K-04", "Apakah wording Bab V menolak klaim kausal, diagnosis, superioritas, atau kesetaraan statistik?", "", ""],
            ["K-05", "Apakah batas MI, IPW, MAR/positivity, model reduced, dan bootstrap sudah memadai?", "", ""],
            ["K-06", "Apakah angka SLR 70 applied, 59 methodological, 12 unresolved eligibility, dan 271 unresolved access dapat dipakai sebagai draf?", "", ""],
            ["K-07", "Apakah stopping rule historical, kebijakan preprint, dan 45 historical applied record not_appraised memerlukan perubahan?", "", ""],
            ["K-08", "Apakah timing/leakage/provenance pada D0018, D0029, D0048, serta recovered PDF delta perlu revisi narasi?", "", ""],
            ["K-09", "Apakah Tabel 2.1 sudah cukup merepresentasikan CCA, MI, dan IPW tanpa dominasi MI?", "", ""],
            ["K-10", "Apakah daftar pustaka terbatas pada sumber yang dikutip dan paper inti included/terverifikasi?", "", ""],
            ["K-11", "Apakah struktur Bab I–VI dan lampiran sudah dapat dipakai sebagai draf lengkap review pembimbing?", "", ""],
            ["K-12", "Perubahan prioritas apa yang diperlukan sebelum versi berikutnya?", "", ""],
        ],
    }


def load_result_data() -> dict[str, list[dict[str, str]]]:
    return {
        "cohort": read_csv(RESULT_DIR / "table_01_cohort_split.csv"),
        "scored": read_csv(RESULT_DIR / "table_02_primary_temporal_strategy_scored.csv"),
        "common": read_csv(RESULT_DIR / "table_03_primary_common_complete_case.csv"),
        "ess": read_csv(RESULT_DIR / "table_04_ipw_ess_temporal.csv"),
        "sensitivity": read_csv(RESULT_DIR / "table_05_sensitivity_benchmark.csv"),
        "quintiles": read_csv(RESULT_DIR / "table_06_risk_quintile_event_rate_temporal.csv"),
    }


def build_result_markdown_tables(data: dict[str, list[dict[str, str]]]) -> dict[str, str]:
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
            ["Strategi", "Skor / eligible", "Coverage", "Event", "Laju event", "AUROC", "AUPRC", "Brier"],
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
        "quintiles": markdown_table(
            ["Strategi", "Q1 n (%)", "Q2 n (%)", "Q3 n (%)", "Q4 n (%)", "Q5 n (%)"],
            [
                [
                    row["strategy_label"],
                    f"{fmt_int(row['q1_participants'])} ({fmt_percent_points(row['q1_event_rate_percent'])})",
                    f"{fmt_int(row['q2_participants'])} ({fmt_percent_points(row['q2_event_rate_percent'])})",
                    f"{fmt_int(row['q3_participants'])} ({fmt_percent_points(row['q3_event_rate_percent'])})",
                    f"{fmt_int(row['q4_participants'])} ({fmt_percent_points(row['q4_event_rate_percent'])})",
                    f"{fmt_int(row['q5_participants'])} ({fmt_percent_points(row['q5_event_rate_percent'])})",
                ]
                for row in quintiles
            ],
        ),
        "sensitivity_a": markdown_table(
            ["Strategi", "AUROC primer", "AUROC kehamilan ketat", "Δ kehamilan", "AUROC benchmark", "Δ benchmark"],
            [
                [
                    row["strategy_label"],
                    fmt_decimal(row["primary_auroc"]),
                    fmt_decimal(row["strict_pregnancy_auroc"]),
                    fmt_delta(row["delta_strict_pregnancy_auroc"]),
                    fmt_decimal(row["unpenalized_benchmark_auroc"]),
                    fmt_delta(row["delta_unpenalized_auroc"]),
                ]
                for row in sensitivity
            ],
        ),
        "sensitivity_b": markdown_table(
            ["Strategi", "AUROC HbA1c ≥6,5%", "Event HbA1c ≥6,5%", "Coverage HbA1c ≥6,5%"],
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
    }


def expected_nhanes_docx_tables(data: dict[str, list[dict[str, str]]]) -> list[list[list[str]]]:
    """Exact 10-table layout used in the protected Bab V DOCX content."""
    cohort = data["cohort"]
    scored = data["scored"]
    common = data["common"]
    ess = data["ess"]
    sensitivity = data["sensitivity"]
    quintiles = data["quintiles"]
    return [
        [["Split", "Peserta eligible", "Event HbA1c ≥5,7%", "Event HbA1c ≥6,5%", "Complete-case panel primer"]]
        + [[row["split_label"], fmt_int(row["eligible_participants"]), fmt_int(row["events_hba1c_5_7"]), fmt_int(row["events_hba1c_6_5"]), fmt_int(row["complete_case_primary_panel"])] for row in cohort],
        [["Strategi", "Skor / eligible", "Coverage", "Event", "Laju event", "AUROC", "AUPRC", "Brier"]]
        + [[row["strategy_label"], f"{fmt_int(row['scored_participants'])} / {fmt_int(row['eligible_participants'])}", fmt_percent(row["coverage"]), fmt_int(row["events"]), fmt_percent(row["event_rate"]), fmt_decimal(row["auroc"]), fmt_decimal(row["auprc"]), fmt_decimal(row["brier_score"])] for row in scored],
        [["Strategi", "Sensitivitas", "Spesifisitas", "PPV", "NPV", "Intercept kalibrasi", "Slope kalibrasi"]]
        + [[row["strategy_label"], fmt_percent(row["sensitivity"]), fmt_percent(row["specificity"]), fmt_percent(row["ppv"]), fmt_percent(row["npv"]), fmt_decimal(row["calibration_intercept"]), fmt_decimal(row["calibration_slope"])] for row in scored],
        [["Strategi", "Peserta", "AUROC (IK 95%)", "Bootstrap valid", "AUPRC", "Brier"]]
        + [[row["strategy_label"], fmt_int(row["participants"]), f"{fmt_decimal(row['auroc'])} ({fmt_decimal(row['ci_lower_95'])}–{fmt_decimal(row['ci_upper_95'])})", fmt_int(row["valid_bootstrap_samples"]), fmt_decimal(row["auprc"]), fmt_decimal(row["brier_score"])] for row in common],
        [["Strategi", "Intercept kalibrasi", "Slope kalibrasi", "Sensitivitas", "Spesifisitas"]]
        + [[row["strategy_label"], fmt_decimal(row["calibration_intercept"]), fmt_decimal(row["calibration_slope"]), fmt_percent(row["sensitivity"]), fmt_percent(row["specificity"])] for row in common],
        [["Strategi", "Complete cases diberi skor", "ESS", "ESS / n"]]
        + [[row["strategy_label"], fmt_int(row["scored_complete_cases"]), fmt_decimal(row["effective_sample_size"], 1), fmt_percent(row["ess_fraction"])] for row in ess],
        [["Strategi", "Minimum", "P1", "Median", "P99", "Maksimum"]]
        + [[row["strategy_label"], fmt_decimal(row["weight_min"]), fmt_decimal(row["weight_p01"]), fmt_decimal(row["weight_median"]), fmt_decimal(row["weight_p99"]), fmt_decimal(row["weight_max"])] for row in ess],
        [["Strategi", "Q1 n (%)", "Q2 n (%)", "Q3 n (%)", "Q4 n (%)", "Q5 n (%)"]]
        + [[row["strategy_label"], f"{fmt_int(row['q1_participants'])} ({fmt_percent_points(row['q1_event_rate_percent'])})", f"{fmt_int(row['q2_participants'])} ({fmt_percent_points(row['q2_event_rate_percent'])})", f"{fmt_int(row['q3_participants'])} ({fmt_percent_points(row['q3_event_rate_percent'])})", f"{fmt_int(row['q4_participants'])} ({fmt_percent_points(row['q4_event_rate_percent'])})", f"{fmt_int(row['q5_participants'])} ({fmt_percent_points(row['q5_event_rate_percent'])})"] for row in quintiles],
        [["Strategi", "AUROC primer", "AUROC kehamilan ketat", "Δ kehamilan", "AUROC benchmark", "Δ benchmark"]]
        + [[row["strategy_label"], fmt_decimal(row["primary_auroc"]), fmt_decimal(row["strict_pregnancy_auroc"]), fmt_delta(row["delta_strict_pregnancy_auroc"]), fmt_decimal(row["unpenalized_benchmark_auroc"]), fmt_delta(row["delta_unpenalized_auroc"])] for row in sensitivity],
        [["Strategi", "AUROC HbA1c ≥6,5%", "Event HbA1c ≥6,5%", "Coverage HbA1c ≥6,5%"]]
        + [[row["strategy_label"], fmt_decimal(row["hba1c_6_5_auroc"]), fmt_int(row["hba1c_6_5_events"]), fmt_percent(row["hba1c_6_5_coverage"])] for row in sensitivity],
    ]


def revised_paragraphs() -> dict[int, str]:
    """Replacement text keyed to the one-based paragraph numbers in the template."""
    return {
        5: "DRAF SKRIPSI LENGKAP\nSIAP REVIEW PEMBIMBING",
        28: (
            "Prediktor yang hilang dapat mengubah siapa yang menerima skor model skrining dan metrik yang dilaporkan. "
            "Penelitian ini membandingkan Complete-Case Analysis (CCA), Multiple Imputation (MI), dan Inverse-Probability Weighting (IPW) pada model skrining disglikemia berbasis HbA1c menggunakan NHANES. "
            "Studi kuantitatif komparatif ini mencakup peserta dewasa tanpa diabetes yang dilaporkan sendiri dan dengan HbA1c teramati. Outcome primer adalah HbA1c ≥5,7%; outcome sensitivitas adalah HbA1c ≥6,5%. "
            "Periode 2011–2016 digunakan untuk development, 2017–Maret 2020 untuk locking validation, dan Agustus 2021–Agustus 2023 untuk evaluasi temporal eksploratori. "
            "Model primer adalah elastic-net logistic regression. CCA, MI dengan 20 imputasi chained-equation, IPW, IPW-trimmed, dan model reduced dilaporkan melalui coverage, AUROC, AUPRC, Brier score, kalibrasi, metrik threshold, kuintil risiko, serta diagnostik bobot IPW. "
            "Pada evaluasi temporal, MI memberi skor kepada 4.698/4.698 peserta eligible (100,00%), sedangkan CCA, IPW, dan IPW-trimmed memberi skor kepada 3.869/4.698 peserta (82,35%). "
            "Pada common complete-case subset (n=3.869), AUROC strategi full-predictor berada pada 0,7565–0,7566. IK bootstrap 95% adalah IK metrik individual, bukan uji beda berpasangan. "
            "Kesimpulan utama pada pipeline ini ialah trade-off coverage prediksi; hasil tidak mendukung klaim kausal, diagnosis klinis, prevalensi nasional, superioritas statistik, maupun kesetaraan statistik. "
            f"SLR untuk konteks berstatus `{SLR_STATUS}` dan masih menunggu adjudikasi pembimbing."
        ),
        29: "Kata kunci: NHANES; disglikemia; HbA1c; data prediktor hilang; complete-case analysis; multiple imputation; inverse-probability weighting; evaluasi temporal.",
        52: "Bab ini menjelaskan konteks, masalah, tujuan, manfaat, gap desain empiris, dan batas klaim penelitian. Fokusnya adalah konsekuensi strategi penanganan prediktor hilang ketika pipeline skrining diuji pada periode NHANES yang lebih baru, bukan perlombaan algoritma atau penetapan diagnosis klinis.",
        54: (
            "Disglikemia berbasis HbA1c relevan untuk konteks skrining karena HbA1c 5,7%–6,4% digunakan untuk mengidentifikasi rentang prediabetes dan HbA1c ≥6,5% merupakan salah satu kriteria diabetes. "
            "Dalam penelitian ini, ambang HbA1c ≥5,7% dipakai sebagai outcome/reference outcome analitis untuk skrining, bukan diagnosis klinis individual ("
            f"{ref('ada2024')})."
        ),
        55: (
            "Model skrining memadukan informasi demografis, sosial-ekonomi, antropometri, tekanan darah, serta riwayat kesehatan/perilaku. "
            "Pada data survei, prediktor tersebut tidak selalu lengkap. Pembatasan pada complete cases dapat mengurangi jumlah peserta yang menerima skor dan mengubah populasi evaluasi; dampaknya perlu diukur, bukan diasumsikan ("
            f"{ref('vergouw2010')}; {ref('zhao2017')})."
        ),
        56: (
            "CCA, MI, dan IPW menjawab masalah prediktor hilang melalui mekanisme yang berbeda. MI membentuk beberapa dataset hasil imputasi dan merangkum prediksi lintas imputasi, sedangkan IPW mempertahankan complete cases tetapi mengubah kontribusi observasi melalui model peluang kelengkapan. "
            "Keduanya menuntut asumsi dan spesifikasi workflow yang transparan; tidak ada metode yang dapat diposisikan sebagai pemenang universal ("
            f"{ref('mertens2020')}; {ref('marshall2009')}; {ref('zhao2017')})."
        ),
        57: (
            "NHANES menyediakan data survei publik terstandar yang memadukan wawancara, pemeriksaan fisik, dan laboratorium. Rerun menggunakan lima periode yang dapat dibandingkan: 2011–2016 untuk development, 2017–Maret 2020 untuk locking validation, dan Agustus 2021–Agustus 2023 untuk evaluasi temporal eksploratori. "
            "Periode 2017–Maret 2020 dan 2021–2023 dibaca sesuai pedoman analitik masing-masing ("
            f"{ref('akinbami2022')}; {ref('nchs2021')}; {ref('nchs2024a')}; {ref('nchs2024b')})."
        ),
        58: (
            "Audit cohort dan pipeline telah dijalankan dari komponen XPT resmi. Peserta dengan prediktor hilang tetap dipertahankan dalam basis eligibility agar coverage CCA, MI, IPW, IPW-trimmed, dan model reduced dapat dilaporkan pada populasi temporal yang jelas. "
            f"Rerun yang menjadi dasar naskah diringkas pada {ref('protocol2026')} dan {ref('hasil2026')}."
        ),
        59: (
            "Evidence set SLR draf-final menunjukkan penggunaan MICE, restriction complete data, missingness indicator, native missing-value handling, pelaporan kalibrasi, serta validasi later-cycle/temporal yang heterogen. "
            "Contoh terpilih memperlihatkan nilai pelaporan coverage, diskriminasi, dan kalibrasi secara berdampingan, tanpa menyediakan dasar bagi satu strategi yang selalu unggul ("
            f"{ref('desilva2021')}; {ref('cichosz2025')}; {ref('bi2026')}; {ref('luo2025')}; {ref('niedzialkowska2026')}; {ref('fan2026')})."
        ),
        60: (
            "Dalam evidence set yang telah dinilai, belum ditemukan perbandingan langsung CCA, MI, dan IPW dalam satu rancangan skrining disglikemia dewasa bergaya NHANES dengan outcome HbA1c yang dipra-spesifikasi, pemisahan waktu, coverage prediksi, diskriminasi, dan kalibrasi secara bersamaan. "
            "Pernyataan ini adalah gap desain empiris yang terbatas pada evidence set draf-final, bukan klaim bahwa penelitian ini pertama atau bahwa pencarian literatur exhaustif."
        ),
        61: "Tabel 1.1 Kesenjangan pelaporan data prediktor hilang dan implikasi rancangan penelitian",
        62: f"Sumber: sintesis evidence set SLR draf-final dan protocol penelitian ({ref('slr2026')}; {ref('protocol2026')}).",
        64: "Masalah inti penelitian adalah bagaimana strategi penanganan prediktor hilang berkaitan dengan coverage dan metrik prediktif pada pipeline skrining yang sama, ketika dievaluasi pada periode NHANES lebih baru. Masalah ini tidak dijawab oleh AUROC tunggal karena strategi dapat memberi skor kepada populasi yang berbeda.",
        65: "Rumusan masalah penelitian adalah sebagai berikut:",
        66: "1. Bagaimana coverage prediksi CCA, MI, IPW, IPW-trimmed, dan model reduced pada seluruh peserta temporal eligible dengan HbA1c teramati?",
        67: "2. Bagaimana AUROC, AUPRC, Brier score, kalibrasi, dan metrik threshold strategi tersebut pada populasi yang menerima skor serta pada common complete-case subset?",
        68: "3. Bagaimana distribusi bobot/ESS IPW, kuintil skor risiko, sensitivitas kehamilan ketat, outcome HbA1c ≥6,5%, dan benchmark tanpa regularisasi mendeskripsikan batas robustness pipeline?",
        69: "4. Bagaimana hasil NHANES ditempatkan secara hati-hati dalam evidence set SLR draf-final tanpa klaim kausal, diagnosis, atau keunggulan universal?",
        70: "Batasan penelitian adalah sebagai berikut:",
        71: "1. Data berasal dari NHANES publik periode 2011–2012, 2013–2014, 2015–2016, 2017–Maret 2020, dan Agustus 2021–Agustus 2023.",
        72: "2. Cohort primer mencakup peserta usia ≥20 tahun, tidak melaporkan diagnosis diabetes (DIQ010 = 2), memiliki HbA1c teramati, dan bukan kehamilan yang diketahui. Sensitivitas kehamilan ketat dibahas terpisah.",
        73: "3. Outcome primer adalah HbA1c ≥5,7% dan outcome sensitivitas adalah HbA1c ≥6,5%; keduanya ialah definisi outcome penelitian, bukan diagnosis klinis individual.",
        74: "4. HbA1c tidak digunakan sebagai prediktor atau auxiliary variable pada alur prediksi primer. Penelitian tidak memakai data obat, rekam medis longitudinal, atau variabel pasca-outcome.",
        75: "5. Model primer adalah elastic-net logistic regression. Regresi logistik tanpa regularisasi hanya benchmark sensitivitas, sehingga fokus tetap pada strategi data hilang.",
        76: "6. Evaluasi 2021–2023 bersifat eksploratori; hasil tidak ditafsirkan sebagai transportabilitas ke Indonesia, rumah sakit tertentu, atau seluruh populasi dunia.",
        77: "7. Analisis ini tidak menghasilkan estimasi prevalensi nasional berbobot maupun interval kepercayaan survei penuh; targetnya adalah evaluasi prediksi pada sampel analitik eligible.",
        79: "Tujuan umum penelitian adalah mendeskripsikan dan membandingkan coverage prediksi, diskriminasi, kalibrasi, metrik threshold, serta diagnostik pembobotan dari CCA, MI, dan IPW pada model skrining disglikemia berbasis HbA1c dalam evaluasi temporal eksploratori NHANES.",
        80: "1. Menghitung coverage setiap strategi pada seluruh peserta temporal eligible dengan HbA1c teramati.",
        81: "2. Melaporkan AUROC, AUPRC, Brier score, calibration intercept, calibration slope, sensitivitas, spesifisitas, PPV, dan NPV dengan populasi evaluasi yang dinyatakan secara eksplisit.",
        82: "3. Membandingkan strategi full-predictor pada common complete-case temporal subset dan mendeskripsikan ESS/distribusi bobot IPW serta dampak trimming yang dipra-spesifikasi.",
        83: "4. Mendeskripsikan sensitivitas kehamilan ketat, outcome HbA1c ≥6,5%, benchmark tanpa regularisasi, model reduced, dan konteks SLR draf-final secara hati-hati.",
        85: "Manfaat teoretis penelitian terletak pada demonstrasi workflow prediction modelling yang memisahkan development, locking validation, dan evaluasi temporal eksploratori ketika prediktor tidak lengkap.",
        86: "Manfaat pelaporannya ialah menempatkan coverage prediksi bersama diskriminasi, kalibrasi, metrik threshold, dan diagnostik IPW, sehingga peserta yang tidak menerima skor tidak tersembunyi di balik satu angka AUROC.",
        87: "Manfaat praktisnya ialah menyediakan bahan diskusi metodologis tentang trade-off informasi prediktor dan availability pada data survei publik, tanpa menyatakan rekomendasi klinis atau keputusan diagnosis.",
        88: "Naskah ini juga mendokumentasikan batas asumsi MI/IPW, status eksploratori evaluasi temporal, dan status SLR yang masih menunggu adjudikasi pembimbing.",
        89: "Temuan tidak digunakan untuk menetapkan metode terbaik secara universal, membuktikan mekanisme missingness, atau menggeneralisasi hasil ke setting di luar rancangan ini.",
        90: "Kegunaan berikutnya bergantung pada review pembimbing, replikasi temporal/eksternal, dan penilaian implementasi pada setting yang relevan.",
        92: "1. Kebaruan yang diklaim adalah gap desain empiris terbatas pada evidence set SLR yang telah dinilai, bukan klaim studi pertama atau algoritma baru.",
        93: "2. Rancangan membandingkan CCA, MI, dan IPW pada cohort, outcome, panel prediktor, dan model dasar yang dinyatakan secara eksplisit; IPW-trimmed serta reduced diposisikan sebagai sensitivitas/benchmark.",
        94: "3. Coverage prediksi dilaporkan pada seluruh cohort temporal eligible, sedangkan diskriminasi dan kalibrasi full-predictor dibaca pula pada common complete-case subset.",
        95: "4. Split development, locking validation, dan evaluasi temporal dipisahkan; threshold serta konfigurasi primer tidak dipilih ulang dari periode 2021–2023.",
        96: "5. Pelaporan memadukan coverage, discrimination, calibration, threshold metrics, kuintil risiko, sensitivitas, dan diagnostik IPW dengan batas klaim yang eksplisit.",
        98: "Bab I memaparkan konteks, masalah, tujuan, manfaat, gap desain empiris, dan batas klaim penelitian.",
        99: "Bab II menyajikan sintesis literatur dan landasan teori mengenai disglikemia/HbA1c, prediktor hilang, CCA, MI, IPW, prediction modelling, validasi temporal, serta status SLR.",
        100: "Bab III menjelaskan metode yang telah dijalankan: sumber data, cohort, harmonisasi, split waktu, strategi analitik, evaluasi, sensitivitas, SLR, reproduksibilitas, dan batas interpretasi.",
        101: "Bab IV mendokumentasikan langkah pelaksanaan dan rancangan pengujian yang digunakan untuk menjaga pemisahan development dari evaluasi temporal.",
        102: "Bab V menyajikan hasil Tahap 9 v3 dan pembahasan yang dibatasi oleh desain serta evidence set SLR.",
        103: "Bab VI merangkum kesimpulan dan saran yang langsung didukung hasil serta keterbatasan yang telah dijelaskan.",
        107: "Bab ini menyajikan sintesis, bukan daftar artikel. Bukti applied digunakan untuk memberi konteks NHANES/HbA1c, selection akibat kelengkapan data, dan validasi; bukti metodologis digunakan untuk menempatkan CCA, MI, IPW, pooling, regularisasi, serta validasi di dalam workflow yang tepat.",
        109: "SLR memakai dua stream: studi applied mengenai model skrining/prediksi dysglycemia, prediabetes, atau diabetes pada dewasa; dan studi metodologis mengenai CCA, MI, IPW, serta prediction modelling dengan prediktor hilang. Pencarian memanfaatkan PubMed, Scopus, IEEE Xplore, dan OpenAlex. Google Scholar G01–G03 pernah dipra-spesifikasi, tetapi tidak dijalankan; sebelum retrieval, ia diganti transparan dengan OpenAlex O01–O03 untuk konsep yang sama karena metadata dapat diarsipkan dan diaudit. Amendemen ini tidak menyatakan OpenAlex setara dengan Google Scholar dalam cakupan, ranking, atau indeks.",
        110: "Deduplikasi, title/abstract screening, full-text review legal, citation chaining supplementary/capped, serta accounting PRISMA didokumentasikan dalam paket draf-final. O03 mengarsipkan 200 dari 223 hasil yang dilaporkan; 23 hasil tidak diambil, tidak dideduplikasi, dan tidak disaring, sehingga bukan exclusion. Full-text-review layer mencatat 70 studi applied dan 59 studi metodologis included, 12 unresolved eligibility, 17 background only, 23 exclusion, dan 271 unresolved access. Seluruh keputusan tetap berstatus draft-final dan menunggu adjudikasi pembimbing.",
        111: "Tabel 2.1 Studi included/terverifikasi yang paling relevan dengan rancangan skripsi",
        112: f"Sumber: subset transparan 12 paper included dengan full text legal terverifikasi dari {CORE_PAPERS.relative_to(ROOT)}; bukan katalog 129 studi atau re-screening.",
        113: "Sintesis dari studi terpilih menunjukkan empat prinsip yang mendukung rancangan ini: complete-data restriction dapat mengubah coverage; MI memerlukan model/pooling/nesting yang jelas; IPW memerlukan model observasi dan diagnostik bobot; serta random split atau cross-validation tidak identik dengan validasi temporal. Heterogenitas populasi, outcome, model, dan penanganan missingness berarti evidence set tidak dipool untuk memilih CCA, MI, atau IPW sebagai pemenang universal.",
        116: f"Outcome primer adalah HbA1c ≥5,7% dan outcome sensitivitas adalah HbA1c ≥6,5%. Kedua ambang digunakan sebagai label/reference outcome analitis untuk skrining pada cohort eligible; hasil tidak menetapkan diagnosis klinis individual ({ref('ada2024')}).",
        117: "HbA1c tidak menjadi prediktor ataupun auxiliary variable pada alur primer. Evaluasi akurasi dibatasi pada peserta dengan HbA1c teramati, sehingga outcome tidak diimputasi untuk membentuk metrik hasil.",
        119: "NHANES adalah survei potong lintang berulang terhadap populasi sipil noninstitusional Amerika Serikat yang menggabungkan wawancara, pemeriksaan Mobile Examination Center, dan laboratorium. Siklus yang terpisah menurut waktu memungkinkan pipeline yang dikunci dievaluasi pada periode survei yang lebih baru.",
        120: f"Rerun menggunakan komponen XPT resmi dan memperhatikan pedoman 2017–Maret 2020 serta 2021–2023. Analisis primer bukan inferensi survei nasional; detail desain sampel dan dokumentasi glycohemoglobin tetap menjadi konteks penting ({ref('akinbami2022')}; {ref('nchs2021')}; {ref('nchs2024a')}; {ref('nchs2024b')}).",
        122: "Prediction model menghasilkan probabilitas outcome dari seperangkat prediktor. Validasi temporal mengevaluasi pipeline yang telah dikunci pada periode lebih baru dan dapat menangkap perubahan case-mix, outcome frequency, atau hubungan prediktor–outcome; ia tetap tidak membuktikan transportabilitas ke semua setting.",
        123: f"Bukti applied yang dinilai memberi contoh MICE, calibration/Brier, later-cycle/temporal test, dan validasi eksternal, tetapi rancangan serta targetnya heterogen ({ref('desilva2021')}; {ref('bi2026')}; {ref('luo2025')}; {ref('fan2026')}). Dalam penelitian ini, Agustus 2021–Agustus 2023 tetap disebut evaluasi temporal eksploratori, bukan holdout konfirmatori.",
        125: "CCA membatasi training dan pemberian skor pada peserta dengan seluruh prediktor primer teramati (R=1). Pendekatan ini operasionalnya sederhana, tetapi dapat mengurangi coverage dan mengubah populasi yang memperoleh skor.",
        126: f"CCA tidak diasumsikan otomatis bias atau buruk. Dampaknya bergantung pada mekanisme missingness, estimand, dan workflow model; karena itu CCA dibandingkan secara empiris dalam rancangan ini ({ref('vergouw2010')}; {ref('zhao2017')}; {ref('kastner2026')}).",
        128: "MI membentuk beberapa dataset lengkap dari model imputasi, menghasilkan prediksi pada tiap imputasi, lalu merangkum prediksi tersebut. MI primer menggunakan 20 imputasi stochastic chained-equation dengan IterativeImputer BayesianRidge, sample_posterior=True, dan maksimum 20 iterasi. Imputer di-fit pada development; outcome validation maupun temporal test tidak digunakan.",
        129: f"Pemetaan hasil imputasi kategori ke kategori valid terdekat adalah pendekatan praktis, bukan model imputasi kategorik khusus. Literatur metodologis menekankan keputusan eksplisit mengenai nesting, pooling, seleksi, regularisasi, dan validasi setelah MI ({ref('mertens2020')}; {ref('musoro2014')}; {ref('marshall2009')}).",
        131: "IPW mempertahankan complete cases tetapi memberi bobot berdasarkan peluang kelengkapan yang diestimasi dari usia, jenis kelamin, dan ras/etnis pada development. IPW tidak mengisi prediktor yang hilang sehingga tidak memperluas coverage dibanding CCA pada panel yang sama.",
        132: f"Distribusi bobot, ESS, dan trimming P1/P99 dilaporkan untuk menilai kestabilan operasional. ESS tinggi atau rentang bobot yang sempit tidak membuktikan MAR, positivity, ataupun spesifikasi completion model ({ref('zhao2017')}).",
        134: "Tabel 2.2 Karakteristik strategi penanganan prediktor hilang yang digunakan pada pipeline",
        135: f"Sumber: protocol analisis dan paket hasil Tahap 9 v3 ({ref('protocol2026')}; {ref('tahap9v3')}).",
        137: "Coverage adalah proporsi peserta eligible dengan outcome teramati yang menerima prediksi. AUROC dan AUPRC menggambarkan diskriminasi/ranking; Brier score serta calibration intercept/slope menggambarkan aspek akurasi probabilistik dan kesesuaian risiko. Sensitivitas, spesifisitas, PPV, dan NPV memakai threshold yang dipilih dari prediksi out-of-fold development, bukan dari temporal test.",
        138: "Tidak satu metrik tunggal diposisikan sebagai bukti kesiapan deployment. Kuintil skor menggambarkan pemeringkatan pada peserta yang menerima skor, sementara subgroup tidak dipakai untuk klaim fairness karena naskah ini tidak memuat IK bootstrap subgroup atau uji fairness formal.",
        139: f"Secara keseluruhan, SLR berstatus `{SLR_STATUS}`. Pencarian tidak exhaustive; citation chaining supplementary/capped, 271 unresolved access tidak dianggap exclusion, tidak ada independent second review, dan appraisal CHARMS/PROBAST tetap draf. Batas ini dipertahankan dalam penafsiran gap maupun hasil ({ref('slr2026')}; {ref('packet2026')}).",
        142: "Bab ini menjelaskan metode yang telah dijalankan dan yang menjadi dasar artefak Tahap 9 v3. Keputusan yang berpotensi memengaruhi evaluasi temporal ditempatkan pada development/locking workflow dan tidak dipilih ulang menggunakan hasil Agustus 2021–Agustus 2023.",
        144: "Penelitian ini adalah studi kuantitatif komparatif dalam kerangka prediction modelling. Unit analisis adalah peserta NHANES eligible; objek perbandingan adalah strategi penanganan prediktor hilang di dalam pipeline model yang sama.",
        145: "Perbedaan yang dilaporkan adalah perbedaan coverage dan metrik prediktif yang diamati dalam rancangan ini. Penelitian tidak menafsirkan strategi sebagai perlakuan kausal, tidak menetapkan diagnosis, dan tidak mengevaluasi manfaat intervensi.",
        146: "Pertanyaan analitik primer memisahkan coverage seluruh cohort temporal eligible dari diskriminasi/kalibrasi pada common complete-case subset agar populasi evaluasi tidak tercampur.",
        147: "CCA, MI, IPW, dan IPW-trimmed memakai outcome primer serta model dasar yang ditetapkan; model reduced diposisikan sebagai benchmark informasi-versus-coverage dengan panel prediktor berbeda.",
        148: "Bootstrap menyediakan IK untuk metrik individual. Tidak ada hipotesis nol berpasangan atau klaim inferensial antarmetode yang ditetapkan dari IK tersebut.",
        151: "Studi literatur yang diintegrasikan ke naskah ini memakai PubMed, Scopus, IEEE Xplore, dan OpenAlex; Google Scholar tidak menjadi sumber retrieval karena G01–G03 berstatus superseded_not_run sebelum retrieval. Deduplikasi dilakukan pada artefak turunan menggunakan DOI/PMID/title yang dinormalisasi; raw export tidak diubah.",
        152: "Screening, retrieval legal, citation chaining supplementary/capped, dan accounting PRISMA terdokumentasi dalam paket SLR. O03 mengarsipkan 200/223 hasil; 23 hasil yang tidak diperoleh bukan exclusion. Status penggunaan SLR pada skripsi adalah draft-final locked pending supervisor adjudication, bukan systematic review final atau independent second review.",
        154: "Data rerun berasal dari komponen XPT NHANES resmi lima periode. Naskah menggunakan paket pelaporan Tahap 9 v3 yang merangkum output rerun terverifikasi tanpa membangun ulang cohort atau model. Tidak ada data institusional maupun data identitas personal yang dipakai.",
        156: f"Sumber: protocol analisis, manifest cohort rerun, dan dokumentasi komponen NHANES ({ref('protocol2026')}; {ref('nchs2021')}; {ref('nchs2024b')}).",
        158: "Cohort primer mencakup usia ≥20 tahun, tidak melaporkan diagnosis diabetes (DIQ010 = 2), memiliki LBXGH teramati, dan bukan kehamilan yang diketahui (RIDEXPRG = 1 dikeluarkan). Missing predictor tidak menjadi kriteria exclusion cohort. Sensitivitas kehamilan ketat mengecualikan perempuan usia 20–44 tahun yang tidak memiliki status eksplisit tidak hamil (RIDEXPRG ≠ 2).",
        159: "Outcome primer adalah dysglycemia_hba1c_5_7 dari LBXGH ≥5,7%; outcome sensitivitas adalah diabetes_hba1c_6_5 dari LBXGH ≥6,5%. HbA1c berfungsi sebagai outcome/reference standard dan tidak masuk panel prediktor.",
        161: f"Sumber: definisi cohort/outcome yang terkunci pada {ref('protocol2026')}.",
        162: "Audit rerun memisahkan eligibility outcome dari kelengkapan prediktor dan mencatat ketersediaan auxiliary variables. Audit tersebut mendeskripsikan data yang tersedia, bukan pembuktian mekanisme missingness.",
        164: "Panel kandidat meliputi age_years, sex_code, race_ethnicity_code, education_code, income_to_poverty_ratio, bmi, waist_cm, systolic_bp_mean, diastolic_bp_mean, hypertension_history_code, dan ever_smoked_code. Kode nonrespons 7/9 pada pendidikan, hipertensi, dan merokok direkode sebagai missing; rerata tekanan darah dihitung dari pembacaan tersedia sebelum strategi missing-data diterapkan.",
        166: f"Sumber: aturan harmonisasi yang didokumentasikan pada {ref('protocol2026')}.",
        170: "Pembagian waktu, hyperparameter, imputer, completion model, standardisasi, dan threshold ditangani melalui workflow development/locking yang telah ditentukan. Data 2011–2016 membentuk development. Hyperparameter elastic-net dipilih satu kali pada complete cases development melalui stratified cross-validation dan AUROC; sesudahnya, prediksi 5-fold out-of-fold development digunakan untuk memilih threshold per strategi dengan target sensitivitas minimal 80%. Data 2017–Maret 2020 menjadi locking validation.",
        171: "Agustus 2021–Agustus 2023 digunakan untuk evaluasi temporal eksploratori. Periode ini tidak dipakai untuk tuning, pemilihan threshold, fitting imputer, fitting completion model, standardisasi, atau recalibration primer.",
        173: "Model primer adalah elastic-net logistic regression. Variabel kategorik di-one-hot encode dan variabel numerik distandardisasi menggunakan parameter training. Regresi logistik tanpa regularisasi digunakan sebagai benchmark sensitivitas, bukan kompetitor algoritma utama.",
        174: "Preprocessing, imputasi, standardisasi, encoding, dan estimasi berada di dalam pipeline yang di-fit dari data development. HbA1c tidak menjadi fitur atau auxiliary variable; outcome validation/temporal tidak digunakan pada tahap fitting primer.",
        179: f"Sumber: strategi yang telah dijalankan menurut {ref('protocol2026')}; reduced adalah benchmark, bukan strategi utama head-to-head.",
        180: "Strategi yang dibandingkan memisahkan konsekuensi eligibility prediction, imputasi, dan pembobotan. CCA/IPW/IPW-trimmed hanya dapat memberi skor pada R=1; MI dapat memberi skor kepada peserta eligible dengan prediktor hilang bila auxiliary variables tersedia. MI primer menggunakan 20 dataset imputasi stochastic chained-equation berbasis IterativeImputer BayesianRidge dengan sample_posterior=True. Prediksi dari 20 imputasi dirata-ratakan. Pemetaan kategori valid terdekat dan sifat outcome-blind pada validation/temporal dinyatakan sebagai batas implementasi.",
        182: "Notasi berikut merangkum formulasi yang digunakan. Yᵢ adalah outcome primer peserta i, Xᵢ adalah vektor prediktor, dan Rᵢ = 1 menyatakan panel prediktor primer lengkap. Persamaan ditulis sebagai ringkasan analitis, sedangkan konfigurasi perangkat lunak tersimpan pada artefak rerun.",
        183: "Model primer menggunakan regresi logistik dengan probabilitas outcome dan penalti elastic-net sebagai berikut.",
        184: "(3.1)  logit[P(Yᵢ = 1 | Xᵢ)] = β₀ + Xᵢᵀβ",
        185: "(3.2)  minβ {−ℓ(β; Y, X) + λ[(1 − α)||β||²₂ / 2 + α||β||₁]}",
        186: "Pada Persamaan (3.2), α mengatur campuran penalti L1/L2 dan λ mengatur kekuatan regularisasi. Implementasi scikit-learn menggunakan parameter C yang berbanding terbalik dengan λ.",
        187: "Untuk MI dengan M = 20 imputasi, probabilitas akhir peserta adalah rata-rata probabilitas dari tiap alur imputasi.",
        188: "(3.3)  p̂ᵢ,MI = (1/M) Σᵐ₌₁ᴹ p̂ᵢ^(m)",
        189: "Untuk IPW, bobot stabil diberikan pada complete cases dari peluang completion yang diestimasi pada development.",
        190: "(3.4)  wᵢ = P(R = 1) / P(Rᵢ = 1 | ageᵢ, sexᵢ, raceᵢ), untuk Rᵢ = 1",
        191: "ESS digunakan sebagai diagnostik informasi efektif setelah pembobotan IPW pada complete cases yang menerima prediksi.",
        192: "(3.5)  ESS = [Σᵢ wᵢ]² / Σᵢ wᵢ²",
        197: f"Sumber: metrik yang ditentukan pada {ref('protocol2026')} dan dilaporkan dalam Tahap 9 v3.",
        198: "Evaluasi memisahkan dua populasi: seluruh peserta temporal dengan outcome teramati untuk coverage dan common complete-case temporal subset untuk membandingkan strategi full-predictor pada peserta yang sama. Metrik mencakup coverage, AUROC, AUPRC, Brier score, calibration intercept/slope, sensitivitas, spesifisitas, PPV, NPV, kuintil skor risiko, serta ESS/distribusi bobot IPW. Metrik pada populasi scored tiap strategi bersifat deskriptif ketika cakupan pesertanya berbeda.",
        199: "Bootstrap berstrata 1.000 replikasi menghasilkan IK 95% untuk metrik individual. IK ini bukan uji beda berpasangan; tumpang tindih IK tidak ditafsirkan sebagai kesetaraan, nonsignifikansi, atau superioritas statistik antarmetode.",
        201: "1. Outcome sensitivitas HbA1c ≥6,5% pada cohort tanpa diabetes terlapor.",
        202: "2. Sensitivitas kehamilan ketat yang mengecualikan perempuan usia 20–44 tahun dengan RIDEXPRG ≠ 2.",
        203: "3. IPW-trimmed dengan clipping bobot pada persentil ke-1 dan ke-99 yang telah dipra-spesifikasi dari development.",
        204: "4. Benchmark regresi logistik tanpa regularisasi dan model reduced high-coverage; keduanya tidak dipakai untuk memilih ulang analisis primer berdasarkan temporal test.",
        205: "5. Artefak subgroup tersedia, tetapi tanpa IK bootstrap subgroup atau uji fairness formal; karenanya hasil subgroup tidak dipakai untuk klaim perbedaan kelompok dalam naskah ini.",
        207: "Paket Tahap 9 v3 menyimpan manifest dan hash upstream cohort, metrik primer, bootstrap, ESS, kuintil, sensitivitas kehamilan, outcome sensitivitas, serta benchmark. Naskah ini memakai tabel/grafik paket tersebut secara read-only dan tidak menjalankan ulang cohort maupun model.",
        208: "NHANES adalah data publik terdeidentifikasi. Kebutuhan penetapan etik/administratif institusional tetap mengikuti kebijakan program studi. Analisis tidak mengestimasi prevalensi nasional berbobot, tidak menguji efek kausal, dan tidak menetapkan diagnosis atau keputusan klinis individual.",
        212: "Bab ini mendokumentasikan pelaksanaan yang menghasilkan artefak Tahap 9 v3 dan rancangan pengujian yang menjaga pemisahan pengembangan dari evaluasi temporal. Aktivitas yang masih pending dibatasi pada adjudikasi SLR dan keputusan pembimbing, bukan analisis NHANES.",
        216: "1. Pertanyaan, outcome, cohort, panel kandidat, split waktu, strategi, dan metrik inti telah dikunci dalam protocol analisis v0.2.",
        217: "2. Komponen XPT resmi telah dibaca, dicatat pada manifest, dan diharmonisasi pada lima periode NHANES.",
        218: "3. Cohort serta audit ketersediaan prediktor/recoding telah dibentuk dan diverifikasi melalui artefak rerun.",
        219: "4. Pipeline elastic-net untuk CCA, MI, IPW, IPW-trimmed, dan reduced telah dijalankan pada workflow development yang terkunci.",
        220: "5. Locking validation 2017–Maret 2020 telah memeriksa pipeline; threshold tidak dipilih ulang pada periode temporal.",
        221: "6. Evaluasi temporal Agustus 2021–Agustus 2023, bootstrap, sensitivitas, ESS, dan kuintil risiko telah diringkas pada paket Tahap 9 v3.",
        222: "7. SLR telah mencapai draf-final siap review; adjudikasi eligibility, appraisal, dan batas klaim masih memerlukan keputusan pembimbing.",
        224: "1. Pengujian audit memeriksa komponen XPT, variabel, kode nonrespons, definisi cohort, dan ketersediaan auxiliary variables pada lima periode.",
        225: "2. Pengujian pipeline memastikan preprocessing di-fit pada development dan diterapkan tanpa memakai outcome validation/temporal untuk memilih konfigurasi primer.",
        226: "3. Pengujian strategi membedakan CCA, MI, IPW, IPW-trimmed, dan reduced dengan outcome/model dasar yang dinyatakan; reduced tidak dibaca sebagai head-to-head full-predictor.",
        227: "4. Pengujian temporal melaporkan coverage pada seluruh eligible cohort dan metrik comparative pada common complete-case subset tanpa tuning ulang pada 2021–2023.",
        228: "5. Pengujian pelaporan menyajikan coverage, discrimination, calibration, threshold, kuintil risiko, sensitivitas, dan diagnostik IPW; IK bootstrap diperlakukan sebagai IK metrik individual.",
        229: "Hasil primer, sensitivitas, benchmark, dan pembahasan dipisahkan dalam Bab V. Pemisahan ini mencegah periode temporal dipakai untuk memilih konfigurasi yang tampak paling baik setelah melihat hasilnya.",
        233: "Bab ini menyajikan hasil yang berasal dari paket Tahap 9 rerun v3 dan pembahasan yang dibatasi oleh rancangan evaluasi serta status evidence set SLR.",
        235: "Hasil dipisahkan menurut cohort/split waktu, coverage dan metrik pada populasi yang menerima skor, common complete-case subset, diagnostik IPW/kuintil risiko, serta sensitivitas dan benchmark. Angka berikut tidak membangun ulang cohort atau model.",
        237: "Cohort analitik terdiri dari 24.141 peserta NHANES dewasa tanpa diabetes yang dilaporkan sendiri dengan HbA1c teramati. Outcome primer adalah disglikemia berbasis HbA1c ≥5,7%. Periode Agustus 2021–Agustus 2023 tetap dilabeli evaluasi temporal eksploratori; tidak ada tuning atau pemilihan threshold ulang pada periode ini.",
        239: "Sumber: table_01_cohort_split.csv, paket Tahap 9 rerun v3. Tidak ada rerun cohort pada penyusunan naskah ini.",
        241: "Pada evaluasi temporal eksploratori, MI memberi skor kepada 4.698 dari 4.698 peserta eligible (100,00%). CCA, IPW, dan IPW-trimmed masing-masing memberi skor kepada 3.869 dari 4.698 peserta (82,35%); dalam pipeline ini MI mencakup 829 peserta eligible lebih banyak daripada tiga strategi tersebut. Model reduced memberi skor kepada 4.687 peserta (99,77%). Karena populasi yang menerima skor berbeda, angka AUROC pada tabel berikut tidak digunakan untuk menetapkan strategi yang lebih baik.",
        243: "Sumber: pemisahan layout tanpa perubahan nilai dari table_02_primary_temporal_strategy_scored.csv, paket Tahap 9 rerun v3.",
        245: "Sumber: pemisahan layout tanpa perubahan nilai dari table_02_primary_temporal_strategy_scored.csv. PPV = positive predictive value; NPV = negative predictive value.",
        249: "Sebanyak 3.869 peserta temporal memiliki seluruh prediktor primer dan menjadi populasi yang sama untuk membandingkan strategi. AUROC CCA, MI, IPW, dan IPW-trimmed berada pada rentang 0,7565–0,7566. Interval kepercayaan (IK) bootstrap 95% berasal dari 1.000 replikasi untuk metrik individual; IK ini bukan uji beda berpasangan antarmetode. Oleh karena itu, hasil dilaporkan secara deskriptif tanpa menyatakan kesetaraan atau superioritas statistik.",
        251: "Sumber: pemisahan layout tanpa perubahan nilai dari table_03_primary_common_complete_case.csv. IK = bootstrap metrik individual, bukan uji beda berpasangan.",
        253: "Sumber: pemisahan layout tanpa perubahan nilai dari table_03_primary_common_complete_case.csv.",
        257: "Effective sample size (ESS) IPW adalah 3.862,2 dari 3.869 complete cases (99,83%) dan ESS IPW-trimmed 3.862,3 (99,83%). Bobot IPW berkisar 0,9220–1,1702; trimming persentil ke-1 dan ke-99 membatasi maksimum menjadi 1,1296. Angka ini menunjukkan tidak tampak kehilangan ESS besar pada data ini, tetapi tidak membuktikan asumsi missing at random, positivity, maupun spesifikasi completion model.",
        259: "Sumber: pemisahan layout tanpa perubahan nilai dari table_04_ipw_ess_temporal.csv.",
        261: "Sumber: pemisahan layout tanpa perubahan nilai dari table_04_ipw_ess_temporal.csv.",
        262: "Proporsi outcome meningkat dari kuintil skor risiko terendah ke tertinggi pada seluruh strategi. Sebagai contoh, CCA meningkat dari 3,75% pada Q1 menjadi 54,91% pada Q5, sedangkan MI meningkat dari 4,26% menjadi 53,94%. Nilai ini mendeskripsikan pemeringkatan skor pada populasi yang menerima skor dari strategi masing-masing.",
        264: "Sumber: table_06_risk_quintile_event_rate_temporal.csv. Angka dalam kurung adalah proporsi outcome pada kuintil strategi bersangkutan.",
        268: "Pada sensitivitas kehamilan ketat, perubahan AUROC primer berkisar -0,0003 sampai -0,0006. Benchmark regresi logistik tanpa regularisasi memperlihatkan perubahan AUROC terhadap elastic-net antara -0,00001 dan +0,00052. Analisis tersebut diperlakukan sebagai sensitivitas/benchmark, bukan dasar untuk memilih ulang strategi berdasarkan hasil temporal.",
        270: "Sumber: pemisahan layout tanpa perubahan nilai dari table_05_sensitivity_benchmark.csv.",
        272: "Sumber: pemisahan layout tanpa perubahan nilai dari table_05_sensitivity_benchmark.csv. Outcome ini lebih jarang dan berbeda dari outcome primer.",
        276: "Pembahasan menafsirkan angka Bab V sebagai trade-off yang teramati dalam pipeline ini. Penafsiran memisahkan coverage dari perbandingan pada common subset, serta membatasi penggunaan evidence set SLR sebagai konteks, bukan pembuktian pemenang universal.",
        277: "5.2.1 Pembahasan coverage prediksi",
        278: "Perbedaan paling jelas pada pipeline ini adalah coverage prediksi. MI memberi skor kepada seluruh 4.698 peserta temporal eligible, sedangkan CCA, IPW, dan IPW-trimmed hanya memberi skor kepada 3.869 complete cases. Karena IPW tidak mengisi prediktor yang hilang, coverage-nya pada panel yang sama tidak diharapkan melampaui CCA. Model reduced mendekati coverage MI, tetapi memakai panel prediktor berbeda sehingga berfungsi sebagai benchmark informasi-versus-coverage, bukan pembandingan murni CCA–MI–IPW.",
        279: "5.2.2 Pembahasan diskriminasi, kalibrasi, dan IPW",
        280: "Pada common complete-case subset, AUROC full-predictor berada pada rentang sempit 0,7565–0,7566 secara numerik. Hasil ini tidak mendukung pernyataan kesetaraan, superioritas, atau tidak adanya perbedaan statistik karena bootstrap yang tersedia memberikan IK metrik individual, bukan uji beda berpasangan. Calibration slope berada dekat 1, tetapi intercept tetap negatif dan tidak ada recalibration temporal. ESS IPW yang mendekati jumlah complete cases serta bobot yang tidak ekstrem merupakan diagnostik deskriptif; keduanya tidak membuktikan MAR, positivity, spesifikasi completion model, atau hilangnya selection.",
        281: "5.2.3 Konteks hasil terhadap SLR",
        282: f"Temuan coverage konsisten secara konseptual dengan evidence set SLR: restriction complete record/complete monitor dapat mengubah siapa yang menerima prediksi, sedangkan MI dapat mempertahankan peserta dengan prediktor hilang bila auxiliary information dan workflow mendukung. Studi applied memberi contoh MICE, selection akibat kelengkapan data, kalibrasi, serta later-cycle/temporal validation; studi metodologis menekankan compatibility, pooling, selection, dan nesting validation ({ref('desilva2021')}; {ref('cichosz2025')}; {ref('bi2026')}; {ref('fan2026')}; {ref('vergouw2010')}; {ref('zhao2017')}; {ref('mertens2020')}; {ref('musoro2014')}; {ref('marshall2009')}; {ref('kastner2026')}). Namun, evidence set tidak menyediakan pembuktian bahwa MI, CCA, atau IPW selalu unggul. Karena SLR masih {SLR_STATUS}, gap dan konteks dibatasi pada record yang telah dinilai.",
        283: "5.2.4 Keterbatasan",
        284: "1. Evaluasi temporal Agustus 2021–Agustus 2023 bersifat eksploratori, bukan holdout konfirmatori; tidak ada tuning baru pada periode tersebut, tetapi hasil tetap memerlukan replikasi/validasi berikutnya.",
        285: "2. IK bootstrap adalah IK metrik individual, bukan uji beda berpasangan. Hasil tidak mendukung klaim superioritas, kesetaraan, atau nonsignifikansi statistik antarmetode.",
        286: "3. MI memakai pendekatan praktis untuk pemetaan kategori hasil imputasi. MAR dan spesifikasi model imputasi tidak dapat dibuktikan hanya dari data ini.",
        287: "4. IPW tidak memberi skor pada peserta dengan prediktor hilang. ESS dan distribusi bobot tidak membuktikan positivity, MAR, atau menghapus kemungkinan selection.",
        288: "5. Analisis tidak mengestimasi prevalensi nasional berbobot, tidak menguji kausalitas, dan tidak menetapkan diagnosis/utility klinis individual. Artefak subgroup tidak digunakan untuk klaim fairness/perbedaan kelompok tanpa IK atau uji formal.",
        289: "6. SLR tetap draft-final pending supervisor adjudication. O03 hanya mengarsipkan 200/223 hasil; citation chaining supplementary/capped; 271 unresolved access bukan exclusion; 12 unresolved eligibility, kebijakan preprint, timing/leakage, provenance delta, dan 45 historical applied record not_appraised masih memerlukan keputusan pembimbing.",
        293: "Bab ini merangkum empat kesimpulan yang langsung ditopang oleh hasil Bab V serta empat saran yang mengikuti batas rancangan NHANES dan SLR.",
        295: "Kesimpulan berikut menyatakan temuan dalam ruang lingkup pipeline dan evaluasi temporal eksploratori ini.",
        296: "1. Pada evaluasi temporal eksploratori, MI memberi skor kepada 4.698/4.698 peserta eligible (100,00%), sedangkan CCA, IPW, dan IPW-trimmed memberi skor kepada 3.869/4.698 peserta (82,35%). Perbedaan paling jelas pada pipeline ini adalah coverage prediksi.",
        297: "2. Pada common complete-case temporal subset (n=3.869), AUROC CCA, MI, IPW, dan IPW-trimmed berada pada rentang 0,7565–0,7566. Karena IK bootstrap bukan uji beda berpasangan, hasil tidak dipakai untuk menyatakan kesetaraan atau superioritas statistik.",
        298: "3. ESS IPW mendekati jumlah complete cases dan trimming menghasilkan metrik yang sangat mirip dalam data ini. Diagnostik bobot tersebut tidak membuktikan asumsi missingness/positivity atau menghilangkan kemungkinan selection.",
        299: "4. Evidence set SLR draf-final mendukung gap desain empiris terbatas: belum ditemukan dalam record yang dinilai perbandingan langsung CCA–MI–IPW dengan seluruh elemen target skripsi. Pernyataan ini tidak menyatakan tidak ada studi serupa di seluruh literatur dan tetap menunggu adjudikasi pembimbing.",
        301: "Saran berikut diturunkan dari keterbatasan NHANES, evaluasi temporal, dan status SLR; tidak menambahkan klaim hasil baru.",
        302: "1. Lakukan adjudikasi pembimbing untuk SLR, terutama unresolved eligibility, stopping rule historical, kebijakan preprint, timing/leakage, provenance delta, serta ruang lingkup CHARMS/PROBAST.",
        303: "2. Bila diperlukan inferensi perbedaan antarmetode, gunakan analisis ketidakpastian atau uji berpasangan yang tepat; analisis tersebut tidak tersedia pada IK bootstrap metrik individual saat ini.",
        304: "3. Pertimbangkan replikasi temporal/eksternal, calibration updating yang dipra-spesifikasi, target survei berbobot yang terpisah, serta subgroup/fairness analysis dengan ketidakpastian yang memadai tanpa memakai temporal test untuk memilih ulang konfigurasi.",
        305: "4. Pertahankan pelaporan coverage, discrimination, calibration, metrik threshold, kuintil risiko, sensitivitas, dan diagnostik IPW sebagai dimensi yang saling melengkapi dalam versi akhir.",
        343: "Lampiran A. Jejak artefak, manifest, dan status audit",
        344: "Lampiran ini mencatat artefak read-only yang dipakai untuk revisi, termasuk path hasil NHANES, manifest, paket SLR, dan status audit. Tidak ada raw export, ledger, manifest sumber, hasil Tahap 9 v3, atau proposal Word sumber yang diubah oleh run revisi ini.",
        345: "Tabel Lampiran A.1 Artefak sumber, path, dan batas penggunaan pada draf revisi",
        346: "Sumber: laporan validasi input revisi ini; status SLR tetap draft-final locked pending supervisor adjudication.",
        347: "Lampiran B. Register pertanyaan, keputusan, dan adjudikasi pembimbing",
        348: "Kolom berikut diisi pembimbing dengan keputusan, komentar, dan bukti/arah revisi. Kolom kosong bukan persetujuan; register ini tidak menggantikan ledger atau adjudikasi resmi paket SLR.",
        349: "Tabel Lampiran B.1 Register keputusan dan adjudikasi pembimbing",
        350: "Sumber: register review draf ini, diselaraskan dengan item pending pada paket supervisor review SLR.",
    }


def reference_texts() -> list[str]:
    return [entry["full"] for entry in REFERENCES]


def core_reference_dois() -> list[str]:
    return [
        "10.1371/journal.pone.0250832",
        "10.3389/fendo.2026.1905144",
        "10.3390/biomedinformatics5010001",
        "10.1038/s44324-025-00091-0",
        "10.1136/bmjopen-2025-115135",
        "10.4239/wjd.122555",
        "10.1186/1471-2288-10-81",
        "10.1002/wics.1402",
        "10.1002/bimj.201800289",
        "10.1186/1471-2288-14-116",
        "10.1186/1471-2288-9-57",
        "10.1186/s12874-026-02790-8",
    ]


def format_file_parts(path: Path) -> dict[str, str]:
    """Hashes of package parts that define document appearance, not body text."""
    wanted = {
        "word/styles.xml",
        "word/theme/theme1.xml",
        "word/numbering.xml",
        "word/settings.xml",
        "word/fontTable.xml",
        "word/webSettings.xml",
    }
    with zipfile.ZipFile(path) as archive:
        names = [
            name
            for name in archive.namelist()
            if name in wanted or name.startswith("word/header") or name.startswith("word/footer")
        ]
        return {name: hash_bytes(archive.read(name)) for name in sorted(names)}


def xml_element_hash(element) -> str:
    return hash_bytes(element.xml.encode("utf-8"))


def document_format_snapshot(path: Path) -> dict[str, Any]:
    document = Document(path)
    reference_end = 307 + len(reference_texts())
    sections = []
    for section in document.sections:
        sections.append(
            {
                "start_type": str(section.start_type),
                "page_width": section.page_width,
                "page_height": section.page_height,
                "top_margin": section.top_margin,
                "bottom_margin": section.bottom_margin,
                "left_margin": section.left_margin,
                "right_margin": section.right_margin,
                "header_distance": section.header_distance,
                "footer_distance": section.footer_distance,
                "header_text": [paragraph.text for paragraph in section.header.paragraphs],
                "footer_text": [paragraph.text for paragraph in section.footer.paragraphs],
            }
        )
    table_geometry = []
    for table in document.tables:
        table_geometry.append(
            {
                "style": table.style.name,
                "rows": len(table.rows),
                "columns": len(table.columns),
                "tbl_pr_hash": xml_element_hash(table._tbl.tblPr),
                "cell_property_hashes": [
                    [xml_element_hash(cell._tc.tcPr) if cell._tc.tcPr is not None else None for cell in row.cells]
                    for row in table.rows
                ],
            }
        )
    return {
        "paragraph_count": len(document.paragraphs),
        "paragraph_style_sequence": [paragraph.style.name for paragraph in document.paragraphs],
        "reference_paragraph_ppr_hashes": [
            xml_element_hash(paragraph._p.pPr) if paragraph._p.pPr is not None else None
            for paragraph in document.paragraphs[307:reference_end]
        ],
        "reference_run_rpr_hashes": [
            xml_element_hash(paragraph.runs[0]._r.rPr)
            if paragraph.runs and paragraph.runs[0]._r.rPr is not None
            else None
            for paragraph in document.paragraphs[307:reference_end]
        ],
        "table_count": len(document.tables),
        "table_geometry": table_geometry,
        "unformatted_table_geometry": [
            geometry
            for table_number, geometry in enumerate(table_geometry, start=1)
            if table_number not in TABLE_FORMAT_SPECS
        ],
        "derived_table_format_checks": derived_table_format_checks(document),
        "inline_shape_count": len(document.inline_shapes),
        "sections": sections,
        "format_parts": format_file_parts(path),
    }


def source_text_snapshot(document: Document) -> dict[str, Any]:
    return {
        "paragraphs": [(paragraph.text, paragraph.style.name) for paragraph in document.paragraphs],
        "tables": [
            [[cell.text for cell in row.cells] for row in table.rows]
            for table in document.tables
        ],
    }


def preserved_run_properties(paragraph) -> Any:
    for run in paragraph.runs:
        if run._r.rPr is not None:
            return deepcopy(run._r.rPr)
    return None


def replace_paragraph_text(paragraph, text: str) -> None:
    """Replace text without changing paragraph properties or its first run format."""
    r_pr = preserved_run_properties(paragraph)
    paragraph.clear()  # preserves the paragraph's pPr/style/alignment/spacing
    run = paragraph.add_run(text)
    if r_pr is not None:
        run._r.insert(0, r_pr)


def replace_cell_text(cell, text: str) -> None:
    """Replace a table cell's visible text while retaining its original properties."""
    first = cell.paragraphs[0]
    replace_paragraph_text(first, text)
    for extra in list(cell.paragraphs[1:]):
        extra._element.getparent().remove(extra._element)


def apply_table_text(table, values: list[list[str]], table_number: int) -> None:
    if len(values) != len(table.rows) or any(len(row) != len(table.columns) for row in values):
        raise ValueError(
            f"Table {table_number} geometry does not match revision mapping: "
            f"template={len(table.rows)}x{len(table.columns)}, replacement={len(values)}x"
            f"{len(values[0]) if values else 0}"
        )
    for row, replacement_row in zip(table.rows, values):
        for cell, value in zip(row.cells, replacement_row):
            replace_cell_text(cell, value)


def replace_references(document: Document) -> None:
    # The template allocates 34 legacy reference paragraphs (308–341). Reuse
    # exactly those paragraphs so the page/section structure remains intact.
    reference_paragraph_numbers = list(range(308, 342))
    values = reference_texts()
    if len(values) > len(reference_paragraph_numbers):
        raise ValueError("Reference list exceeds the protected template allocation")
    # Paragraph 308 is a legacy reference paragraph with the required hanging
    # indent, 1.0 spacing, and justified alignment. Paragraphs added during a
    # prior append did not inherit that pPr, so all derived references use this
    # legacy reference format consistently.
    legacy_reference_ppr = deepcopy(document.paragraphs[307]._p.pPr)
    legacy_reference_rpr = preserved_run_properties(document.paragraphs[307])
    if legacy_reference_ppr is None:
        raise ValueError("Legacy reference paragraph has no paragraph properties")
    for number, value in zip(reference_paragraph_numbers, values):
        paragraph = document.paragraphs[number - 1]
        replace_paragraph_text(paragraph, value)
        if paragraph._p.pPr is not None:
            paragraph._p.remove(paragraph._p.pPr)
        paragraph._p.insert(0, deepcopy(legacy_reference_ppr))
        # Remove direct run formatting inherited from append-era paragraphs
        # (e.g., explicit non-italic text) so every entry also inherits the
        # legacy reference typeface exactly as paragraph 308 does.
        for run in paragraph.runs:
            if run._r.rPr is not None:
                run._r.remove(run._r.rPr)
            if legacy_reference_rpr is not None:
                run._r.insert(0, deepcopy(legacy_reference_rpr))
    for number in reference_paragraph_numbers[len(values) :]:
        replace_paragraph_text(document.paragraphs[number - 1], "")


def verify_template_anchors(document: Document) -> None:
    expected = {
        4: TITLE,
        5: "PROPOSAL SKRIPSI",
        27: "ABSTRAK",
        50: "BAB I",
        105: "BAB II",
        140: "BAB III",
        210: "BAB IV",
        231: "BAB V",
        291: "BAB VI",
        307: "DAFTAR PUSTAKA",
        342: "LAMPIRAN",
    }
    if len(document.paragraphs) != 350 or len(document.tables) != 20 or len(document.inline_shapes) != 8:
        raise ValueError(
            f"Unexpected revision template geometry: paragraphs={len(document.paragraphs)}, "
            f"tables={len(document.tables)}, figures={len(document.inline_shapes)}"
        )
    mismatches = [
        f"p{number}: {document.paragraphs[number - 1].text!r}"
        for number, expected_text in expected.items()
        if document.paragraphs[number - 1].text != expected_text
    ]
    if mismatches:
        raise ValueError("Template anchors changed unexpectedly: " + "; ".join(mismatches))


def revise_docx(source: Path, output: Path) -> dict[str, Any]:
    """Make a derivative DOCX by replacing in-place proposal text only."""
    shutil.copy2(source, output)
    document = Document(output)
    verify_template_anchors(document)
    before = source_text_snapshot(document)

    for number, text in revised_paragraphs().items():
        replace_paragraph_text(document.paragraphs[number - 1], text)

    for table_number, values in build_method_tables().items():
        apply_table_text(document.tables[table_number - 1], values, table_number)
    replace_references(document)
    format_derived_tables(document)

    # Save through a temporary sibling to make the target replacement atomic.
    with tempfile.NamedTemporaryFile(suffix=".docx", prefix=".revised_thesis_", dir=output.parent, delete=False) as handle:
        temp_path = Path(handle.name)
    try:
        document.save(temp_path)
        os.replace(temp_path, output)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    reopened = Document(output)
    return {
        "before": before,
        "paragraph_count": len(reopened.paragraphs),
        "table_count": len(reopened.tables),
        "inline_shape_count": len(reopened.inline_shapes),
    }


def validate_input_integrity() -> dict[str, Any]:
    checks: list[dict[str, str]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "result": "pass" if passed else "fail", "detail": detail})

    required = [
        SOURCE_PROPOSAL,
        PREVIOUS_MARKDOWN,
        PREVIOUS_DOCX,
        RESULT_NARRATIVE,
        RESULT_MANIFEST,
        PROTOCOL,
        SLR_MANIFEST,
        SUPERVISOR_MANIFEST,
        CORE_PAPERS,
    ]
    add("required_sources_exist", all(path.is_file() for path in required), "; ".join(str(path) for path in required))

    try:
        source_document = Document(SOURCE_PROPOSAL)
        verify_template_anchors(source_document)
        add(
            "source_proposal_opens_as_latest_template",
            True,
            "350 paragraphs; 20 tables; 8 inline figures; used read-only as the DOCX layout/template source",
        )
    except Exception as error:  # pragma: no cover - retained as audit evidence
        add("source_proposal_opens_as_latest_template", False, repr(error))

    for label, directory, manifest_path in (
        ("slr_final_manifest", SLR_DIR, SLR_MANIFEST),
        ("supervisor_packet_manifest", SUPERVISOR_DIR, SUPERVISOR_MANIFEST),
    ):
        try:
            manifest = read_json(manifest_path)
            mismatches = []
            for entry in manifest["files"]:
                candidate = directory / entry["path"]
                if not candidate.is_file() or candidate.stat().st_size != entry["bytes"] or file_hash(candidate) != entry["sha256"]:
                    mismatches.append(entry["path"])
            add(
                label,
                not mismatches,
                f"verified={len(manifest['files']) - len(mismatches)}/{len(manifest['files'])}; mismatches={mismatches or 'none'}",
            )
        except Exception as error:  # pragma: no cover
            add(label, False, repr(error))

    try:
        result_manifest = read_json(RESULT_MANIFEST)
        source_mismatches = []
        for label, entry in result_manifest["source_files"].items():
            candidate = Path(entry["path"])
            if not candidate.is_file() or file_hash(candidate) != entry["sha256"]:
                source_mismatches.append(label)
        actual_files = {path.name for path in RESULT_DIR.iterdir() if path.is_file()}
        expected_files = set(result_manifest["files"])
        add(
            "nhanes_v3_manifest_and_upstream_hashes",
            not source_mismatches and actual_files == expected_files,
            f"upstream_mismatches={source_mismatches or 'none'}; missing={sorted(expected_files - actual_files)}; extra={sorted(actual_files - expected_files)}",
        )
    except Exception as error:  # pragma: no cover
        add("nhanes_v3_manifest_and_upstream_hashes", False, repr(error))

    try:
        manifest = read_json(SLR_MANIFEST)
        expected_counts = {
            "include_applied": 70,
            "include_methodological": 59,
            "unresolved_eligibility": 12,
            "unresolved_access": 271,
            "background_only": 17,
            "exclude": 23,
        }
        ledger = read_csv(SLR_DIR / "final_draft_decision_ledger.csv")
        actual_counts = dict(Counter(row["draft_final_decision"] for row in ledger))
        add(
            "slr_status_and_headline_counts",
            manifest.get("status") == SLR_STATUS and manifest.get("decision_counts") == expected_counts and actual_counts == expected_counts,
            f"status={manifest.get('status')}; ledger_rows={len(ledger)}; counts={actual_counts}",
        )
    except Exception as error:  # pragma: no cover
        add("slr_status_and_headline_counts", False, repr(error))

    try:
        core_text = CORE_PAPERS.read_text(encoding="utf-8")
        missing = [doi for doi in core_reference_dois() if doi not in core_text]
        add(
            "core_references_are_in_included_verified_list",
            not missing,
            f"verified core DOI entries={len(core_reference_dois()) - len(missing)}/{len(core_reference_dois())}; missing={missing or 'none'}",
        )
    except Exception as error:  # pragma: no cover
        add("core_references_are_in_included_verified_list", False, repr(error))

    source_hashes = {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path): file_hash(path) for path in required if path.is_file()}
    return {
        "run_id": RUN_ID,
        "validated_at_utc": utc_now(),
        "source_proposal_sha256": file_hash(SOURCE_PROPOSAL),
        "checks": checks,
        "all_checks_pass": all(check["result"] == "pass" for check in checks),
        "source_hashes": source_hashes,
        "slr_status": SLR_STATUS,
        "nhanes_reporting_version": read_json(RESULT_MANIFEST).get("reporting_version"),
    }


def manuscript_markdown(data: dict[str, list[dict[str, str]]]) -> str:
    """Render the complete Markdown revision from the same content used in DOCX."""
    p = revised_paragraphs()
    tables = build_method_tables()
    result_tables = build_result_markdown_tables(data)
    references = "\n".join(f"{index}. {entry['full']}" for index, entry in enumerate(REFERENCES, 1))
    return f"""# {TITLE}

**{DOCUMENT_STATUS}**  
**Tanggal run:** {BUILD_DATE}  
**Mahasiswa:** Muhamad Al Fariz (2023071028)  
**Status SLR:** `{SLR_STATUS}`  
**Kontrol dokumen:** Markdown dan DOCX ini ialah artefak turunan baru. Proposal Word sumber, raw NHANES, hasil Tahap 9 v3, raw SLR, ledger, dan manifest sumber dibaca tanpa perubahan.

---

# ABSTRAK

{p[28]}

{p[29]}

---

# DAFTAR ISI

Struktur naskah mengikuti template sumber: Bab I Pendahuluan; Bab II Tinjauan Pustaka; Bab III Metode Penelitian; Bab IV Perencanaan; Bab V Hasil dan Pembahasan; Bab VI Penutup; Daftar Pustaka; dan Lampiran. Daftar isi, daftar gambar, dan daftar tabel pada DOCX mengikuti layout template sumber dan dapat diperbarui di Microsoft Word setelah review.

# DAFTAR GAMBAR

1. Gambar 3.1 Rancangan pembagian temporal.  
2. Gambar 3.2 Perbandingan strategi analitik.  
3. Gambar 3.3 Kerangka evaluasi setiap strategi.  
4. Gambar 4.1 Tahapan pelaksanaan penelitian.  
5. Gambar 5.1 Cakupan prediksi pada evaluasi temporal eksploratori.  
6. Gambar 5.2 AUROC pada common complete-case subset.  
7. Gambar 5.3 Proporsi outcome menurut kuintil skor risiko.  
8. Gambar 5.4 Kestabilan AUROC pada sensitivitas dan benchmark.

# DAFTAR TABEL

Tabel 1.1 sampai Tabel 5.6b serta Tabel Lampiran A.1 dan B.1 dicantumkan pada lokasi pembahasannya. Versi DOCX mempertahankan daftar tabel template sumber agar layout/style tidak dirombak secara global.

---

# BAB I PENDAHULUAN

{p[52]}

## 1.1 Latar Belakang Masalah

{p[54]}

{p[55]}

{p[56]}

{p[57]}

{p[58]}

{p[59]}

{p[60]}

**Tabel 1.1 Kesenjangan pelaporan data prediktor hilang dan implikasi rancangan penelitian**

{markdown_table(tables[1][0], tables[1][1:])}

*{p[62]}*

## 1.2 Identifikasi Masalah

{p[64]}

{p[65]}

{p[66]}

{p[67]}

{p[68]}

{p[69]}

{p[70]}

{p[71]}

{p[72]}

{p[73]}

{p[74]}

{p[75]}

{p[76]}

{p[77]}

## 1.3 Tujuan Penelitian

{p[79]}

{p[80]}

{p[81]}

{p[82]}

{p[83]}

## 1.4 Manfaat Penelitian

{p[85]}

{p[86]}

{p[87]}

{p[88]}

{p[89]}

{p[90]}

## 1.5 Kebaruan

{p[92]}

{p[93]}

{p[94]}

{p[95]}

{p[96]}

## 1.6 Kerangka Penulisan

{p[98]}

{p[99]}

{p[100]}

{p[101]}

{p[102]}

{p[103]}

---

# BAB II TINJAUAN PUSTAKA

{p[107]}

## 2.1 Pencapaian Terdahulu dan Sintesis SLR

{p[109]}

{p[110]}

**Tabel 2.1 Studi included/terverifikasi yang paling relevan dengan rancangan skripsi**

{markdown_table(tables[2][0], tables[2][1:])}

*{p[112]}*

{p[113]}

## 2.2 Tinjauan Teoritis

### 2.2.1 Disglikemia dan HbA1c

{p[116]}

{p[117]}

### 2.2.2 NHANES sebagai Sumber Data

{p[119]}

{p[120]}

### 2.2.3 Prediction Model dan Evaluasi Temporal

{p[122]}

{p[123]}

### 2.2.4 Data Prediktor Hilang dan Complete-Case Analysis

{p[125]}

{p[126]}

### 2.2.5 Multiple Imputation

{p[128]}

{p[129]}

### 2.2.6 Inverse-Probability Weighting

{p[131]}

{p[132]}

### 2.2.7 Perbandingan Strategi

**Tabel 2.2 Karakteristik strategi penanganan prediktor hilang yang digunakan pada pipeline**

{markdown_table(tables[3][0], tables[3][1:])}

*{p[135]}*

### 2.2.8 Coverage, Diskriminasi, Kalibrasi, dan Metrik Threshold

{p[137]}

{p[138]}

{p[139]}

---

# BAB III METODE PENELITIAN

{p[142]}

## 3.1 Paradigma Penelitian

{p[144]}

{p[145]}

{p[146]}

{p[147]}

{p[148]}

## 3.2 Metode Penelitian

### 3.2.1 Studi Literatur

{p[151]}

{p[152]}

### 3.2.2 Sumber Data dan Komponen

{p[154]}

**Tabel 3.1 Komponen NHANES dan perannya**

{markdown_table(tables[4][0], tables[4][1:])}

*{p[156]}*

### 3.2.3 Definisi Cohort dan Outcome

{p[158]}

{p[159]}

**Tabel 3.2 Audit cohort per split waktu**

{markdown_table(tables[5][0], tables[5][1:])}

*{p[161]}*

{p[162]}

### 3.2.4 Harmonisasi dan Panel Prediktor

{p[164]}

**Tabel 3.3 Panel prediktor dan aturan harmonisasi**

{markdown_table(tables[6][0], tables[6][1:])}

*{p[166]}*

### 3.2.5 Pembagian Temporal dan Penguncian Keputusan

![Gambar 3.1 Rancangan pembagian temporal.](../proposal_assets/temporal_split.png)

{p[170]}

{p[171]}

### 3.2.6 Model Prediksi Primer

{p[173]}

{p[174]}

### 3.2.7 Strategi Penanganan Data Hilang

![Gambar 3.2 Perbandingan strategi analitik.](../proposal_assets/strategies.png)

**Tabel 3.4 Definisi operasional strategi**

{markdown_table(tables[7][0], tables[7][1:])}

*{p[179]}*

{p[180]}

### 3.2.8 Formulasi Analitis

{p[182]}

{p[183]}

```text
{p[184]}
{p[185]}
```

{p[186]}

{p[187]}

```text
{p[188]}
```

{p[189]}

```text
{p[190]}
```

{p[191]}

```text
{p[192]}
```

### 3.2.9 Evaluasi Kinerja

![Gambar 3.3 Kerangka evaluasi setiap strategi.](../proposal_assets/evaluation.png)

**Tabel 3.5 Metrik evaluasi**

{markdown_table(tables[8][0], tables[8][1:])}

*{p[197]}*

{p[198]}

{p[199]}

### 3.2.10 Analisis Sensitivitas

{p[201]}

{p[202]}

{p[203]}

{p[204]}

{p[205]}

### 3.2.11 Reproduksibilitas, Etika, dan Batas Klaim

{p[207]}

{p[208]}

---

# BAB IV PERENCANAAN

{p[212]}

## 4.1 Langkah-Langkah Penelitian

![Gambar 4.1 Tahapan pelaksanaan penelitian.](../proposal_assets/workflow.png)

{p[216]}

{p[217]}

{p[218]}

{p[219]}

{p[220]}

{p[221]}

{p[222]}

## 4.2 Rancangan Pengujian

{p[224]}

{p[225]}

{p[226]}

{p[227]}

{p[228]}

{p[229]}

---

# BAB V HASIL DAN PEMBAHASAN

{p[233]}

## 5.1 Hasil

{p[235]}

### 5.1.1 Cohort analitik dan pembagian waktu

{p[237]}

**Tabel 5.1 Ringkasan cohort analitik per split waktu**

{result_tables['cohort']}

*{p[239]}*

### 5.1.2 Coverage dan metrik temporal

{p[241]}

**Tabel 5.2a Coverage, event, dan metrik utama pada populasi yang menerima skor**

{result_tables['scored_a']}

*{p[243]}*

**Tabel 5.2b Metrik threshold dan kalibrasi pada populasi yang menerima skor**

{result_tables['scored_b']}

*{p[245]}*

![Gambar 5.1 Cakupan prediksi pada evaluasi temporal eksploratori.](../tahap9_hasil_rerun_20261003_v3/figure_01_coverage_temporal.png)

### 5.1.3 Common complete-case temporal subset

{p[249]}

**Tabel 5.3a Diskriminasi dan Brier score pada common complete-case temporal subset**

{result_tables['common_a']}

*{p[251]}*

**Tabel 5.3b Kalibrasi dan metrik threshold pada common complete-case temporal subset**

{result_tables['common_b']}

*{p[253]}*

![Gambar 5.2 AUROC pada common complete-case subset (n=3.869) dengan IK bootstrap 95%; IK adalah IK metrik individual, bukan uji beda berpasangan.](../tahap9_hasil_rerun_20261003_v3/figure_02_auroc_common_complete_case.png)

### 5.1.4 Diagnostik IPW dan kuintil risiko

{p[257]}

**Tabel 5.4a Effective sample size IPW pada evaluasi temporal**

{result_tables['ess_a']}

*{p[259]}*

**Tabel 5.4b Distribusi bobot IPW pada evaluasi temporal**

{result_tables['ess_b']}

*{p[261]}*

{p[262]}

**Tabel 5.5 Peserta dan proporsi outcome menurut kuintil skor risiko temporal**

{result_tables['quintiles']}

*{p[264]}*

![Gambar 5.3 Proporsi outcome HbA1c ≥5,7% menurut kuintil skor risiko per strategi.](../tahap9_hasil_rerun_20261003_v3/figure_03_risk_quintile_event_rate.png)

### 5.1.5 Sensitivitas dan benchmark

{p[268]}

**Tabel 5.6a AUROC primer, sensitivitas kehamilan ketat, dan benchmark tanpa regularisasi**

{result_tables['sensitivity_a']}

*{p[270]}*

**Tabel 5.6b Outcome sensitivitas HbA1c ≥6,5%**

{result_tables['sensitivity_b']}

*{p[272]}*

![Gambar 5.4 Kestabilan AUROC pada sensitivitas dan benchmark; garis 0 pada panel kanan berarti tidak ada perubahan terhadap primer.](../tahap9_hasil_rerun_20261003_v3/figure_04_robustness_auroc.png)

## 5.2 Pembahasan

{p[276]}

### 5.2.1 Pembahasan coverage prediksi

{p[278]}

### 5.2.2 Pembahasan diskriminasi, kalibrasi, dan IPW

{p[280]}

### 5.2.3 Konteks hasil terhadap SLR

{p[282]}

### 5.2.4 Keterbatasan

{p[284]}

{p[285]}

{p[286]}

{p[287]}

{p[288]}

{p[289]}

---

# BAB VI PENUTUP

{p[293]}

## 6.1 Kesimpulan

{p[295]}

{p[296]}

{p[297]}

{p[298]}

{p[299]}

## 6.2 Saran

{p[301]}

{p[302]}

{p[303]}

{p[304]}

{p[305]}

---

# DAFTAR PUSTAKA

*Catatan: daftar ini hanya memuat sumber yang dikutip dalam draf revisi. Dua belas paper akademik tambahan berasal dari daftar core paper yang berstatus included dan full-text legal terverifikasi; SLR itu sendiri masih menunggu adjudikasi pembimbing.*

{references}

---

# LAMPIRAN

## Lampiran A. Jejak artefak, manifest, dan status audit

{p[344]}

**Tabel Lampiran A.1 Artefak sumber, path, dan batas penggunaan pada draf revisi**

{markdown_table(tables[19][0], tables[19][1:])}

*{p[346]}*

## Lampiran B. Register pertanyaan, keputusan, dan adjudikasi pembimbing

{p[348]}

**Tabel Lampiran B.1 Register keputusan dan adjudikasi pembimbing**

{markdown_table(tables[20][0], tables[20][1:])}

*{p[350]}*

---

**Pernyataan kontrol dokumen:** Draf ini dibuat pada run `{RUN_ID}`. Ia tidak mengubah proposal Word sumber, raw NHANES, hasil Tahap 9 v3, raw SLR, ledger, atau manifest sumber. Lihat `{AUDIT_NAME}`, `{CHANGELOG_NAME}`, `{FORMAT_CHECK_NAME}`, dan `{VALIDATION_NAME}` untuk jejak revisi dan validasi.
"""


def audit_document(source_hash: str) -> str:
    """Audit required by the revision brief, based on the latest DOCX source."""
    return f"""# Audit revisi naskah

**Run:** `{RUN_ID}`  
**Tanggal:** {BUILD_DATE}  
**Sumber DOCX yang diaudit (read-only):** `{SOURCE_PROPOSAL}`  
**SHA-256 sumber sebelum revisi:** `{source_hash}`

## Ruang lingkup audit

Audit dilakukan terhadap proposal Word terbaru yang telah memuat tambahan Bab V–VI sebelumnya (350 paragraf, 20 tabel, dan 8 gambar inline). Audit menandai placeholder, teks berorientasi rencana/masa depan, instruksi penulisan, konten ganda akibat append-only, serta informasi SLR/referensi yang perlu diselaraskan. Tidak ada sumber yang diubah saat audit.

## Peta masalah dan tindakan revisi

| Lokasi pada sumber | Masalah yang ditemukan | Tindakan pada draf revisi baru | Sumber bukti yang dipakai |
| --- | --- | --- | --- |
| Sampul, p5 | Label masih `PROPOSAL SKRIPSI`. | Diganti di tempat yang sama menjadi label draf skripsi lengkap siap review; style dan layout cover dipertahankan. | Template proposal Word terbaru. |
| ABSTRAK, p28–29 | Deskripsi metode masih memakai “akan”; belum memuat hasil utama, status SLR, dan batas bootstrap. | Abstrak diganti secara utuh sesudah seluruh Bab I–VI diselesaikan; memuat tujuan, metode yang telah dijalankan, hasil utama, kesimpulan, dan status SLR pending adjudication. | Tahap 9 v3; protocol; SLR final-draft. |
| 1.1, p58–60 | Audit/model/evaluasi ditulis sebagai rencana; gap belum dibatasi dengan evidence set final-draft. | Dikonversi menjadi pelaksanaan yang telah selesai; gap dibatasi pada record yang telah dinilai. | `protocol_analisis.md`; `narrative_synthesis_draft_final.md`; supervisor packet. |
| 1.2–1.5, p64–96 | Rumusan masalah/tujuan/batasan/kebaruan masih sebagian proposal-oriented dan tidak sepenuhnya selaras dengan hasil v3. | Dirapikan menjadi pertanyaan serta tujuan yang dapat dijawab oleh coverage, common subset, diagnostik IPW, sensitivitas, dan SLR; tidak ada klaim studi pertama. | Tahap 9 v3; protocol; gap/batas klaim SLR. |
| 1.6, p103 | “Bab VI akan …” adalah orientasi masa depan. | Diganti dengan fungsi Bab VI yang sudah ada pada naskah lengkap. | Struktur template dan draf lengkap sebelumnya. |
| Bab II, p107–113 | Tinjauan masih berupa daftar sumber awal, termasuk metadata/claim lama yang tidak seluruhnya berasal dari core included list. | Diubah menjadi sintesis dua stream applied/metodologis; sumber lama yang tidak diperlukan dihapus dari daftar pustaka revisi. | SLR final-draft; core-paper list; supervisor packet. |
| Tabel 2.1 | 12 artikel lama tidak selaras dengan pilihan 12 paper included/legal-full-text-verified untuk review pembimbing. | Semua isi sel diganti di tempat dengan 6 applied dan 6 methodological core paper, mencakup CCA, MI, dan IPW. Geometri/format tabel dipertahankan. | `paper_rujukan_inti_untuk_pembimbing.md`. |
| Bab II, p119–138 dan Tabel 2.2 | Teori belum memisahkan coverage, diskriminasi, kalibrasi, dan batas MI/IPW secara konsisten dengan protocol/SLR. | Disintesis ulang; IPW dan CCA tidak dikalahkan oleh MI secara naratif; reduced dinyatakan benchmark. | Protocol; Vergouw, Zhao & Long, Mertens, Musoro, Marshall, Kästner (core list). |
| 3.2.1, p151–152 | Menyebut Google Scholar sebagai sumber yang “akan” dipakai; tidak merekam amendemen OpenAlex. | Diganti: PubMed, Scopus, IEEE Xplore, OpenAlex; Google Scholar G01–G03 superseded_not_run; O03 200/223 dan 23 bukan exclusion. | `02_metode_pencarian_dan_amendemen.md`; PRISMA summary. |
| Bab III, p154–180 | Data, cohort, split, model, dan strategi banyak memakai kalimat rencana. | Diubah ke metode yang telah dijalankan; outcome/predictor/anti-leakage/MI/IPW/trim/reduced dicocokkan dengan protocol. | `protocol_analisis.md`; Tahap 9 v3. |
| Persamaan 3.1–3.5, p182–192 | Hanya label persamaan; merupakan placeholder isi analitis. | Diganti di tempat dengan notasi/proposisi tekstual lengkap tanpa mengubah style paragraf sumber. | Protocol analisis. |
| Tabel 3.1–3.5 | Memuat “rencana”, “akan dicatat”, dan interpretasi subgroup yang berpotensi lebih kuat dari hasil tersedia. | Isi teks sel diganti tanpa mengubah border, ukuran, kolom, font, atau style; subgroup dibatasi sebagai artefak tanpa klaim fairness. | Protocol; Tahap 9 v3. |
| Bab III, p199–208 | Bootstrap dan sensitivitas ditulis sebagai aktivitas masa depan; survey-weighted target belum dibedakan dari analisis primer. | Dikonversi ke pelaksanaan/limitasi nyata: 1.000 bootstrap individual; sensitivitas yang tersedia; tidak ada inferensi survei primer. | Protocol; Tahap 9 v3. |
| Bab IV, p212–229 | Seluruh langkah berbentuk perencanaan masa depan. | Dipertahankan sebagai struktur Bab IV, tetapi isi diganti menjadi status pelaksanaan dan rancangan pengujian yang telah digunakan. | Protocol; Tahap 9 v3; SLR final-draft. |
| 5.1, p235 | Placeholder “Bagian hasil akan memuat …”; hasil sebelumnya ditambahkan setelah placeholder. | Placeholder diganti di tempat dengan pengantar hasil; bagian 5.1.1–5.1.5 yang sudah ada menjadi satu-satunya konten hasil, tanpa tambahan ganda. | Tahap 9 v3. |
| 5.2, p276 | Placeholder “Pembahasan akan …”. | Diganti di tempat dengan pengantar pembahasan; empat subbagian diberi judul/isi sesuai struktur yang diminta. | Tahap 9 v3; SLR final-draft; supervisor packet. |
| 5.2.1–5.2.4 | Judul/substansi belum sepenuhnya sesuai struktur target dan perlu batas klaim eksplisit. | Ditata sebagai coverage; diskriminasi/kalibrasi/IPW; konteks SLR; keterbatasan. Tidak ada klaim kausal, diagnosis, MAR/positivity terbukti, atau superiority/equivalence statistik. | Tahap 9 v3; protocol; SLR narrative/gap notes. |
| Bab VI, p293, p295, p301 | Pengantar, kesimpulan, dan saran masih placeholder/masa depan sebelum append. | Semua diganti di tempat; 6.1 berisi tepat empat butir kesimpulan dan 6.2 tepat empat butir saran yang ditopang hasil/limitasi. | Tahap 9 v3; protocol; SLR pending register. |
| Daftar pustaka, p308–341 | Referensi sumber proposal, penambahan append, dan metadata lama menimbulkan potensi ganda/tidak dikutip. | Diganti dengan satu daftar sumber yang benar-benar dikutip; 12 referensi akademik baru dicek terhadap core included list. Sisa slot template dikosongkan, tidak dihapus, agar struktur/layout template tetap. | Core-paper list; source template; artefak proyek. |
| Lampiran A, p343–346 dan Tabel 19 | Jejak artefak belum memuat manifest/status audit secara eksplisit. | Diperjelas dengan path hasil, manifest, paket SLR, status audit, dan batas read-only. | Result manifest; SLR/supervisor manifests. |
| Lampiran B, p347–350 dan Tabel 20 | Register hanya penanda umum. | Diperbarui menjadi register keputusan/adjudikasi yang melacak batas SLR, klaim Bab V, referensi, dan struktur draf. | Supervisor approval items/register. |

## Temuan terkait SLR yang harus dipertahankan

1. Statusnya tetap `{SLR_STATUS}`, bukan review final, adjudikasi pembimbing, atau independent second review.
2. Evidence layer berisi 70 `include_applied`, 59 `include_methodological`, 12 `unresolved_eligibility`, dan 271 `unresolved_access`; record unresolved tidak diperlakukan sebagai inclusion/exclusion.
3. OpenAlex O03 hanya mengarsipkan 200/223 hasil; 23 yang tidak diperoleh tidak dideduplikasi maupun disaring.
4. Citation chaining bersifat supplementary/capped; tidak ada klaim pencarian exhaustif.
5. Appraisal CHARMS/PROBAST adalah signalling draf; 45 historical applied record tetap `not_appraised`.

## Kriteria akhir audit

Revisi baru harus tidak lagi memuat placeholder/penanda rencana lama di Bab V dan Bab VI; tidak menggandakan hasil karena append-only sebelumnya; dan tidak memakai kata/metode berorientasi masa depan secara keliru pada Bab III–IV. Pemeriksaan tersebut dicatat pada `{VALIDATION_NAME}`.
"""


def changelog_document(source_hash_before: str, source_hash_after: str) -> str:
    source_unchanged = "ya" if source_hash_before == source_hash_after else "TIDAK"
    return f"""# Change log revisi skripsi

**Run:** `{RUN_ID}`  
**Tanggal:** {BUILD_DATE}  
**Status keluaran:** `{DOCUMENT_STATUS}`

## Kontrol sumber

- Proposal Word sumber: `{SOURCE_PROPOSAL}`
- SHA-256 sebelum build: `{source_hash_before}`
- SHA-256 sesudah build: `{source_hash_after}`
- Proposal Word sumber tidak berubah: **{source_unchanged}**.
- Raw NHANES, hasil Tahap 9 v3, raw SLR, ledger, dan manifest sumber hanya dibaca.

## Ringkasan perubahan substansi

| Bagian | Perubahan pada draf baru | Sumber bukti |
| --- | --- | --- |
| Sampul dan abstrak | Label proposal diganti menjadi draf skripsi lengkap; abstrak direvisi terakhir agar memuat metode yang telah dijalankan, hasil utama, kesimpulan, serta status SLR pending. | Proposal template; Tahap 9 v3; protocol; SLR. |
| Bab I | Latar belakang, masalah, tujuan, manfaat, batasan, dan kebaruan diperbarui; gap dibatasi pada evidence set yang dinilai, tanpa klaim studi pertama. | SLR final-draft, supervisor packet, protocol. |
| Bab II | Diubah dari daftar artikel menjadi sintesis literatur. Tabel 2.1 memakai 12 core paper included/legal-full-text-verified: 6 applied dan 6 methodological, dengan CCA, MI, dan IPW terwakili. | Core-paper list; narrative synthesis; methodology/gap packet. |
| Bab III | Semua metode berorientasi rencana dikonversi menjadi metode yang dijalankan; OpenAlex menggantikan Google Scholar secara transparan; cohort/strategi/split/bootstrapping/sensitivitas/batas klaim diselaraskan dengan protocol. | Protocol; SLR search amendment; Tahap 9 v3. |
| Tabel 3.1–3.5 dan persamaan | Isi direvisi di tempat tanpa perubahan format tabel untuk menghapus “akan/rencana”; label persamaan kosong diganti formulasi tekstual. | Protocol analisis. |
| Bab IV | Struktur `PERENCANAAN` dipertahankan sesuai template, tetapi isi menyatakan status pelaksanaan yang sudah selesai dan item yang masih pending pembimbing. | Protocol; Tahap 9 v3; SLR final-draft. |
| Bab V | Placeholder 5.1 dan 5.2 diganti di tempat. Satu set hasil 5.1.1–5.1.5 dipertahankan tanpa duplikasi; klaim konsisten dengan Tahap 9 v3. | Tabel/gambar/narasi Tahap 9 v3. |
| Bab VI | Placeholder pengantar/kesimpulan/saran diganti di tempat. Ditulis 4 kesimpulan dan 4 saran tanpa klaim baru. | Tahap 9 v3; keterbatasan protocol/SLR. |
| Daftar pustaka | Referensi ganda/usang dari proposal dan append terdahulu diganti dengan daftar yang dikutip. Referensi akademik yang ditambahkan berasal dari core included list; artefak proyek dipertahankan sebagai sumber angka/metode. | Core-paper list; source template; manifests. |
| Lampiran | Lampiran A memetakan artefak, path, manifest, dan status audit. Lampiran B menjadi register keputusan/adjudikasi pembimbing. | Result manifest; SLR package; supervisor packet. |

## Perubahan format dan struktur

- DOCX baru adalah salinan turunan dari proposal Word terbaru, bukan overwrite proposal.
- Tidak ada heading, style, section, margin, ukuran halaman, header/footer, page break, format caption, atau format gambar yang dirancang ulang.
- Semua penggantian isi memakai paragraph/table cell yang sudah ada pada template; tidak dibuat tabel/gambar baru pada run ini.
- Empat grafik Tahap 9 v3 yang telah ada pada template dipertahankan sebagai embedded image; nilai Tabel 5.1–5.6b tidak diubah.
- Atas permintaan pengguna, Tabel 5.1–5.6b serta dua tabel lampiran yang merupakan objek append lama dinormalkan secara lokal: lebar kolom penuh, grid/cell width sinkron, header abu-abu sesuai tabel lama, border tipis, alignment, dan ukuran teks konsisten. Isi sel, jumlah baris/kolom, dan nilai hasil tidak diubah.
- Semua entri daftar pustaka aktif diseragamkan ke format referensi lama p308 (hanging indent, spasi 1,0, spacing after, dan justified alignment); ini memperbaiki tiga paragraf append lama yang sebelumnya tidak mewarisi format tersebut.
- Daftar isi/daftar tabel/daftar gambar template dipertahankan untuk menghindari pemformatan ulang global. Setelah perubahan review disetujui, field/manual list dapat diperbarui dari Microsoft Word sesuai template kampus.

## Bagian yang tetap pending keputusan pembimbing

1. Adjudikasi 12 `unresolved_eligibility`, 271 `unresolved_access`, stopping rule historical, dan kebijakan preprint SLR.
2. Audit timing/leakage/provenance untuk record tertentu serta status 45 historical applied record `not_appraised`.
3. Konfirmasi batas gap/kebaruan, label evaluasi temporal eksploratori, dan pembacaan IK bootstrap sebagai metrik individual.
4. Keputusan apakah analisis berpasangan/ketidakpastian tambahan, replikasi eksternal, calibration updating, atau subgroup/fairness analysis diperlukan sebelum final.
5. Pembaruan field daftar isi/daftar tabel/daftar gambar pada Word dilakukan setelah review konten agar page number tidak menjadi artefak sementara.

## Artefak terkait

- `{MARKDOWN_NAME}` — naskah revisi lengkap Markdown.
- `{DOCX_NAME}` — naskah revisi lengkap DOCX, berbasis template proposal sumber.
- `{AUDIT_NAME}` — audit placeholder, konflik, dan tindakan revisi.
- `{FORMAT_CHECK_NAME}` — pembandingan format/layout source vs DOCX turunan.
- `{VALIDATION_NAME}` dan `{VALIDATION_JSON_NAME}` — hasil validasi akhir.
"""


def make_format_report(source_snapshot: dict[str, Any], output_snapshot: dict[str, Any]) -> tuple[dict[str, Any], str]:
    part_mismatches = {
        name: {"source": source_snapshot["format_parts"].get(name), "output": output_snapshot["format_parts"].get(name)}
        for name in sorted(set(source_snapshot["format_parts"]) | set(output_snapshot["format_parts"]))
        if source_snapshot["format_parts"].get(name) != output_snapshot["format_parts"].get(name)
    }
    checks = {
        "section_properties_identical": source_snapshot["sections"] == output_snapshot["sections"],
        "paragraph_count_identical": source_snapshot["paragraph_count"] == output_snapshot["paragraph_count"],
        "paragraph_style_sequence_identical": source_snapshot["paragraph_style_sequence"] == output_snapshot["paragraph_style_sequence"],
        "table_count_identical": source_snapshot["table_count"] == output_snapshot["table_count"],
        "unmodified_table_geometry_and_properties_identical": source_snapshot["unformatted_table_geometry"] == output_snapshot["unformatted_table_geometry"],
        "derived_table_format_matches_user_requested_readability_layout": all(output_snapshot["derived_table_format_checks"].values()),
        "inline_figure_count_identical": source_snapshot["inline_shape_count"] == output_snapshot["inline_shape_count"],
        "styles_theme_headers_footers_parts_identical": not part_mismatches,
        "bibliography_entries_follow_legacy_reference_format": all(
            value == source_snapshot["reference_paragraph_ppr_hashes"][0]
            for value in output_snapshot["reference_paragraph_ppr_hashes"]
        ) and all(
            value == source_snapshot["reference_run_rpr_hashes"][0]
            for value in output_snapshot["reference_run_rpr_hashes"]
        ),
    }
    report = f"""# Format preservation check

**Run:** `{RUN_ID}`  
**Template source:** `{SOURCE_PROPOSAL}`  
**DOCX turunan:** `{DOCX_NAME}`

## Hasil pembandingan

| Pemeriksaan | Hasil | Keterangan |
| --- | --- | --- |
| Section break, ukuran halaman, margin, header distance, footer distance, header/footer text | {'PASS' if checks['section_properties_identical'] else 'FAIL'} | Source dan output dibandingkan pada setiap section. |
| Jumlah paragraf | {'PASS' if checks['paragraph_count_identical'] else 'FAIL'} | Source={source_snapshot['paragraph_count']}; output={output_snapshot['paragraph_count']}. |
| Urutan style paragraf | {'PASS' if checks['paragraph_style_sequence_identical'] else 'FAIL'} | Tidak ada paragraf baru/hapus; teks diganti dalam paragraph template yang sudah ada. |
| Jumlah tabel | {'PASS' if checks['table_count_identical'] else 'FAIL'} | Source={source_snapshot['table_count']}; output={output_snapshot['table_count']}. |
| Geometri/style/property tabel yang tidak ditargetkan (Tabel 1–8) | {'PASS' if checks['unmodified_table_geometry_and_properties_identical'] else 'FAIL'} | Baris, kolom, style, table properties, dan cell properties dipertahankan. |
| Layout tabel hasil/lampiran yang ditargetkan (Tabel 9–20) | {'PASS' if checks['derived_table_format_matches_user_requested_readability_layout'] else 'FAIL'} | Lebar penuh 14 cm, fixed layout, lebar grid/cell sinkron, header abu-abu template, border tipis, alignment, dan ukuran teks divalidasi. |
| Jumlah gambar inline | {'PASS' if checks['inline_figure_count_identical'] else 'FAIL'} | Source={source_snapshot['inline_shape_count']}; output={output_snapshot['inline_shape_count']}. |
| styles/theme/numbering/settings/header/footer package parts | {'PASS' if checks['styles_theme_headers_footers_parts_identical'] else 'FAIL'} | Member ZIP format dibandingkan dengan hash. |
| Format entri daftar pustaka | {'PASS' if checks['bibliography_entries_follow_legacy_reference_format'] else 'FAIL'} | Seluruh entri aktif p308–p{307 + len(reference_texts())} mengikuti format referensi lama p308: hanging indent, spasi 1,0, spacing after, justified alignment, dan format run/typeface warisan yang sama. |

## Koreksi format lokal yang disengaja

Tidak ada perubahan format/layout global. Perubahan dibatasi pada **isi teks** di paragraf, isi sel tabel, dan daftar pustaka yang sudah tersedia pada template. Secara khusus, tabel hasil dan lampiran yang ditambahkan pada fase append (Tabel 9–20) dinormalkan atas permintaan pengguna: lebar kolom diperlebar dan disinkronkan agar kata tidak terpecah, header biru diubah ke abu-abu `E7E6E6` sesuai tabel lama, border disamakan, dan alignment/ukuran teks dibuat konsisten. Nilai, baris, kolom, serta jumlah tabel tidak berubah. Entri daftar pustaka aktif juga mengikuti format referensi lama p308. Bila Word memperbarui metadata internal saat membuka/menyimpan, metadata tersebut tidak dipakai sebagai indikator format.

## Detail perbedaan package part

```json
{json.dumps(part_mismatches, ensure_ascii=False, indent=2)}
```

## Ringkasan teknis

```json
{json.dumps(checks, ensure_ascii=False, indent=2)}
```
"""
    return checks, report


def media_hashes(path: Path) -> set[str]:
    with zipfile.ZipFile(path) as archive:
        return {
            hash_bytes(archive.read(name))
            for name in archive.namelist()
            if name.startswith("word/media/")
        }


def output_body_text(document: Document, start_marker: str, end_marker: str) -> str:
    starts = [index for index, paragraph in enumerate(document.paragraphs) if paragraph.text == start_marker]
    ends = [index for index, paragraph in enumerate(document.paragraphs) if paragraph.text == end_marker]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise ValueError(f"Could not isolate section {start_marker!r} to {end_marker!r}")
    return "\n".join(paragraph.text for paragraph in document.paragraphs[starts[0] : ends[0]])


def check_manifest(output_dir: Path) -> tuple[bool, list[str]]:
    manifest = read_json(output_dir / MANIFEST_NAME)
    mismatches = []
    for entry in manifest["files"]:
        path = output_dir / entry["path"]
        if not path.is_file() or path.stat().st_size != entry["bytes"] or file_hash(path) != entry["sha256"]:
            mismatches.append(entry["path"])
    return not mismatches, mismatches


def validate_output(
    output_dir: Path,
    input_validation: dict[str, Any],
    source_hash_before: str,
    source_format: dict[str, Any],
    output_format: dict[str, Any],
    format_checks: dict[str, Any],
) -> dict[str, Any]:
    checks: list[dict[str, str]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "result": "pass" if passed else "fail", "detail": detail})

    docx_path = output_dir / DOCX_NAME
    markdown_path = output_dir / MARKDOWN_NAME
    source_hash_after = file_hash(SOURCE_PROPOSAL)
    add(
        "source_proposal_not_modified",
        source_hash_before == source_hash_after,
        f"before={source_hash_before}; after={source_hash_after}",
    )
    add("input_integrity_all_pass", input_validation["all_checks_pass"], "all read-only source/manifests passed before drafting")

    try:
        with zipfile.ZipFile(docx_path) as archive:
            bad_member = archive.testzip()
        output_document = Document(docx_path)
        add(
            "docx_opens_and_zip_is_valid",
            bad_member is None,
            f"zip_bad_member={bad_member}; paragraphs={len(output_document.paragraphs)}; tables={len(output_document.tables)}; figures={len(output_document.inline_shapes)}",
        )
    except Exception as error:  # pragma: no cover
        output_document = None
        add("docx_opens_and_zip_is_valid", False, repr(error))

    add(
        "format_preservation_checks_pass",
        all(format_checks.values()),
        json.dumps(format_checks, ensure_ascii=False),
    )

    if output_document is not None:
        result_text = output_body_text(output_document, "BAB V", "BAB VI")
        conclusion_text = output_body_text(output_document, "BAB VI", "DAFTAR PUSTAKA")
        method_text = output_body_text(output_document, "BAB III", "BAB IV") + "\n" + output_body_text(output_document, "BAB IV", "BAB V")
        banned_result = [
            pattern
            for pattern in (r"\bTODO\b", r"\bTBD\b", r"\bplaceholder\b", "Bagian hasil akan", "Pembahasan akan", "Kesimpulan akan", "Saran akan", r"\bnantinya\b")
            if re.search(pattern, result_text + "\n" + conclusion_text, flags=re.IGNORECASE)
        ]
        add(
            "no_placeholder_or_legacy_writing_instruction_in_results_conclusion",
            not banned_result,
            f"matches={banned_result or 'none'}",
        )
        future_terms = re.findall(r"\b(?:akan|nantinya)\b", method_text, flags=re.IGNORECASE)
        add(
            "no_incorrect_future_oriented_method_language",
            not future_terms,
            f"future_terms={future_terms or 'none'}",
        )
        required_headings = [
            "5.1.1 Cohort analitik dan pembagian waktu",
            "5.1.2 Coverage dan kinerja pada populasi yang menerima skor",
            "5.1.3 Perbandingan pada common complete-case temporal subset",
            "5.1.4 Diagnostik IPW dan kuintil skor risiko",
            "5.1.5 Analisis sensitivitas dan benchmark",
            "5.2.1 Pembahasan coverage prediksi",
            "5.2.2 Pembahasan diskriminasi, kalibrasi, dan IPW",
            "5.2.3 Konteks hasil terhadap SLR",
            "5.2.4 Keterbatasan",
            "6.1 Kesimpulan",
            "6.2 Saran",
        ]
        heading_counts = {heading: sum(paragraph.text == heading for paragraph in output_document.paragraphs) for heading in required_headings}
        add(
            "required_results_and_closure_structure_once_only",
            all(count == 1 for count in heading_counts.values()),
            json.dumps(heading_counts, ensure_ascii=False),
        )
        source_document = Document(SOURCE_PROPOSAL)
        result_tables_unchanged = [
            [[cell.text for cell in row.cells] for row in source_document.tables[index].rows]
            == [[cell.text for cell in row.cells] for row in output_document.tables[index].rows]
            for index in range(8, 18)
        ]
        add(
            "nhanes_tables_5_1_to_5_6b_exactly_preserved",
            all(result_tables_unchanged),
            f"matching_tables={sum(result_tables_unchanged)}/10",
        )
        expected_result_tables = expected_nhanes_docx_tables(load_result_data())
        artifact_table_matches = [
            [[cell.text for cell in row.cells] for row in output_document.tables[index].rows] == expected
            for index, expected in zip(range(8, 18), expected_result_tables)
        ]
        add(
            "nhanes_tables_5_1_to_5_6b_match_v3_csv_artifacts",
            all(artifact_table_matches),
            f"exact_artifact_matches={sum(artifact_table_matches)}/10",
        )
        required_captions = [
            "Tabel 5.1", "Tabel 5.2a", "Tabel 5.2b", "Tabel 5.3a", "Tabel 5.3b", "Tabel 5.4a", "Tabel 5.4b", "Tabel 5.5", "Tabel 5.6a", "Tabel 5.6b",
            "Gambar 5.1", "Gambar 5.2", "Gambar 5.3", "Gambar 5.4",
        ]
        caption_counts = {caption: sum(caption in paragraph.text for paragraph in output_document.paragraphs) for caption in required_captions}
        add(
            "nhanes_caption_set_once_only",
            all(count == 1 for count in caption_counts.values()),
            json.dumps(caption_counts, ensure_ascii=False),
        )
        source_figures = {file_hash(path) for path in RESULT_DIR.glob("figure_*.png")}
        embedded = media_hashes(docx_path)
        add(
            "four_nhanes_v3_figures_embedded_with_exact_hashes",
            len(source_figures) == 4 and source_figures <= embedded,
            f"exact_matches={len(source_figures & embedded)}/4; total_embedded_media={len(embedded)}",
        )

    markdown = markdown_path.read_text(encoding="utf-8")
    required_markdown_sections = [
        "# ABSTRAK",
        "# BAB I PENDAHULUAN",
        "# BAB II TINJAUAN PUSTAKA",
        "# BAB III METODE PENELITIAN",
        "# BAB IV PERENCANAAN",
        "# BAB V HASIL DAN PEMBAHASAN",
        "# BAB VI PENUTUP",
        "# DAFTAR PUSTAKA",
        "# LAMPIRAN",
    ]
    missing_sections = [item for item in required_markdown_sections if item not in markdown]
    add("markdown_complete_required_structure", not missing_sections, f"missing={missing_sections or 'none'}")
    add(
        "markdown_slr_status_and_counts",
        all(item in markdown for item in (SLR_STATUS, "70 studi applied", "59 studi metodologis", "12 unresolved eligibility", "271 unresolved access", "200 dari 223")),
        "status/counts/OpenAlex limit present",
    )

    bibliography = markdown.split("# DAFTAR PUSTAKA", 1)[1].split("# LAMPIRAN", 1)[0]
    body = markdown.split("# DAFTAR PUSTAKA", 1)[0]
    missing_intext = [entry["key"] for entry in REFERENCES if entry["token"] not in body]
    missing_bibliography = [entry["key"] for entry in REFERENCES if entry["full"] not in bibliography]
    bibliography_norm = [clean_text(entry["full"]).casefold() for entry in REFERENCES]
    add(
        "all_in_text_citations_have_bibliography_entries",
        not missing_intext and not missing_bibliography and len(bibliography_norm) == len(set(bibliography_norm)),
        f"missing_intext={missing_intext or 'none'}; missing_bibliography={missing_bibliography or 'none'}; duplicates={len(bibliography_norm) - len(set(bibliography_norm))}",
    )
    core_text = CORE_PAPERS.read_text(encoding="utf-8")
    core_missing = [doi for doi in core_reference_dois() if doi not in bibliography or doi not in core_text]
    add(
        "all_new_academic_references_are_from_core_included_list",
        not core_missing,
        f"core_DOI_matches={len(core_reference_dois()) - len(core_missing)}/{len(core_reference_dois())}; missing={core_missing or 'none'}",
    )

    manifest_pass, manifest_mismatches = check_manifest(output_dir)
    add(
        "derived_output_manifest_hashes",
        manifest_pass,
        f"mismatches={manifest_mismatches or 'none'}",
    )
    return {
        "run_id": RUN_ID,
        "validated_at_utc": utc_now(),
        "input_validation_all_checks_pass": input_validation["all_checks_pass"],
        "format_snapshot_source": {
            "paragraphs": source_format["paragraph_count"],
            "tables": source_format["table_count"],
            "figures": source_format["inline_shape_count"],
        },
        "format_snapshot_output": {
            "paragraphs": output_format["paragraph_count"],
            "tables": output_format["table_count"],
            "figures": output_format["inline_shape_count"],
        },
        "checks": checks,
        "all_checks_pass": all(check["result"] == "pass" for check in checks),
    }


def validation_markdown(validation: dict[str, Any]) -> str:
    lines = [
        "# Laporan validasi akhir",
        "",
        f"**Run:** `{RUN_ID}`  ",
        f"**Tanggal:** {BUILD_DATE}  ",
        f"**Status keseluruhan:** {'PASS' if validation['all_checks_pass'] else 'FAIL'}",
        "",
        "| Pemeriksaan | Hasil | Detail |",
        "| --- | --- | --- |",
    ]
    for check in validation["checks"]:
        lines.append(f"| {check['check']} | **{check['result'].upper()}** | {md_escape(check['detail'])} |")
    lines.extend(
        [
            "",
            "## Ringkasan artefak",
            "",
            f"- Markdown: `{MARKDOWN_NAME}`",
            f"- DOCX: `{DOCX_NAME}`",
            f"- Audit: `{AUDIT_NAME}`",
            f"- Change log: `{CHANGELOG_NAME}`",
            f"- Format preservation: `{FORMAT_CHECK_NAME}`",
            f"- Validasi terstruktur: `{VALIDATION_JSON_NAME}`",
            f"- Manifest keluaran: `{MANIFEST_NAME}`",
            "",
            "## Batas yang tetap berlaku",
            "",
            f"SLR tetap `{SLR_STATUS}`. Hasil temporal 2021–2023 tetap eksploratori. IK bootstrap adalah IK metrik individual, bukan uji beda berpasangan. Validasi ini tidak mengubah batas substansi tersebut.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_manifest(output_dir: Path, source_hash: str) -> dict[str, Any]:
    # Excluding the manifest itself and final validation reports avoids recursive
    # self-hashing while still hashing all principal deliverables.
    excluded = {MANIFEST_NAME, VALIDATION_NAME, VALIDATION_JSON_NAME}
    files = [
        {
            "path": str(path.relative_to(output_dir)),
            "sha256": file_hash(path),
            "bytes": path.stat().st_size,
        }
        for path in sorted(output_dir.rglob("*"))
        if path.is_file() and path.name not in excluded
    ]
    manifest = {
        "run_id": RUN_ID,
        "created_at_utc": utc_now(),
        "status": "derived_complete_thesis_draft_ready_for_supervisor_review",
        "document_status": DOCUMENT_STATUS,
        "source_proposal": str(SOURCE_PROPOSAL),
        "source_proposal_sha256": source_hash,
        "slr_status": SLR_STATUS,
        "raw_exports_modified": False,
        "nhanes_results_modified": False,
        "raw_slr_modified": False,
        "slr_ledger_modified": False,
        "slr_manifest_modified": False,
        "proposal_word_modified": False,
        "new_database_search_performed": False,
        "new_citation_chaining_performed": False,
        "independent_second_review_claimed": False,
        "files": files,
    }
    (output_dir / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def readme_document() -> str:
    return f"""# Draf skripsi lengkap siap review pembimbing

- **Run:** `{RUN_ID}`
- **Tanggal:** {BUILD_DATE}
- **Status:** `{DOCUMENT_STATUS}`
- **SLR:** `{SLR_STATUS}`; bukan adjudikasi final dan bukan independent second review.
- **NHANES:** angka, tabel, dan gambar berasal dari Tahap 9 rerun v3; tidak ada rerun analisis pada run ini.
- **Template DOCX:** proposal Word terbaru disalin lalu direvisi di tempat pada salinan baru; proposal sumber tidak ditimpa.

## Artefak utama

1. `{MARKDOWN_NAME}` — naskah revisi lengkap dalam Markdown.
2. `{DOCX_NAME}` — naskah revisi lengkap DOCX dengan style/layout template sumber.
3. `{AUDIT_NAME}` — audit placeholder, TODO/masa depan, duplikasi, dan konflik sumber.
4. `{CHANGELOG_NAME}` — perubahan per bagian dan keputusan pembimbing yang masih pending.
5. `{FORMAT_CHECK_NAME}` — pembandingan format/layout source vs output.
6. `{VALIDATION_NAME}` dan `{VALIDATION_JSON_NAME}` — laporan validasi akhir.
7. `{MANIFEST_NAME}` — checksum artefak keluaran utama.
"""


def run(output_dir: Path = OUTPUT) -> Path:
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite an existing derived output: {output_dir}")

    input_validation = validate_input_integrity()
    if not input_validation["all_checks_pass"]:
        failed = [check["check"] for check in input_validation["checks"] if check["result"] != "pass"]
        raise ValueError(f"Input integrity validation failed: {failed}")

    source_hash_before = file_hash(SOURCE_PROPOSAL)
    source_format = document_format_snapshot(SOURCE_PROPOSAL)
    result_data = load_result_data()
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_", dir=output_dir.parent))
    try:
        markdown_path = stage_dir / MARKDOWN_NAME
        docx_path = stage_dir / DOCX_NAME
        markdown_path.write_text(manuscript_markdown(result_data), encoding="utf-8")
        revise_docx(SOURCE_PROPOSAL, docx_path)
        output_format = document_format_snapshot(docx_path)
        format_checks, format_report = make_format_report(source_format, output_format)
        source_hash_after = file_hash(SOURCE_PROPOSAL)

        (stage_dir / AUDIT_NAME).write_text(audit_document(source_hash_before), encoding="utf-8")
        (stage_dir / CHANGELOG_NAME).write_text(
            changelog_document(source_hash_before, source_hash_after), encoding="utf-8"
        )
        (stage_dir / FORMAT_CHECK_NAME).write_text(format_report, encoding="utf-8")
        (stage_dir / "README.md").write_text(readme_document(), encoding="utf-8")
        (stage_dir / INPUT_VALIDATION_NAME).write_text(
            json.dumps(input_validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        write_manifest(stage_dir, source_hash_before)
        validation = validate_output(
            stage_dir,
            input_validation,
            source_hash_before,
            source_format,
            output_format,
            format_checks,
        )
        (stage_dir / VALIDATION_NAME).write_text(validation_markdown(validation), encoding="utf-8")
        (stage_dir / VALIDATION_JSON_NAME).write_text(
            json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if not validation["all_checks_pass"]:
            failed = [check["check"] for check in validation["checks"] if check["result"] != "pass"]
            raise ValueError(f"Output validation failed: {failed}")
        stage_dir.replace(output_dir)
    except BaseException:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return output_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build a dated derived thesis-review package")
    parser.add_argument(
        "--run-id",
        default=RUN_ID,
        help="new output-folder and filename stem; source artifacts are never overwritten",
    )
    arguments = parser.parse_args()
    print(run(configure_run_id(arguments.run_id)))
