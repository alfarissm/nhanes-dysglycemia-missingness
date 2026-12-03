"""Tidy the canonical notebook without executing its analysis cells.

Preserve cell order, stored outputs, execution counts, embedded source payloads,
and the AST of every code cell. Only documentation, formatting, and presentation
metadata change. Originals and restoration instructions are archived first.
"""
from pathlib import Path
from datetime import datetime
from copy import deepcopy
from collections import Counter
import ast
import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys

import nbformat
from nbconvert import HTMLExporter
from bs4 import BeautifulSoup

ROOT = Path(r"D:\skripsi")
PROJECT = ROOT / "pivot_missingness_disglikemia_nhanes"
NOTEBOOK = PROJECT / "notebooks/01_analisis_nhanes.ipynb"
HTML = NOTEBOOK.with_suffix(".html")
GUIDE = PROJECT / "notebooks/README_analisis.md"
LOG = ROOT / "99_Arsip_Dokumen/RIWAYAT_VERSI.md"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
RUN = ROOT / "99_Arsip_Dokumen" / ("rapi_notebook_" + STAMP)
RUN.mkdir(parents=True)
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
digest = lambda v: hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
source = lambda c: "".join(c["source"]) if isinstance(c["source"], list) else c["source"]

before_hash = sha(NOTEBOOK)
for p in [NOTEBOOK, HTML, GUIDE, LOG, PROJECT / "README.md"]:
    if p.exists():
        shutil.copy2(p, RUN / p.name)
old = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
assert len(old["cells"]) == 74, "Inspect manually if the original notebook structure has changed."
assert Counter(c["cell_type"] for c in old["cells"]) == {"code": 39, "markdown": 35}
protected = [ROOT / "proposal_Skripsi_Muhamad Al Fariz_NHANES_Missingness.docx"]
for folder in [PROJECT / "results", PROJECT / "data/processed/rerun_20260921",
               PROJECT / "docs/analisis_tambahan_r0_kalibrasi_20261104_090604",
               PROJECT / "docs/tahap9_hasil_rerun_20261003_v3", PROJECT / "scripts"]:
    protected += [p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
protected += [p for p in NOTEBOOK.parent.glob("*.ipynb") if p != NOTEBOOK]
protected += list((ROOT / "publikasi_MALCOM").glob("Artikel_MALCOM*.docx"))
protected += list((ROOT / "publikasi_MALCOM").glob("Artikel_MALCOM*.pdf"))
protected_hashes = {str(p): sha(p) for p in protected}
(RUN / "backup_manifest.json").write_text(json.dumps({
    "notebook": str(NOTEBOOK), "before_sha256": before_hash,
    "backup": str(RUN / NOTEBOOK.name), "protected_input_hashes": protected_hashes,
}, indent=2), encoding="utf-8")

def heading(anchor, title, body=""):
    return f'<a id="{anchor}"></a>\n\n{title}\n\n{body}'.rstrip() + "\n"

MARKDOWN = {
    0: heading("awal", "# Analisis NHANES — Penanganan Prediktor Hilang", """
**Notebook utama · Tahap 5–10 · CCA, MI, IPW, IPW-trimmed, dan reduced model**

Notebook ini memuat kode analisis, pemeriksaan, tabel, dan gambar yang sudah tersimpan.
Fokus penelitian adalah **cakupan prediksi dan kalibrasi skrining disglikemia**, bukan
diagnosis klinis final atau prediksi kejadian diabetes pada masa mendatang.

> **Status perapihan:** hanya dokumentasi, format kode, dan metadata tampilan yang
> dirapikan. Sel analisis tidak dijalankan ulang. Output dan nomor eksekusi merupakan
> rekaman historis yang dipertahankan, bukan bukti eksekusi baru pada tanggal perapihan.
"""),
    1: heading("panduan-eksekusi", "## Panduan penggunaan dan keamanan eksekusi", """
| Penanda | Arti saat sel dijalankan |
| --- | --- |
| **Persiapan / definisi** | Mengatur lokasi, mendefinisikan fungsi, atau memuat kode tertanam; belum menjalankan training/bootstrap. |
| **Baca-saja / pratinjau** | Membaca artefak tersimpan dan dapat menghitung ringkasan untuk tampilan, tanpa menyimpan ulang hasil analisis. |
| **EKSEKUSI MANUAL** | Dapat membangun cohort, melatih model, menjalankan bootstrap, atau menulis artefak. Jalankan hanya bila memang diperlukan. |

1. **Untuk membaca hasil:** cukup buka notebook; output yang sudah tersimpan langsung tersedia.
2. **Untuk menyegarkan tampilan:** jalankan sel persiapan yang diperlukan dan sel baca-saja
   secara berurutan. Tahap 10 mempunyai persiapan mandiri dan tidak memerlukan rerun Tahap 5–9.
3. **Jangan gunakan Run All atau Run All Above**, karena jalurnya melewati sel manual.
   Label/tag manual adalah peringatan, bukan pengaman otomatis yang membuat Run All aman.
4. Bila perlu reproduksi, periksa protokol, lokasi tujuan, dan pemeriksaan keberadaan output.
   Jangan memakai `overwrite`, menghapus hasil historis, atau mengganti folder aktif sekadar untuk membaca hasil.
5. Berhenti dan periksa keluaran setelah setiap eksekusi manual; jangan menjalankan beberapa run sekaligus.

**Catatan output lama:** nomor `In [...]` berasal dari beberapa sesi kernel, sehingga tidak
harus berurutan. Pesan seperti “menunggu review” atau petunjuk Run All Above dalam rekaman
lama bukan instruksi baru; ikuti panduan di atas. Widget progress historis mungkin tidak
tersedia pada kernel lain, tetapi tabel dan PNG tetap tersimpan. Tampilan tabel yang
dipotong pandas bukan seluruh isi CSV; rujuk berkas sumber untuk baris lengkap.
"""),
    2: heading("navigasi", "## Navigasi notebook", """
| Bagian | Tujuan dan keluaran utama |
| --- | --- |
| [Persiapan](#persiapan) | Lokasi proyek, artefak aktif, dan helper progress. |
| [Tahap 5 — Audit dan cohort](#tahap-5) | Audit XPT, definisi cohort, serta ringkasan peserta. |
| [Tahap 6 — Pipeline dan smoke test](#tahap-6) | Definisi model dan pemeriksaan kesiapan teknis; bukan hasil primer. |
| [Tahap 7 — Hasil primer](#tahap-7) | Helper training serta tampilan hasil yang sudah tersedia. |
| [Tahap 8 — Evaluasi lanjutan](#tahap-8) | Bootstrap primer, ESS IPW, distribusi skor, sensitivitas, dan benchmark. |
| [Tahap 9 — Pelaporan](#tahap-9) | Kode pembuat tabel/gambar serta pratinjau empat grafik tersimpan. |
| [Tahap 10 — Tambahan R=0 dan kalibrasi](#tahap-10) | Analisis post hoc eksploratori, ringkasan tiga populasi, IK R=0, dan kurva kalibrasi. |
| [Panduan membaca metrik](#panduan-metrik) | Populasi evaluasi, diskriminasi, kalibrasi, dan batas interpretasi. |

**Jalur baca singkat:** Tahap 5.3 → Tahap 7.2 → Tahap 8.1.1/8.2/8.3 → Tahap 9B.2 → Tahap 10.2–10.4.
Tidak perlu mengaktifkan sel manual untuk jalur baca ini.

**Ruang lingkup:** notebook ini khusus analisis NHANES. SLR berada di
[`02_slr_pubmed.ipynb`](02_slr_pubmed.ipynb) dan tidak dijalankan di sini.
Dokumen Word/artikel jurnal tidak dibangun atau diubah oleh perapihan notebook ini.
"""),
    4: heading("tahap-5", "## Tahap 5 — Audit variabel dan cohort analitik", """
**Tujuan:** memeriksa ketersediaan komponen NHANES dan mendokumentasikan cohort bersama.
Kode audit/cohort terlebih dahulu didefinisikan, lalu hasil rerun tersimpan ditampilkan
pada Tahap 5.3. Pembuatan berkas baru hanya melalui sel berlabel manual.
"""),
    5: "### Tahap 5.1 — Audit variabel XPT\n\nAudit membaca XPT resmi dan memeriksa kelayakan variabel/periode; data mentah tidak diubah.\n",
    10: "### Tahap 5.2 — Pembentukan cohort analitik\n\nFungsi pembentuk cohort disiapkan tanpa dijalankan. Sel dokumentasi berikutnya membaca cohort rerun aktif, bukan membangunnya ulang.\n",
    15: "### Tahap 5.3 — Ringkasan cohort terverifikasi\n\n**Baca-saja.** Dua keluaran berikut menampilkan kelayakan periode dan ringkasan peserta dari manifest cohort tersimpan. Pemeriksaan jumlah peserta tetap dijalankan hanya bila sel ini dipilih.\n",
    17: heading("tahap-6", "## Tahap 6 — Pipeline dan smoke test", """
**Tujuan:** mendefinisikan pipeline CCA, MI, IPW, IPW-trimmed, dan reduced model.
Blok sumber yang panjang tetap terlihat utuh agar preprocessing, imputasi, weighting,
tuning, dan evaluasi dapat ditelaah langsung di notebook.
"""),
    21: "### Tahap 6.1 — Pemeriksaan smoke test tersimpan\n\n**Baca-saja.** Sel berikut memeriksa manifest, metrik, dan threshold smoke test. Smoke test adalah pemeriksaan teknis pipeline, **bukan** hasil primer atau bukti keunggulan suatu strategi.\n",
    23: heading("tahap-7", "## Tahap 7 — Pelatihan dan hasil primer", """
**Tujuan:** membedakan definisi proses training dari pembacaan hasil training yang sudah
tersedia. Lokasi primer aktif tetap `results/rerun_20260921_primary/`; perapihan ini
tidak melatih model, memilih ulang threshold, atau memperbarui prediksi.
"""),
    24: "### Tahap 7.1 — Persiapan training primer\n\nHelper penampil hasil dan helper training dipisahkan di bawah. Persetujuan/status proses terdokumentasi di `docs/status_progres_penelitian.md`. Sel manual hanya dipakai untuk reproduksi yang memang direncanakan; untuk review hasil, lanjut ke Tahap 7.2.\n",
    28: "### Tahap 7.2 — Ringkasan hasil primer tersimpan\n\n**Baca-saja.** Menampilkan manifest ringkas, threshold development, serta metrik pada populasi yang memperoleh skor. Jangan membandingkan AUROC antarmetode sebagai populasi identik bila cakupannya berbeda.\n",
    30: heading("tahap-8", "## Tahap 8 — Ketidakpastian, diagnostik, dan sensitivitas", """
**Tujuan:** menelaah bootstrap primer, distribusi bobot/skor, serta analisis sensitivitas
dan benchmark yang sudah tersedia. Tidak ada model atau bootstrap baru yang dijalankan
pada saat notebook ini dirapikan.
"""),
    33: "### Preflight evaluasi Tahap 8\n\n**Baca-saja.** Periksa kelengkapan artefak primer, target, jumlah imputasi, dan jumlah fold sebelum memakai helper evaluasi. Sel preflight tidak menjalankan bootstrap atau training.\n",
    35: "### Tahap 8.1 — Bootstrap primer untuk evaluasi temporal\n\nBootstrap primer memakai **1.000 resampling peserta berstrata outcome** dan IK persentil. Model prediksi tidak dilatih ulang. Ini berbeda dari bootstrap tambahan Tahap 10 yang tidak berstrata. Kode penghitungan disiapkan di bawah; hasil tersimpan dapat langsung dibaca pada Tahap 8.1.1.\n",
    38: "#### Tahap 8.1.1 — Tampilan IK bootstrap primer\n\n**Baca-saja.** Menampilkan berkas IK yang sudah ada. IK metrik individual bukan uji beda berpasangan, uji kesetaraan, atau bukti superioritas antarmetode.\n",
    40: "### Tahap 8.2 — Diagnostik bobot, skor risiko, dan subgroup\n\n**Baca-saja untuk pratinjau.** Ringkasan dihitung dari prediksi tersimpan: ESS dan bobot IPW, distribusi skor, kuintil risiko, serta subgroup. Fungsi penyimpan CSV hanya dipanggil dari sel manual terpisah. Bobot completion IPW tidak sama dengan bobot desain survei NHANES.\n",
    43: "### Tahap 8.3 — Analisis sensitivitas dan benchmark\n\nHasil yang tersedia ditampilkan terlebih dahulu. Masing-masing sel manual tetap dipisahkan dari sel pembaca hasil dan tidak perlu dijalankan untuk review notebook.\n",
    44: "#### Urutan dan batas eksekusi sensitivitas\n\n1. Eksklusi kehamilan yang lebih ketat (`strict_pregnancy`).\n2. Sensitivitas definisi outcome HbA1c ≥6,5%.\n3. Benchmark regresi logistik tanpa regularisasi.\n\nSetiap run memakai 20 imputasi dan 5 fold sesuai konfigurasi tersimpan. Bila diperlukan, jalankan satu run pada satu waktu dengan tujuan keluaran baru yang tepat, lalu verifikasi hasilnya. **Tidak ada switch global** yang membuat semua sel manual aman dijalankan bersamaan. Perubahan definisi outcome atau populasi harus diperhatikan saat membaca perbandingan.\n",
    46: "#### Tahap 8.3.1 — Sensitivitas kehamilan ketat\n\n**Baca-saja.** Menampilkan hasil `strict_pregnancy` yang sudah tersedia dan perbandingannya dengan hasil primer pada outcome yang sama. Sel reproduksi berada tepat sesudahnya dan diberi label manual.\n",
    49: "#### Tahap 8.3.2 — Sensitivitas outcome HbA1c ≥6,5%\n\n**Baca-saja.** Menampilkan hasil untuk definisi outcome yang berbeda. Angka tidak boleh ditafsirkan sebagai perbaikan model atas outcome primer HbA1c ≥5,7% tanpa memperhatikan perubahan target dan populasi.\n",
    52: "#### Tahap 8.3.3 — Benchmark regresi logistik tanpa regularisasi\n\n**Persiapan dan baca-saja.** Sel berikut mendefinisikan benchmark, lalu menampilkan perbandingan bila artefaknya lengkap. Fungsi benchmark baru dipanggil oleh sel manual terpisah. Widget progress yang tersimpan merupakan rekaman historis dan mungkin tidak dapat ditampilkan tanpa state widget dari sesi asal.\n",
    55: heading("tahap-9", "## Tahap 9 — Pelaporan hasil terverifikasi", """
| Paket | Lokasi |
| --- | --- |
| Narasi hasil Tahap 9A | [`draft_hasil_tahap9_nhanes_rerun_20261003_v3.md`](../docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md) |
| Tabel/gambar Tahap 9B | [`README paket v3`](../docs/tahap9_hasil_rerun_20261003_v3/README.md) |

Kode pembuat artefak tetap tertanam di bawah. Pratinjau PNG tersimpan di Tahap 9B.2;
membaca grafik tidak memerlukan pembuatan ulang artefak atau training.
"""),
    56: "### Tahap 9B.1 — Definisi pembuat tabel dan grafik\n\n**Definisi, belum eksekusi.** Modul terisolasi berikut menyiapkan fungsi pembuat CSV/PNG dari artefak rerun yang sudah diverifikasi. Pembuatan berkas hanya dipanggil dari sel manual dan memakai lokasi keluaran yang belum ada.\n\nBerkas referensi: `build_tahap9_result_artifacts.py`. SHA-256 snapshot tertanam: `6cf71b7fc84f4dba8b64a419cf9f8c9b6bbdb8884ca672dfe118029d3a8d727a`. Isi literal snapshot dipertahankan; format kode pembungkus saja yang dirapikan.\n",
    60: "### Tahap 9B.2 — Pratinjau empat grafik tersimpan\n\n**Baca-saja.** Menampilkan cakupan, AUROC common complete-case, proporsi outcome per kuintil, dan kestabilan AUROC dari PNG paket pelaporan v3. Grafik ini bukan hasil analisis baru.\n",
    62: heading("tahap-10", "## Tahap 10 — Tambahan MI R=0 dan kalibrasi", """
> **Post hoc eksploratori.** Tambahan dirumuskan setelah hasil primer ditelaah.
> Model outcome, imputer, prediksi, dan threshold tetap; hasil primer tidak diganti.

**Bagian ini dapat digunakan mandiri:** jalankan persiapan checksum di bawah, lalu
definisi sumber Tahap 10.1 dan sel baca-saja Tahap 10.2–10.4. Tidak perlu menjalankan
Tahap 5–9 atau mengaktifkan reproduksi pada Tahap 10.5 untuk melihat hasil.

Kode lengkap beserta helper metrik tetap tertanam, tanpa mengimpor/menjalankan script
lokal `.py`. Tabel dan PNG di bawah mempunyai output tersimpan.

**Ketidakpastian:** bootstrap tambahan memakai 1.000 resampling peserta biasa **tanpa
stratifikasi** per populasi, berbeda dari bootstrap primer. IK kondisional pada
prediksi tetap, tidak mencakup seluruh variasi training/MI atau desain survei.
Batang galat kurva adalah IK Wilson 95% pointwise per bin, bukan pita simultan.
Tidak ada uji selisih R=0 versus R=1.
"""),
    64: "### Tahap 10.1 — Definisi analisis tambahan dan helper metrik\n\n**Definisi dalam namespace terisolasi.** Snapshot mencakup helper dan lokasi proyek yang diperlukan. Nilai string snapshot, hash referensi, dan hash adaptasi notebook tetap dipertahankan. Mendefinisikan fungsi tidak menjalankan bootstrap.\n",
    66: "### Tahap 10.2 — Ringkasan MI pada tiga populasi\n\n**Baca-saja.** Membaca ringkasan seluruh eligible, R=1 (prediktor lengkap), dan R=0 (setidaknya satu prediktor panel penuh hilang). Jumlah peserta dan replikasi diperiksa sebelum tabel ditampilkan.\n",
    68: "### Tahap 10.3 — Kinerja R=0 dan IK bootstrap tambahan\n\n**Baca-saja.** Sebanyak 829 peserta: 257 event dan 572 non-event; TP=217, FN=40, FP=265, TN=307. Threshold development tetap 0,2656301555210833. Seluruh 12 interval memakai 1.000 replikasi valid.\n\nTabel ditampilkan dari hasil tersimpan. Pemeriksaan di sel berikut menghitung kembali titik estimasi dari prediksi tetap, bukan melakukan training atau bootstrap baru.\n",
    70: "### Tahap 10.4 — Kurva kalibrasi temporal\n\n**Baca-saja.** Panel A membandingkan lima strategi pada common complete-case yang sama. Panel B–D menampilkan MI pada seluruh eligible, R=1, dan R=0. Maksimum sepuluh bin kuantil dibentuk terpisah per model/populasi; total dan subset beririsan.\n\nGaris diagonal adalah acuan ideal. Garis penghubung bersifat deskriptif; batang galat adalah IK Wilson 95% pointwise untuk proporsi outcome dalam bin, bukan IK bootstrap metrik atau interval probabilitas individual.\n",
    72: "### Tahap 10.5 — EKSEKUSI MANUAL: reproduksi tambahan\n\n> **Manual · menulis keluaran · tidak diperlukan untuk membaca hasil.**\n\n`EXECUTE_STAGE10` tetap **False**. Bila kelak diaktifkan secara sengaja, hanya analisis tambahan yang diulang ke folder baru; model outcome dan imputer tidak dilatih ulang, dan folder historis tidak ditimpa. Snapshot adaptasi menjadi sumber eksekusi yang dicatat pada manifest; script referensi tetap dipertahankan.\n",
}

for index, filename, reference_hash, level in [
    (6, "audit_pivot_variables.py", "4da7ac18410b4ea7000a799a3b9ab6d30493d5d5bfe01fdb9b81b6eecb1a005f", 4),
    (11, "build_analytic_cohort.py", "052db70d1473ddcb547d63e1605b73b79feee2f48421eeab8924dc88ed503f4d", 4),
    (18, "run_temporal_missingness_experiment.py", "470275b7250f6da3f4e695a41267541b21f0df88cbfdfba6fb7e77e6b9bd3779", 3),
    (31, "bootstrap_temporal_metrics.py", "20ae60e163d65e075d6b458be29a71c0b2e6fef9d251d3442d515478ed1b2094", 3),
]:
    MARKDOWN[index] = ("#" * level + f" Definisi sumber — `{filename}`\n\n"
        "**Definisi, bukan pemanggilan analisis.** Snapshot dipindahkan ke notebook pada 23 September 2026; "
        "blok pemanggilan `main()` di luar fungsi tidak disertakan. Format kode dirapikan tanpa mengubah AST atau nilainya.\n\n"
        f"SHA-256 berkas referensi asli: `{reference_hash}`. Berkas `.py` tetap disimpan; notebook memakai kode tertanam berikut.\n")

# Short labels distinguish consecutive definition, preview, and manual cells.
INSERT_BEFORE = {
    3: heading("persiapan", "## Persiapan — lokasi proyek dan helper", """
**Persiapan.** Sel ini memeriksa lokasi artefak aktif dan mendefinisikan progress bar.
Tidak ada data yang diunduh atau hasil analisis yang ditulis.

| Artefak aktif | Lokasi relatif dari root proyek |
| --- | --- |
| Audit variabel | `docs/audit_output_rerun_20260921/` |
| Cohort | `data/processed/rerun_20260921/` |
| Smoke test | `results/rerun_20260921_smoke/` |
| Hasil primer | `results/rerun_20260921_primary/` |
| Pelaporan v3 | `docs/tahap9_hasil_rerun_20261003_v3/` |
| Tambahan R=0/kalibrasi | `docs/analisis_tambahan_r0_kalibrasi_20261104_090604/` |

Lokasi Windows pada kode merupakan konfigurasi proyek ini, bukan tautan publik.
"""),
    8: "#### Helper audit dan status artefak\n\n**Persiapan.** Mendefinisikan pembungkus audit dan memeriksa apakah hasil sudah ada; tidak memanggil audit baru.\n",
    13: "#### Helper cohort dan status artefak\n\n**Persiapan.** Mendefinisikan pembungkus pembentuk cohort dan memeriksa keberadaan CSV/manifest; tidak membangun cohort baru.\n",
    20: "### Helper konfigurasi eksperimen\n\n**Persiapan.** Menyusun argumen model dan progress callback. Belum menjalankan tuning, imputasi, atau training.\n",
    25: "#### Helper penampil hasil primer\n\n**Definisi.** Memeriksa kelengkapan berkas dan menyiapkan ringkasan manifest, threshold, serta metrik.\n",
    26: "#### Helper training dan status hasil primer\n\n**Persiapan.** Fungsi training didefinisikan, tetapi belum dipanggil. Status folder aktif ditampilkan tanpa menimpa output.\n",
    36: "#### Helper pembacaan dan penghitungan bootstrap\n\n**Persiapan.** Mendefinisikan fungsi penampil IK dan fungsi bootstrap terpisah; memeriksa status berkas, bukan menjalankan resampling.\n",
    45: "#### Lokasi dan helper analisis sensitivitas\n\n**Persiapan.** Menentukan folder, pembaca ringkasan, dan fungsi run. Tidak ada run sensitivitas pada sel ini.\n",
    58: "#### Helper pelaporan dan status folder\n\n**Persiapan.** Menyiapkan fungsi penulis artefak dan memeriksa folder laporan; belum membuat tabel atau grafik baru.\n",
    63: "### Persiapan mandiri Tahap 10 — pemeriksaan checksum\n\n**Baca-saja.** Menyiapkan impor/lokasi dan memeriksa checksum input serta keluaran terhadap manifest tambahan.\n",
}
MANUAL_LABELS = {
    9: "5.1 — Jalankan audit variabel",
    14: "5.2 — Bangun cohort",
    27: "7.1 — Jalankan training primer",
    37: "8.1 — Jalankan bootstrap primer",
    42: "8.2 — Simpan CSV diagnostik",
    48: "8.3.1 — Jalankan sensitivitas kehamilan ketat",
    51: "8.3.2 — Jalankan sensitivitas outcome HbA1c ≥6,5%",
    54: "8.3.3 — Jalankan benchmark tanpa regularisasi",
    59: "9B.1 — Buat tabel dan grafik laporan",
}
for index, label in MANUAL_LABELS.items():
    INSERT_BEFORE[index] = (f"#### EKSEKUSI MANUAL {label}\n\n"
        "> **Lewati untuk membaca hasil.** Sel ini dapat menulis keluaran bila dipanggil. "
        "Periksa lokasi tujuan dan protokol terlebih dahulu; jangan gunakan Run All.\n")

FOOTER = heading("panduan-metrik", "## Panduan membaca hasil dan metrik", """
| Istilah | Cara membaca |
| --- | --- |
| Cakupan / coverage | Proporsi peserta eligible yang menerima skor. Cakupan lebih luas tidak otomatis berarti prediksi lebih akurat. |
| Strategy-scored | Populasi yang memperoleh skor dari masing-masing strategi; dapat berbeda antarstrategi. |
| Common complete-case | Peserta lengkap yang sama untuk seluruh strategi; pisahkan dari perbandingan strategy-scored. |
| R=1 dan R=0 | Lengkap atau tidak lengkap untuk panel prediktor penuh, bukan status outcome. |
| AUROC | Kemampuan mengurutkan event/non-event; tidak menjamin probabilitas terkalibrasi. |
| AUPRC / average precision | Ringkasan precision–recall; interpretasinya bergantung pada proporsi event populasi evaluasi. |
| Brier score | Galat kuadrat probabilitas terhadap outcome; nilai lebih rendah lebih baik pada populasi/outcome yang sebanding. |
| Intercept dan slope kalibrasi | Acuan ideal masing-masing 0 dan 1; di sini diestimasi bersama sebagai diagnostik, bukan penggantian prediksi. |
| ESS IPW | Ringkasan ukuran sampel efektif pembobotan completion; bukan bukti otomatis MAR/positivity terpenuhi. |
| IK bootstrap dan IK Wilson | Bootstrap merangkum ketidakpastian metrik; Wilson pada kurva adalah interval pointwise proporsi outcome per bin. Keduanya bukan pita simultan. |

**Batas interpretasi:** evaluasi temporal dan tambahan R=0 bersifat eksploratori.
Tidak ada uji superioritas/kesetaraan antarmetode atau bukti manfaat klinis dari
perapihan ini. Pembobotan completion tidak menjadikan hasil sebagai estimasi
nasional berbobot desain survei NHANES.

**Reproduksibilitas:** seluruh output, nomor eksekusi, dan urutan sel kode dipertahankan.
Format kode diperiksa dengan perbandingan AST; snapshot sumber yang berada di dalam
string dipertahankan byte-identik. Catatan perubahan dan cara pemulihan tersedia di
[`README analisis`](README_analisis.md). [Kembali ke navigasi](#navigasi).
""")

nb = deepcopy(old)
cells = []
code_checks = []
markdown_changes = []
roles = {
    "source-definition": {7, 12, 19, 32, 57, 65},
    "setup": {3, 8, 13, 20, 25, 26, 34, 36, 45, 58, 63},
    "read-only": {16, 22, 29, 39, 41, 47, 50, 53, 61, 67, 69, 71},
    "manual-execution": {9, 14, 27, 37, 42, 48, 51, 54, 59, 73},
}
def new_markdown(text, identifier):
    return {"cell_type": "markdown", "id": identifier, "metadata": {},
            "source": text.strip().splitlines(keepends=True)}

ruff_version = subprocess.run([sys.executable, "-m", "ruff", "--version"], check=True,
    capture_output=True, text=True).stdout.strip()
for index, original in enumerate(old["cells"]):
    if index in INSERT_BEFORE:
        cells.append(new_markdown(INSERT_BEFORE[index], f"rapi-before-{index:02}"))
    cell = deepcopy(original)
    if cell["cell_type"] == "markdown":
        assert index in MARKDOWN, index
        text = MARKDOWN[index].strip() + "\n"
        markdown_changes.append({"original_index": index, "id": cell["id"], "before": source(cell), "after": text})
        cell["source"] = text.splitlines(keepends=True)
    else:
        original_code = source(original)
        result = subprocess.run([sys.executable, "-m", "ruff", "format", "--stdin-filename",
            f"cell_{index:02}.py", "--line-length", "100", "--no-cache", "-"],
            input=original_code, encoding="utf-8", text=True, capture_output=True, check=True)
        formatted = result.stdout
        a = ast.dump(ast.parse(original_code, type_comments=True), include_attributes=False)
        b = ast.dump(ast.parse(formatted, type_comments=True), include_attributes=False)
        assert a == b, (index, "Code semantics must be unchanged")
        compile(formatted, f"notebook_cell_{index:02}.py", "exec")  # compile only, never execute
        cell["source"] = formatted.splitlines(keepends=True)
        role = next(role for role, indices in roles.items() if index in indices)
        tags = list(cell.setdefault("metadata", {}).get("tags", []))
        for tag in ["nhanes-" + role] + (["manual-execution"] if role == "manual-execution" else []):
            if tag not in tags:
                tags.append(tag)
        cell["metadata"]["tags"] = tags
        cell["metadata"].setdefault("jupyter", {}).update(source_hidden=False, outputs_hidden=False)
        cell["metadata"]["collapsed"] = False
        cell["metadata"]["scrolled"] = False
        code_checks.append({"id": cell["id"], "original_index": index, "role": role,
            "format_changed": original_code != formatted, "AST_identical": True,
            "output_sha256": digest(original.get("outputs", [])),
            "execution_count": original.get("execution_count"),
            "source_before_sha256": hashlib.sha256(original_code.encode()).hexdigest(),
            "source_after_sha256": hashlib.sha256(formatted.encode()).hexdigest()})
    cells.append(cell)
cells.append(new_markdown(FOOTER, "rapi-reading-guide"))
nb["cells"] = cells
nb["metadata"]["nhanes_presentation"] = {
    "tidied_at": datetime.now().astimezone().isoformat(), "backup": str(RUN / NOTEBOOK.name),
    "formatter": ruff_version, "line_length": 100, "code_semantics_AST_preserved": True,
    "historical_outputs_and_execution_counts_preserved": True, "analysis_executed_during_tidy": False,
    "html_preview": HTML.name,
}

def validate_notebook(candidate):
    nbformat.validate(nbformat.from_dict(deepcopy(candidate)))
    original_code = [c for c in old["cells"] if c["cell_type"] == "code"]
    new_code = [c for c in candidate["cells"] if c["cell_type"] == "code"]
    assert [c["id"] for c in original_code] == [c["id"] for c in new_code]
    assert len(new_code) == 39
    for a, b in zip(original_code, new_code):
        assert a.get("outputs", []) == b.get("outputs", [])
        assert a.get("execution_count") == b.get("execution_count")
        assert a.get("metadata", {}).get("execution") == b.get("metadata", {}).get("execution")
        assert ast.dump(ast.parse(source(a), type_comments=True)) == ast.dump(ast.parse(source(b), type_comments=True))
        if "manual-execution" in a.get("metadata", {}).get("tags", []):
            assert "manual-execution" in b["metadata"]["tags"]
    assert len({c["id"] for c in candidate["cells"]}) == len(candidate["cells"])
    for key in old["metadata"]:
        assert candidate["metadata"][key] == old["metadata"][key]
    payload_hashes = {}
    for index, variable in [(57, "stage9_reporting_source"), (65, "stage10_source")]:
        original = old["cells"][index]
        revised = next(c for c in candidate["cells"] if c["id"] == original["id"])
        def payload(c):
            return next(n.value.value for n in ast.parse(source(c)).body
                if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == variable for t in n.targets))
        assert payload(original) == payload(revised)
        payload_hashes[variable] = hashlib.sha256(payload(revised).encode()).hexdigest()
    assert payload_hashes["stage9_reporting_source"] == old["metadata"]["nhanes_project"]["embedded_source_sha256"]["build_tahap9_result_artifacts.py"]
    assert payload_hashes["stage10_source"] == old["metadata"]["nhanes_stage10"]["embedded_adapter_sha256"]
    return payload_hashes

