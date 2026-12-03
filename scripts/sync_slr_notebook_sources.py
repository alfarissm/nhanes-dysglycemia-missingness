#!/usr/bin/env python3
"""Embed new SLR source modules into the canonical notebook without executing them.

The project treats ``notebooks/02_slr_pubmed.ipynb`` as the canonical execution
and documentation surface. This synchronizer adds isolated module cells for the
two new provisional-review scripts, refreshes their SHA-256 metadata, and checks
that all notebook code cells compile. It never runs a search, retrieval, or
review workflow.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_PATH = ROOT / "notebooks" / "02_slr_pubmed.ipynb"
MODULES = (
    {
        "filename": "build_cross_source_provisional_full_text_review.py",
        "variable": "slr_build_cross_source_provisional_full_text_review",
        "markdown_id": "slr-provisional-full-text-review-markdown",
        "code_id": "slr-provisional-full-text-review-source",
        "heading": "### Source code: `build_cross_source_provisional_full_text_review.py`",
        "description": (
            "Modul ini membangun paket penilaian full-text eksternal yang sepenuhnya "
            "turunan dan provisional: ledger eligibility, unresolved-access ledger, "
            "CHARMS-style extraction, PROBAST-style signalling, accounting PRISMA, dan "
            "worksheet audit. Ia tidak mengubah export, ledger historis, atau source text."
        ),
    },
    {
        "filename": "run_limited_openalex_citation_chaining.py",
        "variable": "slr_run_limited_openalex_citation_chaining",
        "markdown_id": "slr-limited-citation-chaining-markdown",
        "code_id": "slr-limited-citation-chaining-source",
        "heading": "### Source code: `run_limited_openalex_citation_chaining.py`",
        "description": (
            "Modul ini mengarsipkan metadata publik OpenAlex untuk citation chaining "
            "terbatas, deduplikasi terhadap antrean kanonik, dan screening title/abstract "
            "provisional. Modul tidak mengambil full text baru dan tidak membuat keputusan final."
        ),
    },
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def markdown_cell(identifier: str, heading: str, description: str) -> dict[str, Any]:
    return {
        "cell_type": "markdown",
        "id": identifier,
        "metadata": {},
        "source": [heading + "\n", "\n", description + "\n"],
    }


def module_cell(identifier: str, filename: str, variable: str, source: str) -> dict[str, Any]:
    code = (
        f"{variable}_source = r'''{source}'''\n"
        f"{variable} = ModuleType('{variable}')\n"
        f"{variable}.__dict__['NOTEBOOK_PROJECT_ROOT'] = NOTEBOOK_PROJECT_ROOT\n"
        f"exec(compile({variable}_source, '{filename}', 'exec'), {variable}.__dict__)\n"
        f"print('Loaded isolated SLR module: {variable}')\n"
    )
    return {
        "cell_type": "code",
        "execution_count": None,
        "id": identifier,
        "metadata": {},
        "outputs": [],
        "source": code.splitlines(keepends=True),
    }


def find_cell(cells: list[dict[str, Any]], identifier: str) -> int | None:
    for index, cell in enumerate(cells):
        if cell.get("id") == identifier:
            return index
    return None


def update_modules_cell(cells: list[dict[str, Any]]) -> None:
    target = next(
        (cell for cell in cells if cell.get("cell_type") == "code" and "SLR_MODULES = {" in "".join(cell.get("source", []))),
        None,
    )
    if target is None:
        raise ValueError("Could not locate the SLR_MODULES notebook cell.")
    text = "".join(target["source"])
    additions = []
    for item in MODULES:
        key = item["filename"].removesuffix(".py")
        variable = item["variable"]
        if f"'{key}':" not in text:
            additions.append(f"    '{key}': {variable},\n")
    if additions:
        marker = "}\nprint('Modul SLR siap:', ', '.join(SLR_MODULES))"
        if marker not in text:
            raise ValueError("Unexpected SLR_MODULES cell ending.")
        text = text.replace(marker, "".join(additions) + marker)
        target["source"] = text.splitlines(keepends=True)


def update_status_cell(cells: list[dict[str, Any]]) -> None:
    target = next(
        (cell for cell in cells if cell.get("cell_type") == "markdown" and "## Status SLR" in "".join(cell.get("source", []))),
        None,
    )
    if target is None:
        raise ValueError("Could not locate the Status SLR notebook cell.")
    text = (
        "## Status SLR\n\n"
        "Semua 959 record eksternal telah melalui assisted title/abstract first pass; 250 kandidat menjalani legal retrieval, dan 57 full text legal telah dinilai secara provisional. "
        "Paket full-text review tetap terpisah dan tidak membuat keputusan final. Citation chaining OpenAlex yang dibatasi dari delapan seed menghasilkan 38 kandidat full-text-review baru, 77 background, 191 exclude, dan 27 konflik identitas yang belum dipecahkan. "
        "Semua keputusan memerlukan audit pengguna/pembimbing. Tidak ada retrieval full text baru atau keputusan eligibility final yang dijalankan oleh citation-chain module; O03 tetap 200/223 dan 23 record tidak diambil bukan exclusion.\n"
    )
    target["source"] = text.splitlines(keepends=True)


def validate_notebook(notebook: dict[str, Any]) -> None:
    if notebook.get("nbformat") != 4:
        raise ValueError("Expected nbformat 4 notebook.")
    for index, cell in enumerate(notebook.get("cells", [])):
        if cell.get("cell_type") == "code":
            compile("".join(cell.get("source", [])), f"notebook_cell_{index}", "exec")


def sync(notebook_path: Path, write: bool) -> bool:
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    original = json.dumps(notebook, ensure_ascii=False, sort_keys=True)
    cells = notebook.get("cells")
    if not isinstance(cells, list):
        raise ValueError("Notebook does not contain a cell list.")
    changed = False
    insertion_index = next(
        (index for index, cell in enumerate(cells) if cell.get("cell_type") == "markdown" and "## Akses Fungsi SLR" in "".join(cell.get("source", []))),
        None,
    )
    if insertion_index is None:
        raise ValueError("Could not locate the module insertion point.")
    for item in MODULES:
        source_path = ROOT / "scripts" / item["filename"]
        source = source_path.read_text(encoding="utf-8")
        code_index = find_cell(cells, item["code_id"])
        markdown_index = find_cell(cells, item["markdown_id"])
        new_markdown = markdown_cell(item["markdown_id"], item["heading"], item["description"])
        new_code = module_cell(item["code_id"], item["filename"], item["variable"], source)
        if markdown_index is None and code_index is None:
            cells[insertion_index:insertion_index] = [new_markdown, new_code]
            insertion_index += 2
        elif markdown_index is not None and code_index is not None:
            if cells[markdown_index] != new_markdown:
                cells[markdown_index] = new_markdown
            if cells[code_index] != new_code:
                cells[code_index] = new_code
        else:
            raise ValueError(f"Partial existing notebook cells for {item['filename']}; refusing ambiguous repair.")

    update_modules_cell(cells)
    update_status_cell(cells)
    project_meta = notebook.setdefault("metadata", {}).setdefault("nhanes_project", {})
    embedded_hashes = project_meta.setdefault("embedded_source_sha256", {})
    for item in MODULES:
        embedded_hashes[item["filename"]] = sha256(ROOT / "scripts" / item["filename"])
    project_meta["source_hash_last_updated"] = "2026-10-04"
    validate_notebook(notebook)
    after = json.dumps(notebook, ensure_ascii=False, sort_keys=True)
    changed = original != after
    if write and changed:
        notebook_path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notebook", type=Path, default=NOTEBOOK_PATH)
    parser.add_argument("--write", action="store_true", help="write the validated synchronization; default is check only")
    args = parser.parse_args()
    changed = sync(args.notebook.resolve(), args.write)
    print("Notebook requires synchronization." if changed and not args.write else "Notebook synchronization complete." if changed else "Notebook is already synchronized.")


if __name__ == "__main__":
    main()
