#!/usr/bin/env python3
"""Repair layout only for the newly appended proposal content.

The first eight tables and all paragraphs before the appended Bab V block are
treated as protected legacy content.  This script only changes presentation of
the 12 newly added tables/captions/notes: explicit borders, TNR 9 pt table text,
consistent widths, spacing, and clean source-note wording.
"""

from __future__ import annotations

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
from docx.shared import Pt


ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = ROOT.parent / "proposal_Skripsi_Muhamad Al Fariz_NHANES_Missingness.docx"
LEGACY_TABLE_COUNT = 8
FIRST_APPENDED_HEADING = "5.1.1 Cohort analitik dan pembagian waktu"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_protected_content(doc: Document) -> dict[str, Any]:
    start = next(index for index, paragraph in enumerate(doc.paragraphs) if paragraph.text == FIRST_APPENDED_HEADING)
    return {
        "protected_paragraphs": [(p.text, p.style.name) for p in doc.paragraphs[:start]],
        "legacy_tables": [
            (t.style.name, [[cell.text for cell in row.cells] for row in t.rows])
            for t in doc.tables[:LEGACY_TABLE_COUNT]
        ],
        "headers": [[p.text for p in section.header.paragraphs] for section in doc.sections],
        "footers": [[p.text for p in section.footer.paragraphs] for section in doc.sections],
        "sections": len(doc.sections),
    }


def set_table_borders(table, color: str = "000000", size: str = "6") -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = qn(f"w:{edge}")
        element = borders.find(tag)
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)
    shading.set(qn("w:val"), "clear")


def set_cell_margins(cell, top: int = 50, start: int = 65, bottom: int = 50, end: int = 65) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        element = tc_mar.find(qn(f"w:{side}"))
        if element is None:
            element = OxmlElement(f"w:{side}")
            tc_mar.append(element)
        element.set(qn("w:w"), str(value))
        element.set(qn("w:type"), "dxa")


def set_cell_width(cell, cm: float) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_width = tc_pr.find(qn("w:tcW"))
    if tc_width is None:
        tc_width = OxmlElement("w:tcW")
        tc_pr.append(tc_width)
    tc_width.set(qn("w:w"), str(round(cm * 567)))
    tc_width.set(qn("w:type"), "dxa")


def set_fixed_layout(table) -> None:
    tbl_pr = table._tbl.tblPr
    layout = tbl_pr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    table.autofit = False


WIDTHS_CM = {
    9: [2.7, 2.4, 2.95, 2.95, 2.95],
    10: [1.55, 2.05, 1.35, 1.0, 1.35, 1.45, 1.45, 1.45],
    11: [1.65, 1.75, 1.75, 1.1, 1.1, 2.1, 2.1],
    12: [1.5, 1.3, 3.2, 1.6, 1.5, 1.5],
    13: [1.7, 2.6, 2.3, 2.0, 2.0],
    14: [2.0, 4.0, 3.5, 3.0],
    15: [2.0, 2.1, 2.1, 2.1, 2.1, 2.1],
    16: [1.8, 2.3, 2.3, 2.3, 2.3, 2.3],
    17: [1.6, 2.0, 2.7, 2.0, 2.7, 2.0],
    18: [1.8, 3.5, 3.1, 3.2],
    19: [4.6, 3.3, 5.7],
    20: [1.0, 7.1, 2.4, 3.1],
}


def is_numeric_table(table_index: int) -> bool:
    return 9 <= table_index <= 18


def format_appended_table(table, index: int) -> None:
    widths = WIDTHS_CM[index]
    if len(widths) != len(table.columns):
        raise ValueError(f"Unexpected column count in new table {index}")
    table.style = "Normal Table"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_fixed_layout(table)
    set_table_borders(table)
    for row_index, row in enumerate(table.rows):
        for column_index, cell in enumerate(row.cells):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            set_cell_width(cell, widths[column_index])
            if row_index == 0:
                set_cell_shading(cell, "D9EAF7")
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.0
                if row_index == 0:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                elif index == 19:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                elif index == 20:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if column_index in (0, 2) else WD_ALIGN_PARAGRAPH.LEFT
                else:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if column_index == 0 else WD_ALIGN_PARAGRAPH.CENTER
                for run in paragraph.runs:
                    run.font.name = "Times New Roman"
                    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
                    run.font.size = Pt(9)
                    run.bold = row_index == 0