payload_hashes = validate_notebook(nb)
CANDIDATE = RUN / "01_analisis_nhanes_rapi.ipynb"
CANDIDATE.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
reopened = json.loads(CANDIDATE.read_text(encoding="utf-8"))
validate_notebook(reopened)
(RUN / "pemeriksaan_sel_kode.json").write_text(json.dumps(code_checks, ensure_ascii=False, indent=2), encoding="utf-8")
(RUN / "perubahan_markdown.json").write_text(json.dumps(markdown_changes, ensure_ascii=False, indent=2), encoding="utf-8")

# HTML is a static reading aid. Export only: there is no ExecutePreprocessor.
exporter = HTMLExporter(template_name="lab")
body, _ = exporter.from_notebook_node(nbformat.reads(json.dumps(nb), as_version=4), resources={
    "metadata": {"name": "Analisis NHANES — Tahap 5–10", "path": str(NOTEBOOK.parent)},
})
soup = BeautifulSoup(body, "html.parser")
scripts = list(soup.find_all("script"))
for script in scripts:
    script.decompose()
style = soup.new_tag("style")
style.string = """
body { margin: 0; }
main { max-width: 1280px; margin: 0 auto; padding: 16px 24px 48px; }
.jp-Notebook { padding: 0; }
.jp-RenderedHTMLCommon table { display: block; max-width: 100%; overflow-x: auto; }
.jp-InputArea-editor pre { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.5; }
.jp-OutputArea-output img { max-width: 100%; height: auto; }
.nhanes-manual-cell { border-left: 4px solid #b77713; padding-left: 8px; }
.jp-RenderedHTMLCommon blockquote { margin: 12px 0; padding: 8px 16px; border-left: 4px solid #758ca1; }
@media (max-width: 720px) { main { padding: 12px 8px 32px; } .jp-Cell { padding: 6px 0; } }
"""
soup.head.append(style)
html_code_cells = soup.select(".jp-CodeCell")
assert len(html_code_cells) == 39, len(html_code_cells)
for node, check in zip(html_code_cells, code_checks):
    if check["role"] == "manual-execution":
        node["class"] = node.get("class", []) + ["nhanes-manual-cell"]
