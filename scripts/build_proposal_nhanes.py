"""Build the NHANES missing-data thesis proposal as a standalone DOCX draft.

The document deliberately contains a research plan and literature synthesis,
not empirical cohort or model results. It
reuses the prior proposal only as a style template so the new topic has the same
document structure.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PROJECT_ROOT.parent
TEMPLATE_PATH = WORKSPACE_ROOT / "01_Template_Referensi" / "proposal_TA_Muhamad Al Fariz_REVISI.docx"
OUTPUT_PATH = WORKSPACE_ROOT / "proposal_Skripsi_Muhamad Al Fariz_NHANES_Missingness.docx"
ASSET_DIR = PROJECT_ROOT / "docs" / "proposal_assets"
DARK = "#1a1a1a"
MID = "#d9d9d9"
LIGHT = "#f4f4f4"

TITLE = (
    "PERBANDINGAN COMPLETE-CASE ANALYSIS, MULTIPLE IMPUTATION, DAN "
    "INVERSE-PROBABILITY WEIGHTING TERHADAP KINERJA TEMPORAL MODEL "
    "SKRINING DISGLIKEMIA BERBASIS HbA1c PADA NHANES"
)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), "000000")
        borders.append(element)


def set_cell_margins(cell, top: int = 70, start: int = 90, bottom: int = 70, end: int = 90) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def prevent_row_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def set_fixed_table_layout(table, widths: list[float]) -> list[float]:
    available_width_cm = 14.0
    scale = available_width_cm / sum(widths)
    scaled_widths = [width * scale for width in widths]
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    tbl_pr = table._tbl.tblPr
    tbl_layout = tbl_pr.first_child_found_in("w:tblLayout")
    if tbl_layout is None:
        tbl_layout = OxmlElement("w:tblLayout")
        tbl_pr.append(tbl_layout)
    tbl_layout.set(qn("w:type"), "fixed")

    tbl_width = tbl_pr.first_child_found_in("w:tblW")
    if tbl_width is None:
        tbl_width = OxmlElement("w:tblW")
        tbl_pr.append(tbl_width)
    tbl_width.set(qn("w:w"), str(int(available_width_cm * 567)))
    tbl_width.set(qn("w:type"), "dxa")

    for grid_column, width in zip(table._tbl.tblGrid.gridCol_lst, scaled_widths):
        grid_column.set(qn("w:w"), str(int(width * 567)))
    return scaled_widths


def add_field(paragraph, instruction: str) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "Update field in Microsoft Word"
    separate.append(text)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_field(paragraph, "PAGE")


def add_bookmark(paragraph, name: str, bookmark_id: int) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def add_caption_list_entry(document: Document, label: str, bookmark: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.tab_stops.add_tab_stop(
        Cm(14.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
    )
    paragraph.add_run(label)
    paragraph.add_run("\t")
    add_field(paragraph, f"PAGEREF {bookmark} \\h")


def set_document_defaults(document: Document) -> None:
    section = document.sections[-1]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(3.0)
    section.bottom_margin = Cm(3.0)
    section.left_margin = Cm(4.0)
    section.right_margin = Cm(3.0)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    for name, size in (("Heading 1", 14), ("Heading 2", 12), ("Heading 3", 12)):
        style = document.styles[name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        style.font.size = Pt(size)
        style.font.bold = True
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True

    if "Caption" not in document.styles:
        caption = document.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
        caption.font.name = "Times New Roman"
        caption.font.size = Pt(11)
    caption_style = document.styles["Caption"]
    caption_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption_style.paragraph_format.space_after = Pt(6)
    caption_style.font.name = "Times New Roman"
    caption_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    caption_style.font.size = Pt(10)
    caption_style.font.italic = False
    caption_style.font.color.rgb = RGBColor(0, 0, 0)

    settings = document.settings.element
    update_fields = settings.find(qn("w:updateFields"))
    if update_fields is None:
        update_fields = OxmlElement("w:updateFields")
        settings.append(update_fields)
    update_fields.set(qn("w:val"), "true")


def clear_template_body(document: Document) -> None:
    body = document._element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)

    for section in document.sections:
        for container in (section.header, section.footer):
            for paragraph in container.paragraphs:
                paragraph.clear()
        footer = section.footer.paragraphs[0]
        add_page_number(footer)


def add_body_paragraph(document: Document, text: str, *, bold_prefix: str | None = None) -> None:
    paragraph = document.add_paragraph()
    paragraph.style = document.styles["Normal"]
    if bold_prefix and text.startswith(bold_prefix):
        paragraph.add_run(bold_prefix).bold = True
        paragraph.add_run(text[len(bold_prefix) :])
    else:
        paragraph.add_run(text)


def add_numbered_item(document: Document, number: int, text: str) -> None:
    paragraph = document.add_paragraph(style="Normal")
    paragraph.paragraph_format.left_indent = Cm(1.8)
    paragraph.paragraph_format.first_line_indent = Cm(-0.8)
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(1.8))
    paragraph.add_run(f"{number}.\t")
    paragraph.add_run(text)


# Build native Office Math objects so equations remain editable in Microsoft Word.
def math_run(text: str, *, upright: bool = False) -> OxmlElement:
    run = OxmlElement("m:r")
    if upright:
        properties = OxmlElement("m:rPr")
        style = OxmlElement("m:sty")
        style.set(qn("m:val"), "p")
        properties.append(style)
        run.append(properties)
    value = OxmlElement("m:t")
    if text.startswith(" ") or text.endswith(" "):
        value.set(qn("xml:space"), "preserve")
    value.text = text
    run.append(value)
    return run


def math_slot(tag: str, elements: list[OxmlElement]) -> OxmlElement:
    slot = OxmlElement(tag)
    for element in elements:
        slot.append(element)
    return slot


def math_group(elements: list[OxmlElement]) -> OxmlElement:
    group = OxmlElement("m:box")
    group.append(math_slot("m:e", elements))
    return group


def math_sub(base: list[OxmlElement], subscript: list[OxmlElement]) -> OxmlElement:
    expression = OxmlElement("m:sSub")
    expression.append(math_slot("m:e", base))
    expression.append(math_slot("m:sub", subscript))
    return expression


def math_sup(base: list[OxmlElement], superscript: list[OxmlElement]) -> OxmlElement:
    expression = OxmlElement("m:sSup")
    expression.append(math_slot("m:e", base))
    expression.append(math_slot("m:sup", superscript))
    return expression


def math_sub_sup(
    base: list[OxmlElement], subscript: list[OxmlElement], superscript: list[OxmlElement]
) -> OxmlElement:
    expression = OxmlElement("m:sSubSup")
    expression.append(math_slot("m:e", base))
    expression.append(math_slot("m:sub", subscript))
    expression.append(math_slot("m:sup", superscript))
    return expression


def math_fraction(numerator: list[OxmlElement], denominator: list[OxmlElement]) -> OxmlElement:
    fraction = OxmlElement("m:f")
    fraction.append(math_slot("m:num", numerator))
    fraction.append(math_slot("m:den", denominator))
    return fraction


def logistic_probability_equation() -> list[OxmlElement]:
    predictor_term = math_sup(
        [math_sub([math_run("X")], [math_run("i")])], [math_run("T")]
    )
    denominator = [
        math_run("1"),
        math_run("+"),
        math_run("exp", upright=True),
        math_run("["),
        math_run("−"),
        math_run("("),
        math_sub([math_run("β")], [math_run("0")]),
        math_run("+"),
        predictor_term,
        math_run("β"),
        math_run(")"),
        math_run("]"),
    ]
    return [
        math_sub([math_run("p")], [math_run("i")]),
        math_run("="),
        math_run("Pr", upright=True),
        math_run("("),
        math_sub([math_run("Y")], [math_run("i")]),
        math_run("="),
        math_run("1"),
        math_run("|"),
        math_sub([math_run("X")], [math_run("i")]),
        math_run(")"),
        math_run("="),
        math_fraction([math_run("1")], denominator),
    ]


def elastic_net_equation() -> list[OxmlElement]:
    l1_norm = math_sub(
        [math_group([math_run("‖"), math_run("β"), math_run("‖")])], [math_run("1")]
    )
    l2_norm_squared = math_sup(
        [
            math_sub(
                [math_group([math_run("‖"), math_run("β"), math_run("‖")])],
                [math_run("2")],
            )
        ],
        [math_run("2")],
    )
    return [
        math_sub([math_run("min", upright=True)], [math_run("β")]),
        math_run("{"),
        math_run("−"),
        math_run("ℓ"),
        math_run("("),
        math_run("β"),
        math_run(")"),
        math_run("+"),
        math_run("λ"),
        math_run("["),
        math_run("α"),
        l1_norm,
        math_run("+"),
        math_fraction([math_run("1"), math_run("−"), math_run("α")], [math_run("2")]),
        l2_norm_squared,
        math_run("]"),
        math_run("}"),
    ]


def multiple_imputation_equation() -> list[OxmlElement]:
    mean_prediction = math_sub(
        [math_run("p")], [math_run("MI", upright=True), math_run(","), math_run("i")]
    )
    summation = math_sub_sup(
        [math_run("Σ")],
        [math_run("m"), math_run("="), math_run("1")],
        [math_run("M")],
    )
    imputation_prediction = math_sup(
        [math_sub([math_run("p")], [math_run("i")])],
        [math_group([math_run("("), math_run("m"), math_run(")")])],
    )
    return [
        mean_prediction,
        math_run("="),
        math_fraction([math_run("1")], [math_run("M")]),
        summation,
        imputation_prediction,
        math_run(","),
        math_run("M"),
        math_run("="),
        math_run("20"),
    ]


def ipw_equation() -> list[OxmlElement]:
    completion_probability = [
        math_run("Pr", upright=True),
        math_run("("),
        math_sub([math_run("R")], [math_run("i")]),
        math_run("="),
        math_run("1"),
        math_run("|"),
        math_sub([math_run("age", upright=True)], [math_run("i")]),
        math_run(","),
        math_sub([math_run("sex", upright=True)], [math_run("i")]),
        math_run(","),
        math_sub([math_run("race", upright=True)], [math_run("i")]),
        math_run(")"),
    ]
    return [
        math_sub([math_run("w")], [math_run("i")]),
        math_run("="),
        math_fraction(
            [
                math_run("Pr", upright=True),
                math_run("("),
                math_run("R"),
                math_run("="),
                math_run("1"),
                math_run(")"),
            ],
            completion_probability,
        ),
    ]


def effective_sample_size_equation() -> list[OxmlElement]:
    sum_weights = [
        math_sub([math_run("Σ")], [math_run("i")]),
        math_sub([math_run("w")], [math_run("i")]),
    ]
    numerator = [
        math_sup(
            [math_group([math_run("("), *sum_weights, math_run(")")])], [math_run("2")]
        )
    ]
    denominator = [
        math_sub([math_run("Σ")], [math_run("i")]),
        math_sup([math_sub([math_run("w")], [math_run("i")])], [math_run("2")]),
    ]
    return [math_run("ESS", upright=True), math_run("="), math_fraction(numerator, denominator)]


def add_equation(document: Document, elements: list[OxmlElement], number: str) -> None:
    paragraph = document.add_paragraph(style="Normal")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.space_before = Pt(3)
    paragraph.paragraph_format.space_after = Pt(3)
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(7.0), WD_TAB_ALIGNMENT.CENTER)
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(14.0), WD_TAB_ALIGNMENT.RIGHT)
    paragraph.add_run("\t")
    math = OxmlElement("m:oMath")
    for element in elements:
        math.append(element)
    paragraph._p.append(math)
    paragraph.add_run(f"\t({number})")


def add_heading(document: Document, text: str, level: int) -> None:
    paragraph = document.add_heading(text, level=level)
    if level == 1:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


def add_caption(document: Document, text: str, kind: str) -> None:
    paragraph = document.add_paragraph(style="Caption")
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.space_before = Pt(6)
    if kind == "Tabel":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    else:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(f"{kind} {text}")
    run.bold = kind == "Tabel"
    run.italic = False
    run.font.name = "Times New Roman"
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0, 0, 0)
    paragraph.paragraph_format.keep_with_next = kind == "Tabel"
    identifier = text.split()[0].replace(".", "_")
    add_bookmark(paragraph, f"{kind}_{identifier}", len(document.paragraphs) + 1)


def add_figure(document: Document, path: Path, width: float = 6.2) -> None:
    document.add_picture(str(path), width=Inches(width))
    paragraph = document.paragraphs[-1]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.right_indent = Cm(0)
    paragraph.paragraph_format.space_before = Pt(6)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.keep_with_next = True


def add_table(
    document: Document,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float] | None = None,
    *,
    keep_together: bool = True,
):
    table = document.add_table(rows=1, cols=len(headers))
    set_table_borders(table)
    widths = set_fixed_table_layout(table, widths or [14.0 / len(headers)] * len(headers))
    header_cells = table.rows[0].cells
    for index, value in enumerate(headers):
        header_cells[index].text = value
        set_cell_shading(header_cells[index], "E7E6E6")
        header_cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_margins(header_cells[index])
        for run in header_cells[index].paragraphs[0].runs:
            run.bold = True
            run.font.name = "Times New Roman"
            run.font.size = Pt(9)
        header_cells[index].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        header_cells[index].paragraphs[0].paragraph_format.first_line_indent = Cm(0)
        header_cells[index].paragraphs[0].paragraph_format.line_spacing = 1.0
        header_cells[index].width = Cm(widths[index])
    set_repeat_table_header(table.rows[0])
    prevent_row_split(table.rows[0])

    for values in rows:
        cells = table.add_row().cells
        for index, value in enumerate(values):
            cells[index].text = value
            cells[index].width = Cm(widths[index])
            cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cells[index])
            for paragraph in cells[index].paragraphs:
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.0
                paragraph.paragraph_format.first_line_indent = Cm(0)
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                for run in paragraph.runs:
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(9)
        prevent_row_split(table.rows[-1])
    if keep_together:
        for row in table.rows[:-1]:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True
    document.add_paragraph()
    return table


def draw_box(
    ax, x: float, y: float, width: float, height: float, text: str, font_size: float = 9
) -> None:
    patch = Rectangle((x, y), width, height, linewidth=1.2, edgecolor="black", facecolor="white")
    ax.add_patch(patch)
    ax.text(
        x + width / 2,
        y + height / 2,
        text,
        ha="center",
        va="center",
        fontsize=font_size,
        color="black",
        wrap=True,
    )


def draw_arrow(ax, x1: float, y1: float, x2: float, y2: float) -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={"arrowstyle": "->", "lw": 1.1, "color": "black"},
    )


def draw_visual_box(
    ax,
    x: float,
    y: float,
    width: float,
    height: float,
    title: str,
    detail: str = "",
    fill: str = "white",
    title_fill: str | None = None,
) -> None:
    box = FancyBboxPatch(
        (x, y),
        width,
        height,
        boxstyle="round,pad=0.02,rounding_size=0.05",
        linewidth=1.2,
        edgecolor=DARK,
        facecolor=fill,
    )
    ax.add_patch(box)
    if title_fill is not None:
        band_height = height * 0.38
        ax.add_patch(
            Rectangle((x, y + height - band_height), width, band_height, linewidth=0, facecolor=title_fill)
        )
        ax.text(
            x + width / 2,
            y + height - band_height / 2,
            title,
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold",
            color="white" if title_fill == DARK else DARK,
        )
        if detail:
            ax.text(
                x + width / 2,
                y + (height - band_height) / 2,
                detail,
                ha="center",
                va="center",
                fontsize=7.7,
                color=DARK,
            )
    else:
        text = title if not detail else f"{title}\n{detail}"
        ax.text(
            x + width / 2,
            y + height / 2,
            text,
            ha="center",
            va="center",
            fontsize=8.5,
            fontweight="bold" if not detail else "normal",
            color=DARK,
        )


def draw_visual_arrow(ax, x1: float, y1: float, x2: float, y2: float) -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={
            "arrowstyle": "->",
            "lw": 1.1,
            "color": DARK,
            "shrinkA": 2,
            "shrinkB": 2,
        },
    )


def draw_phase_panel(ax, x: float, width: float, number: int, title: str) -> None:
    ax.add_patch(
        FancyBboxPatch(
            (x, 0.48),
            width,
            2.65,
            boxstyle="round,pad=0.03,rounding_size=0.08",
            linewidth=1.0,
            edgecolor=DARK,
            facecolor=LIGHT,
        )
    )
    badge = Circle((x + 0.35, 2.79), 0.18, facecolor=DARK, edgecolor=DARK)
    ax.add_patch(badge)
    ax.text(x + 0.35, 2.79, str(number), ha="center", va="center", fontsize=8, color="white", fontweight="bold")
    ax.text(x + 0.67, 2.79, title, ha="left", va="center", fontsize=8.5, fontweight="bold", color=DARK)


def make_figures() -> dict[str, Path]:
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    paths = {
        "workflow": ASSET_DIR / "workflow.png",
        "temporal": ASSET_DIR / "temporal_split.png",
        "strategies": ASSET_DIR / "strategies.png",
        "evaluation": ASSET_DIR / "evaluation.png",
    }

    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 3.5)
    ax.axis("off")
    ax.text(5, 3.35, "Tahapan pelaksanaan penelitian", ha="center", va="center", fontsize=10, fontweight="bold")
    draw_phase_panel(ax, 0.15, 3.55, 1, "PERSIAPAN")
    draw_phase_panel(ax, 3.85, 3.55, 2, "PENGEMBANGAN")
    draw_phase_panel(ax, 7.55, 2.3, 3, "EVALUASI")
    steps = [
        (0.38, "Literatur dan\nprotocol"),
        (2.0, "NHANES XPT\nresmi"),
        (4.08, "Harmonisasi\ndan cohort"),
        (5.7, "CCA, MI, IPW,\nreduced model"),
        (7.9, "Evaluasi temporal\ndan pelaporan"),
    ]
    widths = (1.35, 1.35, 1.35, 1.35, 1.6)
    for index, ((x, label), width) in enumerate(zip(steps, widths), start=1):
        draw_visual_box(ax, x, 1.25, width, 0.92, label)
        ax.text(x + 0.14, 2.0, str(index), ha="center", va="center", fontsize=6.8, fontweight="bold", color=DARK)
        if index < len(steps):
            draw_visual_arrow(ax, x + width, 1.71, steps[index][0], 1.71)
    ax.plot((7.48, 7.48), (0.78, 2.42), color=DARK, lw=0.9, ls="--")
    ax.text(7.48, 0.67, "Decision lock", ha="center", va="center", fontsize=6.8, color=DARK)
    ax.text(1.92, 0.78, "Sumber dan konteks", ha="center", va="center", fontsize=7.2, color=DARK)
    ax.text(5.62, 0.78, "Cohort dan model", ha="center", va="center", fontsize=7.2, color=DARK)
    ax.text(8.7, 0.78, "Hasil dan pelaporan", ha="center", va="center", fontsize=7.2, color=DARK)
    fig.tight_layout(pad=0.4)
    fig.savefig(paths["workflow"], dpi=220, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 2.8))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 3)
    ax.axis("off")
    draw_box(ax, 0.4, 1.1, 3.0, 0.8, "2011-2016\nPengembangan, CV, dan penguncian")
    draw_box(ax, 3.6, 1.1, 2.8, 0.8, "2017-Maret 2020\nValidasi temporal awal")
    draw_box(ax, 6.6, 1.1, 3.0, 0.8, "Agustus 2021-Agustus 2023\nEvaluasi temporal periode terbaru")
    draw_arrow(ax, 3.4, 1.5, 3.6, 1.5)
    draw_arrow(ax, 6.4, 1.5, 6.6, 1.5)
    ax.text(5, 0.4, "Tidak ada penyesuaian model atau threshold menggunakan hasil periode 2021-2023.", ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig(paths["temporal"], dpi=220, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.4)
    ax.axis("off")
    draw_box(
        ax,
        2.0,
        4.6,
        6.0,
        0.7,
        "Cohort dengan outcome HbA1c teramati\nPrediktor dapat hilang",
    )
    branches = [
        (0.3, "CCA\nComplete predictors\nhanya"),
        (2.75, "MI\nMICE pada data\npengembangan"),
        (5.2, "IPW\nComplete cases\ndengan bobot"),
        (7.65, "Reduced model\nPanel prediktor\nlebih tersedia"),
    ]
    parent_sources = (3.0, 4.35, 5.65, 7.0)
    evaluation_targets = (2.8, 4.3, 5.7, 7.2)
    for (x, label), parent_source in zip(branches, parent_sources):
        draw_box(ax, x, 2.7, 2.05, 0.9, label)
        draw_arrow(ax, parent_source, 4.6, x + 1.025, 3.6)
    draw_box(
        ax,
        1.7,
        0.55,
        6.6,
        0.95,
        "Evaluasi temporal\nCommon complete-case test dan seluruh test\ndengan HbA1c teramati",
        font_size=8.5,
    )
    for (x, _), evaluation_target in zip(branches, evaluation_targets):
        draw_arrow(ax, x + 1.025, 2.7, evaluation_target, 1.5)
    fig.tight_layout()
    fig.savefig(paths["strategies"], dpi=220, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.5)
    ax.axis("off")
    ax.text(5, 4.32, "Kerangka evaluasi setiap strategi", ha="center", va="center", fontsize=10, fontweight="bold")
    draw_visual_box(
        ax,
        3.2,
        3.55,
        3.6,
        0.62,
        "PREDIKSI TEMPORAL",
        "CCA, MI, IPW, dan reduced model",
        fill=LIGHT,
        title_fill=DARK,
    )
    cards = [
        (0.35, "KELAYAKAN", "Coverage prediksi"),
        (2.75, "DISKRIMINASI", "AUROC dan AUPRC"),
        (5.15, "KALIBRASI", "Brier, intercept, slope"),
        (7.55, "SUBGROUP", "Usia, jenis kelamin, ras/etnis"),
    ]
    source_points = (3.85, 4.6, 5.4, 6.15)
    output_points = (2.0, 4.0, 6.0, 8.0)
    for (x, title, detail), source_x, output_x in zip(cards, source_points, output_points):
        draw_visual_box(ax, x, 1.95, 2.1, 0.95, title, detail, fill="white", title_fill=MID)
        draw_visual_arrow(ax, source_x, 3.55, x + 1.05, 2.9)
        draw_visual_arrow(ax, x + 1.05, 1.95, output_x, 1.15)
    draw_visual_box(
        ax,
        2.0,
        0.42,
        6.0,
        0.72,
        "PELAPORAN KINERJA",
        "Per strategi dan per periode temporal",
        fill=LIGHT,
        title_fill=DARK,
    )
    fig.tight_layout(pad=0.4)
    fig.savefig(paths["evaluation"], dpi=220, bbox_inches="tight")
    plt.close(fig)

    return paths


def add_cover(document: Document) -> None:
    for _ in range(3):
        document.add_paragraph()
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_after = Pt(18)
    run = title.add_run(TITLE)
    run.bold = True
    run.font.name = "Times New Roman"
    run.font.size = Pt(15)

    proposal = document.add_paragraph()
    proposal.alignment = WD_ALIGN_PARAGRAPH.CENTER
    proposal.add_run("PROPOSAL SKRIPSI").bold = True
    proposal.runs[0].font.size = Pt(14)

    for _ in range(6):
        document.add_paragraph()

    prepared = document.add_paragraph()
    prepared.alignment = WD_ALIGN_PARAGRAPH.CENTER
    prepared.add_run("Disusun oleh:")
    name = document.add_paragraph()
    name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name.add_run("Muhamad Al Fariz").bold = True
    student_id = document.add_paragraph()
    student_id.alignment = WD_ALIGN_PARAGRAPH.CENTER
    student_id.add_run("2023071028")

    for _ in range(7):
        document.add_paragraph()

    for value in (
        "PROGRAM STUDI INFORMATIKA",
        "FAKULTAS TEKNOLOGI DAN DESAIN",
        "UNIVERSITAS PEMBANGUNAN JAYA",
        "2026",
    ):
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.add_run(value).bold = True

    document.add_page_break()


def add_front_matter(document: Document) -> None:
    add_heading(document, "ABSTRAK", 1)
    abstract = (
        "Data prediktor yang hilang merupakan masalah penting pada pengembangan model "
        "skrining kesehatan karena pembatasan analisis pada peserta dengan data lengkap "
        "dapat mengurangi jumlah peserta yang menerima prediksi dan berpotensi mengubah "
        "kinerja model ketika diterapkan pada periode baru. Penelitian ini bertujuan "
        "membandingkan Complete-Case Analysis (CCA), Multiple Imputation (MI), dan "
        "Inverse-Probability Weighting (IPW) terhadap kinerja temporal model skrining "
        "disglikemia berbasis HbA1c pada National Health and Nutrition Examination Survey "
        "(NHANES). Outcome primer didefinisikan sebagai HbA1c >= 5,7% pada peserta usia "
        "minimal 20 tahun yang tidak melaporkan diagnosis diabetes dan tidak diketahui "
        "sedang hamil. Data NHANES 2011-2016 digunakan untuk pengembangan model dan "
        "penguncian keputusan, 2017-Maret 2020 untuk validasi temporal awal, serta "
        "Agustus 2021-Agustus 2023 untuk evaluasi temporal pada periode terbaru. Panel prediktor mencakup "
        "karakteristik demografis, sosial-ekonomi, antropometri, tekanan darah, riwayat "
        "hipertensi, dan riwayat merokok. Audit kelayakan akan mendokumentasikan pola "
        "missingness dan kelengkapan panel prediktor pada setiap periode. Setiap strategi akan dibandingkan "
        "berdasarkan proporsi peserta yang dapat menerima prediksi, AUROC, AUPRC, Brier "
        "score, calibration intercept, calibration slope, serta performa subgroup. "
        "Penelitian ini tidak mengembangkan algoritma baru atau menetapkan diagnosis "
        "klinis; kontribusinya adalah evaluasi empiris keputusan penanganan data hilang "
        "pada validasi temporal data survei publik."
    )
    add_body_paragraph(document, abstract)
    keywords = document.add_paragraph()
    keywords.paragraph_format.first_line_indent = Cm(0)
    keywords.add_run("Kata kunci: ").bold = True
    keywords.add_run(
        "data hilang, NHANES, disglikemia, multiple imputation, inverse-probability weighting, validasi temporal"
    )
    document.add_page_break()

    add_heading(document, "DAFTAR ISI", 1)
    toc = document.add_paragraph()
    toc.paragraph_format.first_line_indent = Cm(0)
    add_field(toc, 'TOC \\o "1-3" \\h \\z \\u')
    document.add_page_break()

    add_heading(document, "DAFTAR GAMBAR", 1)
    for label, bookmark in (
        ("Gambar 3.1 Rancangan pembagian temporal", "Gambar_3_1"),
        ("Gambar 3.2 Perbandingan strategi analitik", "Gambar_3_2"),
        ("Gambar 3.3 Kerangka evaluasi setiap strategi", "Gambar_3_3"),
        ("Gambar 4.1 Tahapan pelaksanaan penelitian", "Gambar_4_1"),
    ):
        add_caption_list_entry(document, label, bookmark)
    document.add_page_break()

    add_heading(document, "DAFTAR TABEL", 1)
    for label, bookmark in (
        ("Tabel 1.1 Fenomena gap penanganan data hilang pada model skrining", "Tabel_1_1"),
        ("Tabel 2.1 Ringkasan penelitian terdahulu dan relevansinya", "Tabel_2_1"),
        ("Tabel 2.2 Karakteristik strategi penanganan prediktor hilang", "Tabel_2_2"),
        ("Tabel 3.1 Komponen NHANES dan perannya", "Tabel_3_1"),
        ("Tabel 3.2 Rencana audit cohort primer", "Tabel_3_2"),
        ("Tabel 3.3 Panel prediktor dan aturan harmonisasi", "Tabel_3_3"),
        ("Tabel 3.4 Definisi operasional empat strategi", "Tabel_3_4"),
        ("Tabel 3.5 Metrik evaluasi", "Tabel_3_5"),
    ):
        add_caption_list_entry(document, label, bookmark)
    document.add_page_break()


def add_chapter_one(document: Document) -> None:
    add_heading(document, "BAB I", 1)
    add_heading(document, "PENDAHULUAN", 1)
    add_body_paragraph(
        document,
        "Bab ini menjelaskan latar belakang, masalah, tujuan, manfaat, kebaruan, serta batas "
        "klaim penelitian. Fokus penelitian bukan mencari algoritma paling akurat, melainkan "
        "menilai konsekuensi strategi penanganan prediktor hilang ketika sebuah model skrining "
        "diuji pada periode NHANES yang lebih baru.",
    )

    add_heading(document, "1.1 Latar Belakang Masalah", 2)
    background = [
        "Disglikemia, termasuk kondisi HbA1c pada rentang prediabetes dan diabetes yang belum "
        "terdiagnosis, merupakan masalah penting untuk skrining berbasis faktor risiko. American "
        "Diabetes Association menetapkan HbA1c 5,7% sampai 6,4% sebagai rentang prediabetes dan "
        "HbA1c >= 6,5% sebagai salah satu kriteria diabetes. Dalam penelitian ini, ambang 5,7% "
        "dipakai sebagai outcome skrining terdefinisi HbA1c, bukan sebagai diagnosis klinis "
        "individual (American Diabetes Association Professional Practice Committee, 2024).",
        "Model prediksi skrining biasanya menggabungkan usia, karakteristik sosial-ekonomi, "
        "antropometri, tekanan darah, dan riwayat perilaku. Dalam data observasional nyata, "
        "beberapa prediktor tersebut sering tidak lengkap. Keputusan sederhana untuk hanya "
        "menganalisis peserta dengan seluruh prediktor lengkap atau Complete-Case Analysis "
        "(CCA) dapat mengurangi kelayakan pemberian prediksi. Selain itu, CCA hanya efisien dan "
        "tidak bias pada kondisi tertentu, sehingga ketergantungan pada CCA perlu dievaluasi, "
        "bukan diasumsikan aman (White & Carlin, 2010; Vergouwe et al., 2010).",
        "Multiple Imputation (MI) dan Inverse-Probability Weighting (IPW) merupakan dua strategi "
        "yang sering direkomendasikan untuk menangani data kovariat hilang. MI membangun nilai "
        "yang masuk akal berdasarkan hubungan antarvariabel dan menghasilkan beberapa dataset "
        "imputasi, sedangkan IPW memberi bobot lebih besar kepada complete cases yang mewakili "
        "peserta dengan pola kovariat serupa tetapi tidak lengkap. Kedua strategi memiliki "
        "asumsi yang perlu dinyatakan, termasuk missing at random, positivity, dan ketepatan model "
        "imputasi atau completion probability (White et al., 2011; Seaman & White, 2013).",
        "National Health and Nutrition Examination Survey (NHANES) menyediakan data survei publik "
        "yang terstandar, mencakup pemeriksaan fisik, wawancara, dan pemeriksaan laboratorium. "
        "NHANES memungkinkan pengujian temporal karena komponen yang sebanding tersedia pada "
        "beberapa periode. Namun, periode 2017-Maret 2020 memiliki pedoman analitik khusus "
        "akibat penghentian pengumpulan data selama pandemi, sedangkan Agustus 2021-Agustus 2023 "
        "memakai desain sampel dan bobot yang diperbarui (Akinbami et al., 2022; NCHS, 2024a).",
        "Sebelum pemodelan, audit rerun pada tujuh komponen XPT NHANES lima periode akan "
        "menghitung peserta eligible, event, missingness tiap prediktor, dan kelengkapan panel "
        "pada setiap periode. Audit tersebut diperlukan untuk menilai apakah strategi complete-case "
        "berpotensi membatasi siapa yang menerima prediksi dan layak diuji secara empiris.",
        "Studi terdahulu menunjukkan penggunaan MICE, validasi eksternal atau recalibration, "
        "serta pendekatan MI, IPW, dan AIPW untuk evaluasi performa model. Perbedaan populasi, "
        "outcome, tujuan, dan estimand antarstudi membuat konsekuensi strategi penanganan data "
        "hilang perlu diuji dalam rancangan yang jelas. Penelitian ini karena itu membandingkan "
        "CCA, MI, dan IPW melalui evaluasi temporal yang melaporkan coverage prediksi, "
        "diskriminasi, dan kalibrasi (De Silva et al., 2020; Casacchia et al., 2024; Li et al., 2021).",
        "Berdasarkan kondisi tersebut, penelitian ini merancang evaluasi terkontrol atas empat "
        "strategi: CCA, MI, IPW, dan reduced availability-oriented model. Kinerja setiap strategi "
        "akan dievaluasi pada periode temporal yang lebih baru dengan keputusan pengembangan yang telah ditetapkan sehingga perbedaan yang dilaporkan dapat "
        "diinterpretasikan sebagai konsekuensi pilihan penanganan data hilang pada rancangan ini, "
        "bukan sebagai bukti kausal bahwa satu strategi selalu lebih baik pada semua populasi.",
    ]
    for paragraph in background:
        add_body_paragraph(document, paragraph)

    add_caption(document, "1.1 Fenomena gap penanganan data hilang pada model skrining", "Tabel")
    add_table(
        document,
        ["Aspek", "Praktik umum", "Pertanyaan penelitian"],
        [
            ["Cohort", "Hanya complete cases.", "Peserta mana yang tidak menerima prediksi?"],
            ["Kinerja", "AUROC pada complete cases.", "Apakah coverage dan kalibrasi berubah?"],
            ["Data hilang", "CCA sebagai default.", "Apakah seleksi complete case mengubah estimasi?"],
            ["Validasi", "Split acak atau satu periode.", "Apakah hasil tetap stabil pada periode baru?"],
            ["Klaim", "Satu angka performance.", "Apa batas klaim untuk outcome HbA1c?"],
        ],
        [2.4, 4.1, 7.5],
    )

    add_heading(document, "1.2 Identifikasi Masalah", 2)
    add_body_paragraph(
        document,
        "Masalah inti penelitian adalah belum diketahui apakah pembatasan model pada peserta dengan "
        "prediktor lengkap menghasilkan perbedaan coverage, diskriminasi, kalibrasi, dan performa "
        "temporal dibanding MI dan IPW pada model skrining disglikemia NHANES. Masalah ini tidak "
        "dapat dijawab hanya dengan membandingkan akurasi karena strategi yang berbeda dapat membuat "
        "populasi evaluasi dan proporsi peserta yang menerima prediksi menjadi berbeda.",
    )

    add_body_paragraph(document, "Rumusan masalah penelitian adalah sebagai berikut:")
    questions = [
        "Bagaimana pola dan proporsi prediktor hilang pada cohort skrining disglikemia NHANES di setiap periode temporal?",
        "Bagaimana CCA, MI, IPW, dan reduced availability-oriented model berbeda dalam proporsi peserta yang dapat menerima prediksi?",
        "Bagaimana perbedaan strategi tersebut pada AUROC, AUPRC, Brier score, calibration intercept, calibration slope, serta metrik threshold pada validasi temporal?",
        "Apakah kesimpulan perbandingan strategi konsisten pada common complete-case test, seluruh peserta temporal test dengan HbA1c teramati, subgroup demografis, outcome sekunder HbA1c >= 6,5%, dan sensitivitas kehamilan?",
    ]
    for index, question in enumerate(questions, 1):
        add_numbered_item(document, index, question)

    add_body_paragraph(document, "Batasan penelitian ditetapkan sebagai berikut:")
    limitations = [
        "Data berasal dari NHANES publik periode 2011-2012, 2013-2014, 2015-2016, 2017-Maret 2020, dan Agustus 2021-Agustus 2023.",
        "Cohort primer mencakup peserta usia >= 20 tahun, DIQ010 = 2, HbA1c teramati, dan tidak diketahui sedang hamil. Status kehamilan yang tidak dapat ditentukan diuji pada analisis sensitivitas ketat.",
        "Outcome primer adalah HbA1c >= 5,7%; outcome sekunder adalah HbA1c >= 6,5%. Keduanya adalah definisi outcome penelitian dan bukan diagnosis klinis individual.",
        "HbA1c tidak digunakan sebagai prediktor model. Model tidak memakai data obat, rekam medis longitudinal, atau variabel yang diperoleh setelah pemeriksaan HbA1c.",
        "Model primer adalah elastic-net logistic regression agar perbandingan strategi missing data tidak bercampur dengan algorithm bake-off. Model nonlinear hanya dapat ditambahkan sebagai sensitivitas setelah protocol dikunci.",
        "Penelitian mengevaluasi kinerja pada data NHANES yang lebih baru, bukan transportabilitas ke Indonesia, rumah sakit, atau seluruh populasi dunia.",
        "Analisis bobot survei dibatasi pada sensitivitas deskriptif. Penelitian tidak mengklaim interval kepercayaan survei nasional penuh tanpa prosedur strata dan PSU yang sesuai.",
    ]
    for index, item in enumerate(limitations, 1):
        add_numbered_item(document, index, item)

    add_heading(document, "1.3 Tujuan Penelitian", 2)
    add_body_paragraph(
        document,
        "Tujuan utama penelitian adalah membandingkan CCA, MI, dan IPW terhadap kinerja temporal "
        "model skrining disglikemia berbasis HbA1c pada NHANES.",
    )
    objectives = [
        "Mendeskripsikan missingness prediktor dan perubahan kelengkapan panel antarperiode NHANES.",
        "Membangun model primer yang sama pada strategi CCA, MI, IPW, dan reduced availability-oriented model.",
        "Membandingkan coverage prediksi, diskriminasi, kalibrasi, dan metrik threshold setiap strategi pada periode temporal.",
        "Mengevaluasi kestabilan temuan melalui common complete-case test, subgroup, outcome sekunder, sensitivitas kehamilan, dan pemeriksaan bobot IPW.",
    ]
    for index, item in enumerate(objectives, 1):
        add_numbered_item(document, index, item)

    add_heading(document, "1.4 Manfaat Penelitian", 2)
    add_body_paragraph(document, "Manfaat teoretis penelitian adalah sebagai berikut:")
    for paragraph in (
        "Penelitian ini memberikan bukti empiris tentang konsekuensi keputusan penanganan prediktor "
        "hilang pada prediction modeling, khususnya ketika evaluasi tidak dibatasi pada AUROC tetapi "
        "mencakup kalibrasi dan coverage prediksi.",
        "Rancangan temporal membantu membedakan evaluasi internal dari pengujian pada data periode "
        "yang lebih baru. Kerangka ini dapat direplikasi untuk outcome laboratorium atau model "
        "skrining lain yang memakai NHANES.",
    ):
        add_body_paragraph(document, paragraph)
    add_body_paragraph(document, "Manfaat praktis penelitian adalah sebagai berikut:")
    for paragraph in (
        "Penelitian akan menghasilkan pipeline analisis yang terdokumentasi untuk mengaudit variabel, "
        "membangun cohort, dan membandingkan strategi missing data tanpa memerlukan data pasien "
        "institusional.",
        "Hasil dapat membantu peneliti memilih apakah nilai informasi suatu prediktor yang sering "
        "hilang sebanding dengan penurunan jumlah peserta yang dapat menerima prediksi. Hasil ini "
        "bukan rekomendasi klinis untuk pasien individual.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "1.5 Kebaruan", 2)
    novelty = [
        "Penelitian membandingkan CCA, MI, dan IPW sebagai strategi analitik utama dalam satu model dan satu panel prediktor yang sama, bukan membandingkan banyak algoritma machine learning.",
        "Kinerja dilaporkan pada evaluasi temporal NHANES Agustus 2021-Agustus 2023 setelah model dan threshold ditetapkan menggunakan development 2011-2016 serta diperiksa pada validasi temporal awal.",
        "Evaluasi mencakup coverage prediksi, common complete-case evaluation, kalibrasi, serta perubahan subgroup; bukan AUROC tunggal.",
        "Audit missingness menggunakan komponen XPT resmi dan memisahkan eligibility outcome dari kelengkapan prediktor, sehingga peserta dengan prediktor hilang tetap termasuk dalam basis evaluasi.",
    ]
    for index, item in enumerate(novelty, 1):
        add_numbered_item(document, index, item)
    add_body_paragraph(
        document,
        "Kebaruan penelitian terletak pada konfigurasi pertanyaan, populasi, strategi analitik, "
        "dan metrik evaluasinya. Penelitian ini tidak mengklaim sebagai studi pertama atau satu-satunya "
        "dalam bidang skrining disglikemia maupun penanganan data hilang.",
    )

    add_heading(document, "1.6 Kerangka Penulisan", 2)
    framework = [
        "Bab I memaparkan konteks, masalah, tujuan, manfaat, kebaruan, dan batas klaim penelitian.",
        "Bab II menyajikan penelitian terdahulu dan landasan teoretis mengenai disglikemia, NHANES, prediction modeling, data hilang, CCA, MI, IPW, dan validasi temporal.",
        "Bab III menjelaskan desain cohort, harmonisasi data, pembagian waktu, strategi analitik, metrik evaluasi, sensitivitas, dan aspek reproduksibilitas.",
        "Bab IV memaparkan perencanaan penelitian, langkah pelaksanaan, dan rancangan pengujian yang memisahkan pengembangan dari evaluasi temporal pada periode yang lebih baru.",
        "Bab V menyajikan hasil eksperimen dan pembahasan sesuai rancangan analisis penelitian.",
        "Bab VI akan merangkum kesimpulan, keterbatasan, dan saran penelitian lanjutan.",
    ]
    for item in framework:
        add_body_paragraph(document, item)


def add_chapter_two(document: Document) -> None:
    add_heading(document, "BAB II", 1)
    add_heading(document, "TINJAUAN PUSTAKA", 1)
    add_body_paragraph(
        document,
        "Bab ini merangkum bukti terdahulu yang terkait dengan prediction model, data prediktor "
        "hilang, evaluasi temporal, dan NHANES. Telaah literatur disusun dengan strategi pencarian "
        "yang dapat direproduksi dan digunakan untuk menempatkan pertanyaan penelitian dalam bukti "
        "metodologis serta studi aplikasi yang relevan.",
    )

    add_heading(document, "2.1 Pencapaian Terdahulu", 2)
    add_body_paragraph(
        document,
        "Literatur awal dikelompokkan berdasarkan perannya terhadap rancangan penelitian. Studi "
        "metodologis missing data menjelaskan asumsi CCA, MI, dan IPW; studi prediction model "
        "menjelaskan pentingnya validasi dan kalibrasi; sedangkan studi NHANES menunjukkan konteks "
        "skrining dysglycemia atau prediabetes. Tabel 2.1 merangkum relevansi studi tersebut "
        "terhadap pertanyaan penelitian.",
    )
    add_body_paragraph(
        document,
        "Studi aplikasi menunjukkan bahwa data hilang sering ditangani sebagai bagian dari "
        "preprocessing atau kriteria kelayakan, bukan sebagai perbandingan langsung antarstrategi. "
        "De Silva et al. (2020) menggunakan MICE pada model prediabetes NHANES, Casacchia et al. "
        "(2024) mengevaluasi validasi eksternal dan recalibration pada NHANES, sedangkan Xu et al. "
        "(2026) serta Tasnia dan Obeng-Gyasi (2026) menggunakan imputasi dalam rancangan model yang "
        "berbeda. Li et al. (2021) menekankan bahwa pemilihan MI, IPW, atau AIPW juga bergantung pada "
        "estimand evaluasi performa.",
    )
    add_caption(document, "2.1 Ringkasan penelitian terdahulu dan relevansinya", "Tabel")
    add_table(
        document,
        ["#", "Studi", "Temuan relevan", "Relevansi untuk penelitian"],
        [
            ["1", "Vergouwe et al. (2010)", "Prediction model dengan prediktor hilang.", "Bukan NHANES atau validasi temporal."],
            ["2", "White & Carlin (2010)", "Bias dan efisiensi MI versus CCA.", "Bukan model skrining NHANES."],
            ["3", "White et al. (2011)", "Panduan MICE dan asumsi implementasi.", "Tidak menguji coverage prediksi temporal."],
            ["4", "Seaman & White (2013)", "Asumsi dan audit bobot IPW.", "Bukan aplikasi disglikemia."],
            ["5", "Li et al. (2021)", "MI, IPW, dan AIPW untuk AUC/Brier saat kovariat hilang.", "Estimand evaluasi performa; bukan deployment atau NHANES."],
            ["6", "De Silva et al. (2020)", "NHANES prediabetes dengan MICE dan external-cycle evaluation.", "Tidak membandingkan CCA, MI, dan IPW secara langsung."],
            ["7", "Casacchia et al. (2024)", "Validasi eksternal dan recalibration EHR ke NHANES.", "Tidak membandingkan strategi missing data."],
            ["8", "Xu et al. (2026)", "NHANES 2021-2023 dengan Monte Carlo MI dan validasi internal.", "Bukan validasi temporal terpisah atau perbandingan CCA-MI-IPW."],
            ["9", "Tasnia & Obeng-Gyasi (2026)", "Klasifikasi diabetes NHANES dengan MICE dan hold-out internal.", "Outcome self-report; tidak temporal dan tanpa pembanding CCA/IPW."],
            ["10", "Zhang et al. (2015)", "Model skrining opportunistic di AS.", "Tanpa rancangan temporal CCA-MI-IPW."],
            ["11", "Debray et al. (2015)", "Interpretasi validasi eksternal model.", "Tidak fokus pada prediktor hilang."],
            ["12", "Van Calster et al. (2019)", "Kalibrasi sebagai evaluasi utama.", "Tidak membahas CCA, MI, atau IPW."],
        ],
        [0.9, 2.5, 5.2, 5.4],
        keep_together=False,
    )
    add_body_paragraph(
        document,
        "Berdasarkan peta studi tersebut, penelitian berfokus pada bagaimana keputusan CCA, MI, dan "
        "IPW memengaruhi evaluasi model yang sama pada periode NHANES berbeda, dengan outcome HbA1c "
        "teramati dan coverage prediksi dilaporkan secara eksplisit. Rumusan ini menempatkan penelitian "
        "sebagai evaluasi empiris atas trade-off strategi, bukan sebagai klaim bahwa pendekatan lain "
        "tidak pernah digunakan.",
    )

    add_heading(document, "2.2 Tinjauan Teoritis", 2)
    add_heading(document, "2.2.1 Disglikemia dan HbA1c", 3)
    for paragraph in (
        "HbA1c menggambarkan paparan glukosa rata-rata beberapa bulan terakhir dan digunakan "
        "dalam kriteria diagnosis serta identifikasi prediabetes. Ambang HbA1c >= 5,7% dipakai "
        "sebagai outcome skrining agar model dapat mempelajari faktor yang tersedia sebelum atau "
        "bersamaan dengan pemeriksaan. Nilai tunggal HbA1c dalam survei tetap tidak menggantikan "
        "konfirmasi diagnosis menurut pedoman klinis (American Diabetes Association Professional "
        "Practice Committee, 2024).",
        "Pilihan HbA1c memiliki konsekuensi metodologis: hasil laboratorium harus diperlakukan "
        "sebagai reference outcome dan tidak boleh dimasukkan ke panel prediktor. Pada evaluasi temporal, "
        "hanya peserta dengan HbA1c teramati yang digunakan untuk evaluasi akurasi sehingga hasil "
        "tidak bergantung pada imputasi outcome.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "2.2.2 NHANES sebagai Sumber Data", 3)
    for paragraph in (
        "NHANES merupakan survei potong lintang berulang terhadap populasi sipil noninstitusional "
        "Amerika Serikat yang menggabungkan wawancara rumah tangga, pemeriksaan Mobile Examination "
        "Center, dan laboratorium. Karena siklusnya terpisah menurut waktu, data dapat dipakai untuk "
        "menguji apakah kinerja model berubah pada periode survei yang lebih baru.",
        "Penggunaan NHANES membutuhkan perhatian pada pedoman setiap periode. File 2017-Maret "
        "2020 adalah file pre-pandemi gabungan 3,2 tahun dan tidak boleh diperlakukan sebagai satu "
        "siklus dua tahun biasa. Untuk outcome HbA1c 2021-2023, dokumentasi GHB_L menyediakan bobot "
        "phlebotomy WTPH2YR. Bobot digunakan secara hati-hati pada sensitivitas deskriptif, sedangkan "
        "analisis primer berfokus pada evaluasi model sampel analitik (Akinbami et al., 2022; NCHS, 2024a; NCHS, 2024b).",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "2.2.3 Model Prediksi dan Validasi Temporal", 3)
    for paragraph in (
        "Model prediksi menggabungkan beberapa prediktor untuk menghasilkan probabilitas outcome. "
        "Diskriminasi menunjukkan kemampuan membedakan peserta dengan dan tanpa outcome, tetapi "
        "tidak menunjukkan apakah probabilitas yang dihasilkan sesuai dengan frekuensi outcome. "
        "Karena itu, kalibrasi harus dinilai bersama AUROC dan metrik klasifikasi lain (Van Calster et al., 2019).",
        "Validasi temporal mempertahankan urutan waktu antara pengembangan dan pengujian. Rancangan "
        "ini tidak membuktikan generalisasi ke seluruh setting, tetapi memberikan pengujian lebih "
        "realistis dibanding pemisahan acak ketika distribusi peserta, outcome, atau kelengkapan "
        "prediktor dapat berubah. Interpretasi external validation perlu mempertimbangkan perubahan "
        "case-mix, outcome frequency, dan hubungan prediktor-outcome (Debray et al., 2015; Riley et al., 2024).",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "2.2.4 Data Hilang dan Complete-Case Analysis", 3)
    for paragraph in (
        "Data hilang dapat muncul karena pertanyaan tidak dijawab, pemeriksaan tidak dilakukan, "
        "atau komponen survei tidak tersedia bagi sebagian peserta. Pada CCA, model dibangun hanya "
        "dari peserta dengan semua prediktor lengkap. Pendekatan ini mudah diterapkan, tetapi dapat "
        "mengurangi ukuran sampel dan coverage saat prediksi diberikan kepada peserta baru.",
        "CCA tidak selalu salah, tetapi validitasnya bergantung pada mekanisme missingness dan model "
        "analitik. Pada prediction modeling, pembatasan CCA perlu dibandingkan dengan strategi lain "
        "pada populasi dan outcome yang sama, bukan hanya dinilai berdasarkan kemudahan implementasi "
        "(Vergouwe et al., 2010; White & Carlin, 2010).",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "2.2.5 Multiple Imputation", 3)
    for paragraph in (
        "Multiple Imputation by Chained Equations atau MICE mengisi nilai hilang secara berulang "
        "berdasarkan model kondisional tiap variabel. Hasilnya adalah beberapa dataset lengkap yang "
        "mewakili ketidakpastian imputasi. Dalam konteks prediction modeling, imputation model harus "
        "dibangun hanya dari data pengembangan agar informasi periode temporal test tidak bocor ke "
        "tahap pelatihan.",
        "Secara umum outcome dapat dipakai sebagai auxiliary variable ketika fitting imputasi data "
        "pengembangan untuk mempertahankan hubungan prediktor-outcome. Namun, MI primer penelitian "
        "ini bersifat outcome-blind agar merepresentasikan skenario skrining; outcome tidak digunakan "
        "pada imputasi development, validation, maupun evaluasi temporal. Outcome-assisted MI hanya "
        "dapat dilakukan sebagai sensitivitas terpisah pada development (White et al., 2011). Li et al. "
        "(2021) menunjukkan bahwa peran outcome dalam model imputasi juga bergantung pada estimand "
        "evaluasi performa; bukti tersebut tidak boleh dipindahkan begitu saja ke imputasi saat deployment.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "2.2.6 Inverse-Probability Weighting", 3)
    for paragraph in (
        "IPW memodelkan peluang seorang peserta memiliki panel prediktor lengkap. Complete cases "
        "yang memiliki peluang kelengkapan rendah mendapat bobot lebih besar pada saat pelatihan. "
        "Pendekatan ini dapat membantu mengurangi perubahan komposisi data latih apabila model "
        "completion probability mencakup auxiliary variables yang relevan.",
        "IPW bergantung pada positivity dan kestabilan bobot. Karena bobot sangat ekstrem dapat "
        "meningkatkan varians, distribusi bobot, effective sample size, dan sensitivity trimming perlu "
        "dilaporkan. IPW untuk complete-case training tidak meningkatkan coverage prediksi test secara "
        "langsung; perannya adalah mengubah estimasi model dari complete cases (Seaman & White, 2013).",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "2.2.7 Perbandingan Strategi", 3)
    add_caption(document, "2.2 Karakteristik strategi penanganan prediktor hilang", "Tabel")
    add_table(
        document,
        ["Strategi", "Pengembangan", "Temporal test", "Trade-off utama"],
        [
            ["CCA", "Complete cases saja.", "Complete cases saja.", "Sederhana, tetapi coverage turun."],
            ["MI", "Beberapa dataset hasil imputasi.", "Imputer dari development; tanpa outcome test.", "Coverage naik; bergantung MAR dan model imputasi."],
            ["IPW", "Complete cases dengan completion weight.", "Complete cases saja.", "Mengoreksi seleksi; bobot dapat ekstrem."],
            ["Reduced", "Panel prediktor availability tinggi.", "Peserta lengkap untuk panel reduced.", "Coverage naik; informasi prediktor berkurang."],
        ],
        [2.0, 4.3, 3.7, 4.0],
    )

    add_heading(document, "2.2.8 Kalibrasi, Coverage, dan Subgroup", 3)
    for paragraph in (
        "AUROC dapat tetap tinggi ketika probabilitas model tidak terkalibrasi. Brier score, "
        "calibration-in-the-large, dan calibration slope digunakan untuk menilai aspek yang berbeda. "
        "Semua metrik perlu dilaporkan dengan confidence interval agar perbedaan antarstrategi tidak "
        "ditafsirkan hanya dari satu estimasi titik.",
        "Coverage prediksi adalah proporsi peserta eligibel dengan outcome teramati yang menerima "
        "probabilitas dari strategi tertentu. Metrik ini penting karena model yang tampak baik pada "
        "complete cases mungkin tidak tersedia bagi peserta dengan data tidak lengkap. Perubahan "
        "coverage dan performa menurut usia, jenis kelamin, serta ras/etnis akan dilaporkan sebagai "
        "deskripsi subgroup, tanpa menyatakan fairness atau kausalitas yang tidak diuji.",
    ):
        add_body_paragraph(document, paragraph)


def add_chapter_three(document: Document, figures: dict[str, Path]) -> None:
    add_heading(document, "BAB III", 1)
    add_heading(document, "METODE PENELITIAN", 1)
    add_body_paragraph(
        document,
        "Bab ini menjelaskan desain kuantitatif komparatif, sumber data, cohort, panel prediktor, "
        "pembagian temporal, strategi missing data, dan evaluasi. Seluruh keputusan yang dapat "
        "mempengaruhi evaluasi temporal ditetapkan dari data pengembangan dan tidak diubah menggunakan hasil Agustus 2021-Agustus "
        "2023.",
    )

    add_heading(document, "3.1 Paradigma Penelitian", 2)
    for paragraph in (
        "Penelitian menggunakan paradigma kuantitatif dengan desain observasional retrospektif dan "
        "eksperimen komparatif. Unit analisis adalah peserta NHANES. Variabel perlakuan analitik adalah "
        "strategi penanganan prediktor hilang: CCA, MI, IPW, dan reduced availability-oriented model.",
        "Outcome evaluasi mencakup coverage, diskriminasi, kalibrasi, dan metrik threshold pada data "
        "temporal. Penelitian tidak menafsirkan perbedaan antarstrategi sebagai efek kausal dari "
        "missingness; hasil hanya menunjukkan konsekuensi empiris strategi pada data dan protocol ini.",
    ):
        add_body_paragraph(document, paragraph)
    hypotheses = [
        "H1: Strategi penanganan prediktor hilang menghasilkan perbedaan coverage prediksi pada setiap periode temporal.",
        "H2: Strategi penanganan prediktor hilang menghasilkan perbedaan diskriminasi dan kalibrasi pada temporal test.",
        "H3: Perbedaan antarstrategi tetap dapat diamati setelah evaluasi dibatasi pada common complete-case temporal test dan pada analisis sensitivitas yang telah ditetapkan.",
    ]
    for item in hypotheses:
        add_body_paragraph(document, item)

    add_heading(document, "3.2 Metode Penelitian", 2)
    add_heading(document, "3.2.1 Studi Literatur", 3)
    for paragraph in (
        "Studi literatur akan menggunakan PubMed, Scopus, IEEE Xplore, Google Scholar, serta "
        "citation chaining. Kombinasi istilah mencakup 'NHANES', 'prediabetes OR dysglycemia', "
        "'prediction model', 'missing predictor', 'complete-case', 'multiple imputation', "
        "'inverse probability weighting', dan 'temporal validation'.",
        "Kriteria inklusi adalah studi prediction model atau metodologi data hilang yang relevan, "
        "berbahasa Inggris atau Indonesia, mempunyai full text atau metadata terverifikasi, dan "
        "diterbitkan pada jurnal atau prosiding yang dapat ditelusuri. Tanggal pencarian, string "
        "kueri, artikel yang dikeluarkan, alasan eksklusi, dan hasil ekstraksi akan dicatat dalam "
        "literature matrix. Telaah literatur digunakan untuk menyusun konteks ilmiah dan interpretasi "
        "hasil, bukan untuk menyatakan kebaruan absolut.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "3.2.2 Sumber Data dan Komponen", 3)
    add_body_paragraph(
        document,
        "Data berasal dari file XPT NHANES publik. Seluruh file akan diunduh dari URL resmi CDC dan "
        "dicatat dalam manifest berisi URL, checksum, ukuran file, tanggal akses, dan siklus survei. "
        "Tidak ada rekam medis institusional atau data identitas personal yang digunakan.",
    )
    add_caption(document, "3.1 Komponen NHANES dan perannya", "Tabel")
    add_table(
        document,
        ["Komponen", "Variabel utama", "Peran"],
        [
            ["DEMO", "RIDAGEYR, RIAGENDR, RIDRETH3, DMDEDUC2, INDFMPIR, RIDEXPRG", "Eligibility, demografi, sosial-ekonomi, dan kehamilan."],
            ["DIQ", "DIQ010", "Mengecualikan peserta yang melaporkan diagnosis diabetes."],
            ["GHB", "LBXGH", "Reference outcome HbA1c; sumber bobot phlebotomy 2021-2023."],
            ["BMX", "BMXBMI, BMXWAIST", "Prediktor antropometri."],
            ["BPXO", "BPXSY/BPXOSY dan BPXDI/BPXODI", "Rerata tekanan darah sistolik dan diastolik."],
            ["BPQ", "BPQ020", "Riwayat hipertensi terlapor."],
            ["SMQ", "SMQ020", "Riwayat pernah merokok."],
        ],
        [2.0, 5.0, 7.0],
    )

    add_heading(document, "3.2.3 Definisi Cohort dan Outcome", 3)
    for paragraph in (
        "Cohort primer mencakup peserta dengan usia >= 20 tahun, DIQ010 = 2, dan LBXGH teramati. "
        "Peserta dengan RIDEXPRG = 1 dikeluarkan sebagai kehamilan yang diketahui. NHANES hanya "
        "merilis status kehamilan bagi perempuan usia 20-44 tahun; kode 3 berarti status tidak dapat "
        "ditentukan. Analisis primer mempertahankan kode 3 dan sensitivitas ketat mengecualikan "
        "perempuan usia 20-44 tahun dengan RIDEXPRG != 2.",
        "Outcome primer adalah indikator HbA1c >= 5,7%. Outcome sekunder adalah HbA1c >= 6,5%. "
        "Peserta tidak dikeluarkan karena prediktor hilang pada tahap eligibility, karena tindakan "
        "tersebut akan menghapus populasi yang diperlukan untuk membandingkan CCA, MI, dan IPW.",
    ):
        add_body_paragraph(document, paragraph)
    add_caption(document, "3.2 Rencana audit cohort primer", "Tabel")
    add_table(
        document,
        ["Periode", "Peran", "Keluaran audit yang akan dicatat"],
        [
            ["2011-2016", "Pengembangan", "Peserta eligible, event primer, missingness, dan panel lengkap."],
            ["2017-Maret 2020", "Validasi temporal awal", "Peserta eligible, event primer, missingness, dan panel lengkap."],
            ["2021-2023", "Evaluasi temporal eksploratori", "Peserta eligible, event primer, missingness, dan panel lengkap."],
        ],
        [3.1, 3.9, 7.7],
    )
    add_body_paragraph(
        document,
        "Audit cohort akan dijalankan pada file XPT resmi sebelum pemodelan. Jumlah akhir harus "
        "dihitung ulang bila definisi panel prediktor atau recoding berubah. Audit tidak digunakan "
        "untuk mengklaim mekanisme missingness.",
    )

    add_heading(document, "3.2.4 Harmonisasi dan Panel Prediktor", 3)
    add_body_paragraph(
        document,
        "Panel prediktor ditetapkan sebelum model dilatih dan hanya memuat informasi yang tersedia "
        "tanpa menggunakan nilai HbA1c sebagai input. Kode nonrespons 7 dan 9 pada pendidikan, "
        "riwayat hipertensi, dan riwayat merokok direkode sebagai missing. Rerata tekanan darah "
        "dihitung dari seluruh pembacaan sistolik atau diastolik yang tersedia pada peserta.",
    )
    add_caption(document, "3.3 Panel prediktor dan aturan harmonisasi", "Tabel")
    add_table(
        document,
        ["Kelompok", "Variabel harmonisasi", "Aturan awal"],
        [
            ["Demografi", "age_years, sex_code, race_ethnicity_code", "Usia numerik; jenis kelamin dan RIDRETH3 sebagai kategorik."],
            ["Sosial-ekonomi", "education_code, income_to_poverty_ratio", "DMDEDUC2 kategorik; INDFMPIR kontinu, nilai missing dipertahankan."],
            ["Antropometri", "bmi, waist_cm", "Numerik; tidak dilakukan winsorization sebelum audit outlier terdokumentasi."],
            ["Tekanan darah", "systolic_bp_mean, diastolic_bp_mean", "Rerata pembacaan valid yang tersedia pada BPXO."],
            ["Riwayat", "hypertension_history_code, ever_smoked_code", "BPQ020 dan SMQ020; kode 7/9 menjadi missing."],
        ],
        [2.4, 4.8, 6.8],
    )

    add_heading(document, "3.2.5 Pembagian Temporal dan Penguncian Keputusan", 3)
    add_figure(document, figures["temporal"])
    add_caption(document, "3.1 Rancangan pembagian temporal", "Gambar")
    for paragraph in (
        "Periode 2011-2016 dipakai untuk pengembangan model, internal cross-validation, pemilihan "
        "hyperparameter regularisasi, jumlah imputasi, aturan trimming bobot, serta threshold terpisah "
        "untuk setiap strategi. Periode 2017-Maret 2020 dipakai untuk validasi temporal awal terhadap "
        "pipeline yang telah ditetapkan dari development.",
        "Evaluasi temporal periode terbaru tidak digunakan untuk memilih model, mengubah panel prediktor, atau "
        "mengoptimalkan threshold. Jika perubahan protocol diperlukan setelah evaluasi temporal, perubahan "
        "tersebut dicatat sebagai analisis tambahan dan tidak menggantikan analisis primer.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "3.2.6 Model Prediksi Primer", 3)
    for paragraph in (
        "Model primer adalah elastic-net logistic regression. Variabel kategorik di-one-hot encode, "
        "variabel kontinu distandardisasi berdasarkan parameter data pengembangan, dan parameter "
        "regularisasi dipilih melalui cross-validation berstrata di periode 2011-2016. Pilihan model "
        "ini menjaga fokus penelitian pada strategi data hilang dan memungkinkan interpretasi "
        "probabilitas serta kalibrasi yang lebih langsung.",
        "Proses preprocessing, imputasi, standardisasi, encoding, dan estimasi model akan berada "
        "dalam pipeline yang di-fit hanya pada data pengembangan. Tidak ada informasi peserta pada "
        "periode validasi atau evaluasi temporal yang digunakan untuk mengubah parameter pelatihan.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "3.2.7 Strategi Penanganan Data Hilang", 3)
    add_figure(document, figures["strategies"])
    add_caption(document, "3.2 Perbandingan strategi analitik", "Gambar")
    add_caption(document, "3.4 Definisi operasional empat strategi", "Tabel")
    add_table(
        document,
        ["Strategi", "Pelatihan dan prediksi", "Audit utama"],
        [
            ["CCA", "Complete-case training dan prediction.", "Peserta dan event tanpa prediksi."],
            ["MI", "20 imputasi chained-equation outcome-blind; probabilitas dirata-ratakan.", "Keterbatasan pemetaan kode kategori."],
            ["IPW", "Complete-case training dengan IPW; prediction complete case.", "Positivity, bobot ekstrem, ESS, dan trimming."],
            ["Reduced", "Panel hanya berisi prediktor dengan missingness <= 0,5% pada development.", "Trade-off coverage dan informasi."],
        ],
        [2.0, 7.0, 5.0],
    )
    add_body_paragraph(
        document,
        "MI primer bersifat outcome-blind: outcome tidak digunakan saat fitting imputer pada development "
        "atau membuat prediksi pada periode temporal. Kode kategori yang hilang dipetakan ke kategori "
        "valid terdekat dan keterbatasan praktis ini akan diungkapkan. Untuk IPW, completion model "
        "dibangun dari usia, jenis kelamin, dan ras/etnis yang teramati lengkap pada seluruh peserta.",
    )

    add_heading(document, "3.2.8 Formulasi Analitis", 3)
    add_body_paragraph(
        document,
        "Notasi berikut merangkum perhitungan inti. Y_i adalah outcome primer peserta i, X_i adalah "
        "vektor prediktor, dan R_i adalah indikator bahwa seluruh panel prediktor primer peserta i lengkap. "
        "Persamaan (3.1) sampai (3.5) dirujuk pada penjelasan setiap strategi berikut.",
    )
    add_body_paragraph(
        document,
        "Model primer. Persamaan (3.1) menyatakan probabilitas outcome, sedangkan Persamaan (3.2) "
        "menyatakan fungsi objektif logistic regression ber-regularisasi elastic-net.",
        bold_prefix="Model primer. ",
    )
    add_equation(document, logistic_probability_equation(), "3.1")
    add_equation(document, elastic_net_equation(), "3.2")
    add_body_paragraph(
        document,
        "Pada Persamaan (3.2), parameter α mengatur campuran penalti L1 dan L2, sedangkan λ mengatur kekuatan regularisasi. "
        "Implementasi scikit-learn menyatakan kekuatan regularisasi dengan C yang berbanding terbalik dengan λ.",
    )
    add_body_paragraph(
        document,
        "Multiple Imputation. Persamaan (3.3) menyatakan bahwa untuk M = 20 imputasi, probabilitas akhir adalah rata-rata probabilitas dari setiap model imputasi.",
        bold_prefix="Multiple Imputation. ",
    )
    add_equation(document, multiple_imputation_equation(), "3.3")
    add_body_paragraph(
        document,
        "Inverse-Probability Weighting. Persamaan (3.4) menyatakan bobot stabil dari peluang complete case pada development; "
        "bobot hanya dipakai saat melatih model IPW pada peserta dengan R_i = 1.",
        bold_prefix="Inverse-Probability Weighting. ",
    )
    add_equation(document, ipw_equation(), "3.4")
    add_body_paragraph(
        document,
        "Effective Sample Size. Persamaan (3.5) menghitung ESS, yaitu jumlah informasi efektif setelah pembobotan IPW, yang dilaporkan pada Tahap 8.",
        bold_prefix="Effective Sample Size. ",
    )
    add_equation(document, effective_sample_size_equation(), "3.5")

    add_heading(document, "3.2.9 Evaluasi Kinerja", 3)
    add_figure(document, figures["evaluation"])
    add_caption(document, "3.3 Kerangka evaluasi setiap strategi", "Gambar")
    add_caption(document, "3.5 Metrik evaluasi", "Tabel")
    add_table(
        document,
        ["Dimensi", "Metrik", "Interpretasi"],
        [
            ["Coverage", "Proporsi peserta dengan prediksi", "Kelayakan strategi untuk peserta dengan outcome teramati."],
            ["Diskriminasi", "AUROC dan AUPRC", "Pemisahan peserta dengan dan tanpa outcome."],
            ["Kalibrasi", "Brier score, calibration-in-the-large, slope", "Kesesuaian probabilitas dan outcome teramati."],
            ["Threshold", "Sensitivity, specificity, PPV, NPV", "Threshold terpisah per strategi dikunci dari development."],
            ["Presisi", "95% CI bootstrap berstrata", "Presisi metrik individual, bukan uji selisih antarstrategi."],
            ["Distribusi skor", "Median, IQR, P5-P95, prevalensi per kuintil", "Sebaran risiko pada peserta yang menerima prediksi."],
            ["IPW", "Distribusi bobot dan ESS", "Stabilitas bobot dan informasi efektif complete cases."],
            ["Subgroup", "Usia, jenis kelamin, ras/etnis", "Deskripsi perubahan coverage dan performance."],
        ],
        [2.2, 4.5, 7.3],
    )
    for paragraph in (
        "Performa primer dilaporkan dengan dua set evaluasi: common complete-case temporal test, "
        "yang memungkinkan perbandingan model pada peserta sama; dan seluruh temporal test dengan "
        "HbA1c teramati, yang menunjukkan coverage aktual setiap strategi. Keduanya diperlukan "
        "karena perbandingan satu set saja dapat mencampur perubahan populasi evaluasi dan perubahan "
        "model.",
        "Confidence interval 95% akan dihitung dengan bootstrap berstrata terhadap outcome untuk "
        "menyatakan ketidakpastian metrik individual. Perbedaan berpasangan antarstrategi memerlukan "
        "analisis tambahan. Brier score dan parameter kalibrasi tidak digantikan oleh accuracy. AUPRC "
        "dilaporkan karena prevalensi outcome berubah antarperiode dan metrik tersebut sensitif terhadap proporsi event.",
    ):
        add_body_paragraph(document, paragraph)

    add_heading(document, "3.2.10 Analisis Sensitivitas", 3)
    sensitivities = [
        "Outcome sekunder HbA1c >= 6,5% pada cohort tanpa diabetes terlapor.",
        "Cohort kehamilan ketat yang mengecualikan perempuan usia 20-44 tahun dengan RIDEXPRG != 2.",
        "Trimming bobot IPW pada batas yang telah ditentukan dan pelaporan perubahan effective sample size.",
        "Sensitivitas bobot NHANES untuk deskripsi prevalence, missingness, dan karakteristik cohort, dengan bobot sesuai dokumentasi komponen HbA1c.",
        "Reduced model untuk memisahkan dampak imputasi dari konsekuensi menghapus prediktor ber-missingness relatif tinggi.",
    ]
    for index, item in enumerate(sensitivities, 1):
        add_numbered_item(document, index, item)

    add_heading(document, "3.2.11 Reproduksibilitas, Etika, dan Batas Klaim", 3)
    for paragraph in (
        "Setiap file resmi akan dicatat dalam manifest berisi sumber URL, checksum SHA-256, ukuran, "
        "dan tanggal akses. Script akan dipisahkan menjadi pengambilan data, harmonisasi cohort, "
        "audit missingness, fitting strategi, evaluasi, dan pembuatan tabel. Seed, versi package, "
        "parameter model, serta keputusan penguncian dicatat dalam file konfigurasi.",
        "NHANES adalah data publik yang telah dideidentifikasi. Penelitian tidak menghubungi peserta "
        "atau memakai data institusional. Status etik tetap akan dikonfirmasi kepada program studi "
        "sesuai kebijakan kampus. Hasil tidak akan dinyatakan sebagai diagnosis, rekomendasi terapi, "
        "manfaat klinis, prevalensi nasional, atau bukti bahwa CCA secara kausal menyebabkan bias.",
    ):
        add_body_paragraph(document, paragraph)

def add_chapter_four(document: Document, figures: dict[str, Path]) -> None:
    add_heading(document, "BAB IV", 1)
    add_heading(document, "PERENCANAAN", 1)
    add_body_paragraph(
        document,
        "Bab ini menjabarkan urutan pelaksanaan dan rancangan pengujian yang akan "
        "dijalankan setelah protocol analisis dikunci. Perencanaan memisahkan pemilihan "
        "keputusan analitis dari evaluasi temporal pada periode terbaru agar hasil tidak dipilih berdasarkan "
        "performa periode evaluasi tersebut.",
    )

    add_heading(document, "4.1 Langkah-Langkah Penelitian", 2)
    add_figure(document, figures["workflow"])
    add_caption(document, "4.1 Tahapan pelaksanaan penelitian", "Gambar")
    steps = [
        "Menyelesaikan systematic search protocol, literature matrix, dan verifikasi dokumentasi NHANES.",
        "Membaca file XPT resmi, memeriksa manifest, lalu mengharmonisasi komponen dan variabel pada lima periode.",
        "Membentuk cohort, mendeskripsikan missingness, serta mencatat seluruh recoding dan audit data.",
        "Melatih model elastic-net dengan CCA, MI, IPW, dan reduced model menggunakan data 2011-2016.",
        "Menggunakan 2017-Maret 2020 untuk validasi temporal awal terhadap pipeline dan threshold yang telah ditetapkan dari development.",
        "Menjalankan evaluasi temporal Agustus 2021-Agustus 2023 sesuai keputusan yang telah dikunci.",
        "Menyusun tabel, visualisasi, interval kepercayaan, pembahasan, dan batas interpretasi hasil.",
    ]
    for index, step in enumerate(steps, 1):
        add_numbered_item(document, index, step)

    add_heading(document, "4.2 Rancangan Pengujian", 2)
    test_plan = [
        "Pengujian audit: memastikan setiap komponen XPT, variabel, kode nonrespons, dan definisi cohort dapat direproduksi pada lima periode.",
        "Pengujian pipeline: memastikan preprocessing di-fit pada development data dan diterapkan tanpa leakage pada kedua periode temporal.",
        "Pengujian strategi: membandingkan CCA, MI, IPW, dan reduced model dengan panel, outcome, dan model primer yang sama.",
        "Pengujian temporal: melakukan validasi awal 2017-Maret 2020, lalu evaluasi temporal terpisah pada Agustus 2021-Agustus 2023 tanpa tuning ulang.",
        "Pengujian pelaporan: membuat tabel coverage, diskriminasi, kalibrasi, threshold, subgroup, dan sensitivitas dengan interval kepercayaan.",
    ]
    for index, item in enumerate(test_plan, 1):
        add_numbered_item(document, index, item)
    add_body_paragraph(
        document,
        "Hasil Bab V nantinya harus memisahkan analisis primer, validasi temporal, sensitivitas, "
        "dan analisis eksploratori. Pemisahan ini mencegah periode evaluasi temporal dipakai berulang kali untuk "
        "mencari konfigurasi yang tampak paling baik.",
    )


def add_chapter_five(document: Document) -> None:
    add_heading(document, "BAB V", 1)
    add_heading(document, "HASIL DAN PEMBAHASAN", 1)
    add_body_paragraph(
        document,
        "Bab ini menyajikan hasil analisis sesuai protocol yang telah ditetapkan, mencakup perbandingan "
        "strategi penanganan prediktor hilang dan evaluasi temporalnya.",
    )

    add_heading(document, "5.1 Hasil", 2)
    add_body_paragraph(
        document,
        "Bagian hasil akan memuat karakteristik cohort, pola missingness, konfigurasi model yang "
        "dikunci, coverage prediksi, diskriminasi, kalibrasi, metrik threshold, interval kepercayaan, "
        "serta hasil analisis subgroup dan sensitivitas untuk setiap strategi.",
    )

    add_heading(document, "5.2 Pembahasan", 2)
    add_body_paragraph(
        document,
        "Pembahasan akan menafsirkan perbedaan CCA, MI, IPW, dan reduced model dalam konteks "
        "seleksi complete case, asumsi missingness, perubahan periode temporal, literatur terdahulu, "
        "dan batas penggunaan model skrining berbasis data survei publik.",
    )


def add_chapter_six(document: Document) -> None:
    add_heading(document, "BAB VI", 1)
    add_heading(document, "PENUTUP", 1)
    add_body_paragraph(
        document,
        "Bab ini disiapkan untuk merangkum jawaban atas pertanyaan penelitian setelah analisis "
        "utama selesai dan dibahas.",
    )

    add_heading(document, "6.1 Kesimpulan", 2)
    add_body_paragraph(
        document,
        "Kesimpulan akan merangkum strategi penanganan data hilang yang menunjukkan trade-off "
        "coverage, diskriminasi, dan kalibrasi pada rancangan temporal ini tanpa menggeneralisasi "
        "temuan melampaui data NHANES.",
    )

    add_heading(document, "6.2 Saran", 2)
    add_body_paragraph(
        document,
        "Saran akan mencakup validasi pada data eksternal lain, evaluasi imputation model yang lebih "
        "luas, penggunaan desain survei penuh bila target inferensi populasi diperlukan, dan pengujian "
        "calon implementasi model pada setting yang relevan.",
    )


def add_references(document: Document) -> None:
    document.add_page_break()
    add_heading(document, "DAFTAR PUSTAKA", 1)
    references = [
        "Akinbami, L. J., Chen, T. C., Davy, O., Ogden, C. L., Fink, S., Clark, J., Riddles, M. K., & Mohadjer, L. K. (2022). National Health and Nutrition Examination Survey, 2017-March 2020 prepandemic file: Sample design, estimation, and analytic guidelines. National Center for Health Statistics. https://doi.org/10.15620/cdc:115434",
        "American Diabetes Association Professional Practice Committee. (2024). 2. Diagnosis and classification of diabetes: Standards of care in diabetes-2024. Diabetes Care, 47(Suppl 1), S20-S42. https://doi.org/10.2337/dc24-S002",
        "Casacchia, N. J., Lenoir, K. M., Rigdon, J., & Wells, B. J. (2024). Development, validation and recalibration of a prediction model for prediabetes: An EHR and NHANES-based study. BMC Medical Informatics and Decision Making, 24, 387. https://doi.org/10.1186/s12911-024-02803-w",
        "De Silva, K., Jonsson, D., & Demmer, R. T. (2020). A combined strategy of feature selection and machine learning to identify predictors of prediabetes. Journal of the American Medical Informatics Association, 27(3), 396-406. https://doi.org/10.1093/jamia/ocz204",
        "Debray, T. P. A., Vergouwe, Y., Koffijberg, H., Nieboer, D., Steyerberg, E. W., & Moons, K. G. M. (2015). A new framework to enhance the interpretation of external validation studies of clinical prediction models. Journal of Clinical Epidemiology, 68(3), 279-289. https://doi.org/10.1016/j.jclinepi.2014.06.018",
        "Li, P., Taylor, J. M. G., Spratt, D. E., Karnes, R. J., & Schipper, M. J. (2021). Evaluation of predictive model performance of an existing model in the presence of missing data. Statistics in Medicine, 40(15), 3477-3498. https://doi.org/10.1002/sim.8978",
        "National Center for Health Statistics. (2021). 2017-March 2020 data documentation, codebook, and frequencies: Glycohemoglobin (P_GHB). https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/P_GHB.htm",
        "National Center for Health Statistics. (2024a). Brief overview of sample design, nonresponse bias assessment, and analytic guidelines for NHANES August 2021-August 2023. https://wwwn.cdc.gov/nchs/nhanes/continuousnhanes/overviewbrief.aspx?Cycle=2021-2023",
        "National Center for Health Statistics. (2024b). August 2021-August 2023 data documentation, codebook, and frequencies: Glycohemoglobin (GHB_L). https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2021/DataFiles/GHB_L.htm",
        "Riley, R. D., Archer, L., Snell, K. I. E., Ensor, J., Dhiman, P., Martin, G. P., Bonnett, L. J., & Collins, G. S. (2024). Evaluation of clinical prediction models (part 2): How to undertake an external validation study. BMJ, 384, e074820. https://doi.org/10.1136/bmj-2023-074820",
        "Seaman, S. R., & White, I. R. (2013). Review of inverse probability weighting for dealing with missing data. Statistical Methods in Medical Research, 22(3), 278-295. https://doi.org/10.1177/0962280210395740",
        "Tasnia, R., & Obeng-Gyasi, E. (2026). Evaluating machine learning models for classifying diabetes using demographic, clinical, lifestyle, anthropometric, and environmental exposure factors. Toxics, 14(1), 76. https://doi.org/10.3390/toxics14010076",
        "Van Calster, B., McLernon, D. J., van Smeden, M., Wynants, L., & Steyerberg, E. W. (2019). Calibration: The Achilles heel of predictive analytics. BMC Medicine, 17, 230. https://doi.org/10.1186/s12916-019-1466-7",
        "Vergouwe, Y., Royston, P., Moons, K. G. M., & Altman, D. G. (2010). Development and validation of a prediction model with missing predictor data: A practical approach. Journal of Clinical Epidemiology, 63(2), 205-214. https://doi.org/10.1016/j.jclinepi.2009.03.017",
        "White, I. R., & Carlin, J. B. (2010). Bias and efficiency of multiple imputation compared with complete-case analysis for missing covariate values. Statistics in Medicine, 29(28), 2920-2931. https://doi.org/10.1002/sim.3944",
        "White, I. R., Royston, P., & Wood, A. M. (2011). Multiple imputation using chained equations: Issues and guidance for practice. Statistics in Medicine, 30(4), 377-399. https://doi.org/10.1002/sim.4067",
        "Xu, Q., Yu, R., Qiu, H., Jiang, Y., Ball, J., Xu, C., & Sun, J. (2026). Machine learning-based prediction model construction for type 2 diabetes mellitus: A comparison of algorithms and multilevel risk factor analysis. Journal of Diabetes Research, 2026, 4525736. https://doi.org/10.1155/jdr/4525736",
        "Zhang, L., Zhang, Z., Zhang, Y., Hu, G., & Chen, L. (2014). Evaluation of Finnish Diabetes Risk Score in screening undiagnosed diabetes and prediabetes among U.S. adults by gender and race: NHANES 1999-2010. PLoS ONE, 9(5), e97865. https://doi.org/10.1371/journal.pone.0097865",
        "Zhang, Y., Hu, G., Zhang, L., Mayo, R., & Chen, L. (2015). A novel testing model for opportunistic screening of pre-diabetes and diabetes among U.S. adults. PLoS ONE, 10(3), e0120382. https://doi.org/10.1371/journal.pone.0120382",
    ]
    for reference in references:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(1.0)
        paragraph.paragraph_format.first_line_indent = Cm(-1.0)
        paragraph.paragraph_format.line_spacing = 1.0
        paragraph.paragraph_format.space_after = Pt(4)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        paragraph.add_run(reference)


def build_document() -> None:
    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(f"Template proposal tidak ditemukan: {TEMPLATE_PATH}")

    figures = make_figures()
    document = Document(TEMPLATE_PATH)
    clear_template_body(document)
    set_document_defaults(document)
    document.core_properties.title = TITLE
    document.core_properties.author = "Muhamad Al Fariz"
    document.core_properties.subject = "Proposal skripsi NHANES missing data"
    document.core_properties.comments = "Proposal skripsi NHANES missing data."

    add_cover(document)
    add_front_matter(document)
    add_chapter_one(document)
    document.add_page_break()
    add_chapter_two(document)
    document.add_page_break()
    add_chapter_three(document, figures)
    document.add_page_break()
    add_chapter_four(document, figures)
    document.add_page_break()
    add_chapter_five(document)
    document.add_page_break()
    add_chapter_six(document)
    add_references(document)
    document.save(OUTPUT_PATH)
    print(f"Wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    build_document()