def clean_note_text(text: str) -> str:
    replacements = {
        "Sumber: `table_01_cohort_split.csv`, paket Tahap 9 rerun v3. Tabel ditambahkan tanpa membangun ulang cohort.": "Sumber: table_01_cohort_split.csv, paket Tahap 9 rerun v3. Tabel ditambahkan tanpa membangun ulang cohort.",
        "Sumber: split layout dari `table_02_primary_temporal_strategy_scored.csv`, paket Tahap 9 rerun v3.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_02_primary_temporal_strategy_scored.csv, paket Tahap 9 rerun v3.",
        "Sumber: split layout dari `table_02_primary_temporal_strategy_scored.csv`. PPV = positive predictive value; NPV = negative predictive value.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_02_primary_temporal_strategy_scored.csv. PPV = positive predictive value; NPV = negative predictive value.",
        "Sumber: split layout dari `table_03_primary_common_complete_case.csv`. IK = bootstrap metrik individual, bukan uji beda berpasangan.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_03_primary_common_complete_case.csv. IK = bootstrap metrik individual, bukan uji beda berpasangan.",
        "Sumber: split layout dari `table_03_primary_common_complete_case.csv`.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_03_primary_common_complete_case.csv.",
        "Sumber: split layout dari `table_04_ipw_ess_temporal.csv`.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_04_ipw_ess_temporal.csv.",
        "Sumber: `table_06_risk_quintile_event_rate_temporal.csv`. Angka dalam kurung adalah proporsi outcome pada kuintil strategi bersangkutan.": "Sumber: table_06_risk_quintile_event_rate_temporal.csv. Angka dalam kurung adalah proporsi outcome pada kuintil strategi bersangkutan.",
        "Sumber: split layout dari `table_05_sensitivity_benchmark.csv`.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_05_sensitivity_benchmark.csv.",
        "Sumber: split layout dari `table_05_sensitivity_benchmark.csv`. Outcome ini lebih jarang dan berbeda dari outcome primer.": "Sumber: pemisahan layout tanpa perubahan nilai dari table_05_sensitivity_benchmark.csv. Outcome ini lebih jarang dan berbeda dari outcome primer.",
    }
    return replacements.get(text, text)


def format_new_paragraphs(doc: Document) -> None:
    start = next(index for index, paragraph in enumerate(doc.paragraphs) if paragraph.text == FIRST_APPENDED_HEADING)
    for paragraph in doc.paragraphs[start:]:
        text = paragraph.text
        is_table_caption = text.startswith("Tabel 5.") or text.startswith("Tabel Lampiran")
        is_figure_caption = text.startswith("Gambar 5.")
        is_note = text.startswith("Sumber:") or text.startswith("Register ini adalah")
        if is_table_caption or is_figure_caption:
            paragraph.style = "Caption"
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if is_table_caption else WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                run.font.name = "Times New Roman"
                run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
                run.font.size = Pt(10)
                run.bold = is_table_caption
        elif is_note:
            new_text = clean_note_text(text)
            if new_text != text:
                paragraph.clear()
                paragraph.add_run(new_text)
            paragraph.style = "Normal"
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.space_after = Pt(3)
            for run in paragraph.runs:
                run.font.name = "Times New Roman"
                run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
                run.font.size = Pt(9)
                run.italic = True


def verify(protected: dict[str, Any], doc: Document, path: Path) -> dict[str, Any]:
    start = next(index for index, paragraph in enumerate(doc.paragraphs) if paragraph.text == FIRST_APPENDED_HEADING)
    current_protected = [(p.text, p.style.name) for p in doc.paragraphs[:start]]
    current_tables = [
        (t.style.name, [[cell.text for cell in row.cells] for row in t.rows])
        for t in doc.tables[:LEGACY_TABLE_COUNT]
    ]
    headers = [[p.text for p in section.header.paragraphs] for section in doc.sections]
    footers = [[p.text for p in section.footer.paragraphs] for section in doc.sections]
    with zipfile.ZipFile(path) as archive:
        zip_bad = archive.testzip()
    table_font_ok = True
    table_border_ok = True
    for table in doc.tables[LEGACY_TABLE_COUNT:]:
        borders = table._tbl.tblPr.first_child_found_in("w:tblBorders")
        if borders is None:
            table_border_ok = False
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        if run.font.name != "Times New Roman" or run.font.size is None or run.font.size.pt != 9:
                            table_font_ok = False
    return {
        "legacy_paragraphs_unchanged": current_protected == protected["protected_paragraphs"],
        "legacy_tables_unchanged": current_tables == protected["legacy_tables"],
        "headers_unchanged": headers == protected["headers"],
        "footers_unchanged": footers == protected["footers"],
        "section_count_unchanged": len(doc.sections) == protected["sections"],
        "all_12_new_tables_have_explicit_borders": table_border_ok and len(doc.tables) == 20,
        "all_new_table_text_is_tnr_9pt": table_font_ok,
        "docx_zip_integrity": zip_bad is None,
        "docx_reopens": True,
    }


def run(proposal: Path = PROPOSAL) -> dict[str, Any]:
    before_hash = sha256_file(proposal)
    document = Document(proposal)
    if len(document.tables) != 20:
        raise ValueError(f"Expected 20 tables after append; found {len(document.tables)}")
    protected = snapshot_protected_content(document)
    for index, table in enumerate(document.tables[LEGACY_TABLE_COUNT:], LEGACY_TABLE_COUNT + 1):
        format_appended_table(table, index)
    format_new_paragraphs(document)
    with tempfile.NamedTemporaryFile(suffix=".docx", prefix="proposal_format_", dir=proposal.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
    try:
        document.save(temp_path)
        reopened = Document(temp_path)
        validation = verify(protected, reopened, temp_path)
        validation["proposal_hash_before"] = before_hash
        validation["proposal_hash_after"] = sha256_file(temp_path)
        if not all(value for key, value in validation.items() if isinstance(value, bool)):
            raise ValueError(json.dumps(validation, ensure_ascii=False, indent=2))
        os.replace(temp_path, proposal)
        return validation
    finally:
        if temp_path.exists():
            temp_path.unlink()


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