anchors = [a["id"] for a in soup.select("a[id]")]
expected_anchors = ["awal", "panduan-eksekusi", "navigasi", "persiapan", "tahap-5", "tahap-6",
                    "tahap-7", "tahap-8", "tahap-9", "tahap-10", "panduan-metrik"]
assert all(a in anchors for a in expected_anchors), anchors
assert len(anchors) == len(set(anchors))
original_png = []
for cell in old["cells"]:
    for output in cell.get("outputs", []):
        if "image/png" in output.get("data", {}):
            data = output["data"]["image/png"]
            original_png.append(hashlib.sha256(base64.b64decode("".join(data) if isinstance(data, list) else data)).hexdigest())
html_png = [hashlib.sha256(base64.b64decode(img["src"].split(",", 1)[1])).hexdigest()
            for img in soup.select('img[src^="data:image/png;base64,"]')]
assert Counter(original_png) == Counter(html_png)
PREVIEW = RUN / HTML.name
PREVIEW.write_text(str(soup), encoding="utf-8")
assert not BeautifulSoup(PREVIEW.read_text(encoding="utf-8"), "html.parser").find_all("script")

report = {
    "prepared_at": datetime.now().astimezone().isoformat(), "notebook": str(NOTEBOOK),
    "backup": str(RUN / NOTEBOOK.name), "before_sha256": before_hash,
    "candidate_sha256": sha(CANDIDATE), "cells_before": len(old["cells"]), "cells_after": len(nb["cells"]),
    "code_cells": 39, "markdown_cells_before": 35,
    "markdown_cells_after": sum(c["cell_type"] == "markdown" for c in nb["cells"]),
    "formatted_code_cells": sum(c["format_changed"] for c in code_checks),
    "all_code_ASTs_identical": True, "all_code_order_and_ids_preserved": True,
    "all_outputs_exactly_preserved": True, "all_execution_counts_and_timestamps_preserved": True,
    "manual_cells_preserved": sum(c["role"] == "manual-execution" for c in code_checks),
    "stage10_reproduction_remains_disabled": True, "embedded_literal_hashes_preserved": payload_hashes,
    "analysis_cells_executed": 0, "notebook_schema_valid": True,
    "HTML_preview": str(HTML), "HTML_code_blocks": len(html_code_cells),
    "stored_PNGs_retained": len(original_png), "external_scripts_removed_from_static_preview": len(scripts),
    "anchor_targets_validated": expected_anchors, "protected_files_checked": len(protected_hashes),
}
assert sha(NOTEBOOK) == before_hash
assert all(sha(Path(p)) == v for p, v in protected_hashes.items())
(RUN / "validasi_perapihan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
(RUN / "LAPORAN_PERAPIHAN.md").write_text(f"""# Perapihan notebook NHANES — {STAMP}

- Sasaran: `{NOTEBOOK}`.
- Sel: {report['cells_before']} → {report['cells_after']}; 39 sel kode tetap dalam urutan yang sama.
- Heading, navigasi Tahap 5–10, panduan baca, batas interpretasi, dan penanda manual dirapikan.
- Format kode memakai {ruff_version}, panjang baris sasaran 100; AST seluruh sel identik.
- Semua output, gambar PNG, execution count, dan timestamp eksekusi lama dipertahankan persis.
- Isi string snapshot Tahap 9/10 beserta hash tetap identik. Tidak ada analisis yang dijalankan.
- HTML pratinjau statis berisi seluruh 39 blok kode dan {len(original_png)} PNG output; skrip eksternal dihapus hanya pada HTML, bukan pada notebook.
- {len(protected_hashes)} berkas penelitian/dokumen terkait diperiksa dan tidak berubah.

## Pemulihan

`Copy-Item "{RUN / NOTEBOOK.name}" "{NOTEBOOK}" -Force`

SHA-256 setelah revert harus `{before_hash}`. HTML dan panduan merupakan keluaran pendamping;
bila diperlukan, pulihkan versi lamanya dari backup bernama sama (jika sebelumnya ada).
""", encoding="utf-8")

# Append a record before replacing the canonical notebook.
with LOG.open("a", encoding="utf-8") as log:
    log.write(f"\n## {STAMP} — Perapihan notebook analisis NHANES\n"
        f"- Backup sebelum perubahan: `{RUN / NOTEBOOK.name}`; SHA256 sebelum `{before_hash}`.\n"
        f"- Kandidat tervalidasi: `{CANDIDATE}`; SHA256 sesudah `{sha(CANDIDATE)}`.\n"
        f"- Navigasi/Markdown/penanda sel dirapikan; {report['formatted_code_cells']} sel kode diformat tanpa mengubah AST. "
        "Seluruh output, execution count, timestamp, urutan kode, serta string snapshot Tahap 9/10 tetap. Tidak ada sel analisis dijalankan.\n"
        f"- Sel {report['cells_before']} → {report['cells_after']}; HTML pendamping: `{HTML}`.\n"
        f"- Validasi: `{RUN / 'validasi_perapihan.json'}`; {len(protected_hashes)} berkas sumber/hasil/dokumen lain tidak berubah.\n"
        f"- Revert: `Copy-Item \"{RUN / NOTEBOOK.name}\" \"{NOTEBOOK}\" -Force`; hash harus `{before_hash}`.\n")
shutil.copy2(CANDIDATE, NOTEBOOK)
shutil.copy2(PREVIEW, HTML)
assert sha(NOTEBOOK) == sha(CANDIDATE)
assert all(sha(Path(p)) == v for p, v in protected_hashes.items())
report["applied_at"] = datetime.now().astimezone().isoformat()
report["applied_sha256"] = sha(NOTEBOOK)
(RUN / "validasi_perapihan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
with LOG.open("a", encoding="utf-8") as log:
    log.write(f"- Status penerapan: selesai; SHA256 notebook `{sha(NOTEBOOK)}` cocok dengan kandidat.\n")
print(json.dumps(report, ensure_ascii=False, indent=2))
print("REVISION_DIR", RUN)
