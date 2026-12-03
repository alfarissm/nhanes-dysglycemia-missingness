# Status Progres Penelitian

Terakhir diperbarui: 5 Oktober 2026.

Dokumen ini mencatat langkah penelitian beserta artefaknya. Checklist teknis
`- [x]` berarti desain disetujui atau output sudah diverifikasi dari run pengguna;
kolom `Review Anda` terpisah dan hanya ditandai setelah pengguna meninjau serta
menyetujui tahap tersebut. Setiap langkah berikutnya yang selesai harus
ditambahkan ke dokumen ini.

## Aturan Eksekusi Mulai Sekarang

- Asisten menulis atau memperbaiki kode, notebook, dan instruksi run.
- Notebook Jupyter adalah antarmuka eksekusi serta dokumentasi kanonik dari awal
  sampai akhir penelitian. Seluruh source code tersedia langsung sebagai cell
  notebook; file `.py` dipertahankan sebagai salinan referensi dan tidak dihapus.
- Notebook kanonik adalah `notebooks/01_analisis_nhanes.ipynb`,
  `notebooks/02_slr_pubmed.ipynb`, dan `notebooks/03_proposal_docx.ipynb`.
  Notebook lama `01_review_pipeline_nhanes.ipynb` serta
  `02_eksekusi_dan_dokumentasi_nhanes.ipynb` hanya arsip transisi.
- Pengguna menjalankan data processing, training, bootstrap, dan evaluasi melalui
  notebook Jupyter, kecuali pengguna secara eksplisit meminta command terminal.
- Semua proses audit, cohort, training, sensitivity run, benchmark, dan bootstrap
  pada notebook analisis menampilkan progress bar bila `tqdm` tersedia; fallback
  teks digunakan bila tidak tersedia.
- Setelah pengguna menjalankan kode, pengguna memberi path output atau log error
  agar asisten dapat memeriksa hasilnya.
- Asisten tidak menjalankan proses analisis baru tanpa instruksi eksplisit dari
  pengguna.
- Dokumen Word/proposal tidak diperbarui atau dibangun ulang sampai seluruh tahap
  penelitian yang diperlukan selesai dan pengguna meminta pembaruan final.
- Artefak pada level utama `data/processed/` dan folder `results/` lama sudah ada
  sebelum aturan ini disepakati. Artefak tersebut adalah arsip historis dan tidak
  boleh diperlakukan sebagai hasil terverifikasi. Rerun aktif disimpan terpisah
  pada subfolder bertanggal, seperti `data/processed/rerun_20260921/` dan
  `results/rerun_20260921_smoke/`.

## Aturan Pelaporan Tahap

- Sebelum memulai pekerjaan, asisten menyebutkan tahap yang akan dikerjakan.
- Setelah satu tahap selesai, asisten berhenti dan memberi ringkasan singkat.
- Ringkasan harus menjelaskan tujuan tahap, apa yang dihasilkan, file yang perlu
  direview, dan langkah yang masih tersisa.
- Penjelasan menggunakan bahasa sederhana; istilah teknis diberi arti singkat.
- Asisten hanya melanjutkan ke tahap berikutnya setelah pengguna memberi
  instruksi seperti `lanjut` atau meminta tahap tertentu.

## Ringkasan Saat Ini

Penelitian berfokus pada perbandingan Complete-Case Analysis (CCA), Multiple
Imputation (MI), dan Inverse-Probability Weighting (IPW) untuk model skrining
disglikemia berbasis HbA1c pada NHANES. Desain, protocol, audit XPT rerun, CSV
cohort rerun, smoke test pipeline, training primer 20 imputasi/5 fold, bootstrap,
diagnostik Tahap 8B, kedua sensitivitas, benchmark, serta review interpretasi
Tahap 8 telah diverifikasi dan disetujui. File cohort dan
hasil lama tetap arsip historis
dan tidak boleh dipakai sebagai pembuktian hasil penelitian.

## Status Ringkas Sembilan Tahap

| No. | Tahap | Status teknis | Review Anda | Fokus berikutnya |
| ---: | --- | --- | --- | --- |
| 1 | Rumuskan masalah | Selesai | Selesai | Tidak ada. |
| 2 | Tentukan data dan outcome | Selesai | Selesai | Tidak ada. |
| 3 | SLR/literature review | Draf-final ready-review selesai: 452 record full-text-review direkonsiliasi; 129 inclusion didukung full text, 271 `unresolved_access`; delta retrieval legal satu putaran selesai | Belum | Audit/adjudikasi pembimbing; jangan perluas search, citation chaining, atau retrieval tanpa otorisasi baru. |
| 4 | Kunci protocol analisis | Selesai | Selesai | Lanjutkan review Tahap 5. |
| 5 | Buat dataset analitik | Selesai; audit dan cohort rerun diverifikasi | Selesai | Tidak ada. |
| 6 | Terapkan CCA, MI, IPW | Selesai; smoke test diverifikasi dan transisi ke Tahap 7 dijalankan pengguna | Selesai | Tidak ada. |
| 7 | Latih model temporal | Training primer 20 imputasi/5 fold selesai; output terverifikasi teknis | Selesai | Lanjut Tahap 8. |
| 8 | Evaluasi dan bandingkan | Selesai; komponen komputasional dan interpretasi telah disetujui | Selesai | Tidak ada. |
| 9 | Tulis hasil dan diskusi | Draf narasi Markdown serta paket tabel/grafik non-Word tersedia | Hasil v3 disetujui | Pembahasan, kesimpulan, dan revisi tetap menunggu SLR selesai. |

## Checklist Prioritas Berikutnya

- [x] Tahap 3: stopping rule historical PubMed diterapkan pada artefak turunan; record tanpa full text terdokumentasi tetap `unresolved_access` dan tidak dikejar lagi pada run ini.
- [x] Tahap 3: ekspor mentah Scopus S01–S02 dan IEEE Xplore I01–I02 tervalidasi pada `search_exports/external/20261003_external/`.
- [x] Tahap 3: OpenAlex O01=127, O02=52, dan O03=200/223 tervalidasi baca-saja; 23 hasil O03 tidak diperoleh dicatat sebagai keterbatasan.
- [x] Tahap 3: deduplikasi deterministik lintas-sumber selesai pada 1.899 input; 1.620 kelompok unik sementara dan 279 instance tergabung tanpa mengubah ekspor mentah atau ledger PubMed.
- [x] Tahap 3: review metadata manual berbantuan untuk 14 kandidat selesai; 10 `merge`, empat `retain_distinct`, nol unresolved, dan 1.611 kelompok unik sementara.
- [x] Tahap 3: antrean 959 record eksternal disiapkan dalam 20 batch non-overlap dengan 652 provenance keputusan PubMed dipertahankan.
- [x] Tahap 3: seluruh 959 record eksternal selesai disaring first pass dalam 20 batch: 250 `full_text_review`, 314 `background_only`, dan 395 `exclude`; seluruh keputusan masih provisional.
- [x] Tahap 3: legal retrieval untuk 250 kandidat eksternal selesai tanpa bypass akses: 57 full text legal terverifikasi, 15 kandidat publik tidak lolos validasi, dan 178 tanpa rute legal tambahan.
- [x] Tahap 3: 57 full text legal diekstraksi dan dinilai first pass secara terpisah: 11 `include_applied`, 16 `include_methodological`, tujuh `unresolved_eligibility`, 10 `background_only`, dan 13 `exclude`; 193 record tetap `unresolved_access`, bukan exclusion.
- [x] Tahap 3: citation chaining OpenAlex terbatas dari delapan seed provisional selesai secara terpisah: 405 edge, 361 laporan kandidat setelah deduplikasi intra-chain, 28 kecocokan canonical, 27 konflik identitas direkonsiliasi pada artefak turunan, serta 306 record baru disaring; 40 masuk antrean full-text review terrekonsiliasi.
- [x] Tahap 3: one-time bounded delta check dan satu retrieval legal terotorisasi untuk 23 kandidat delta selesai tanpa search/citation chain baru: 12 full text terverifikasi, 11 `unresolved_access`.
- [x] Tahap 3: package draf-final dibuat di `docs/literature_review/final_draft_review/20261005_slr_draft_final_ready_for_supervisor_review/`: 70 `include_applied`, 59 `include_methodological`, 12 `unresolved_eligibility`, 17 `background_only`, 23 `exclude`, dan 271 `unresolved_access`.
- [ ] Tahap 3: audit/adjudikasi pembimbing atas semua keputusan draf-final, CHARMS, PROBAST-style, stopping rule historical, dan sintesis. Keputusan supervisor final masih belum diberikan.
- [x] Tahap 4: review dan penguncian `docs/protocol_analisis.md` bersama pengguna.
- [x] Tahap 5: audit dan cohort rerun direview; transisi ke Tahap 6 disetujui.
- [x] Tahap 6: review smoke test CCA, MI, IPW, IPW-trimmed, dan reduced model; transisi ke Tahap 7 dijalankan pengguna.
- [x] Tahap 7: tuning dan training primer temporal penuh (20 imputasi/5 fold) selesai serta terverifikasi teknis.
- [x] Tahap 7: review hasil primer dan setujui transisi ke Tahap 8.
- [x] Tahap 8A: bootstrap CI 1.000 replikasi pada output primer selesai serta terverifikasi teknis.
- [x] Tahap 8B: ESS IPW, distribusi skor risiko, dan ringkasan subgroup selesai serta terverifikasi teknis.
- [x] Tahap 8C.1: sensitivitas kehamilan ketat selesai serta terverifikasi teknis.
- [x] Tahap 8C.2: sensitivitas outcome HbA1c >=6,5% selesai serta terverifikasi teknis.
- [x] Tahap 8C.3: benchmark logistic regression tanpa regularisasi selesai serta terverifikasi teknis.
- [x] Tahap 8: review interpretasi akhir dan persetujuan hasil.
- [x] Tahap 9B: paket tabel CSV dan grafik PNG v2 dari output rerun terverifikasi selesai serta lulus pemeriksaan integritas.
- [ ] Tahap 9: finalisasi narasi hasil, pembahasan, kesimpulan, serta revisi pembimbing.

### Pembaruan Tahap 3 — 5 Oktober 2026

Atas instruksi finalisasi, dibuat paket **draf-final siap review** tanpa mengubah
raw export, ledger PubMed terlindungi, NHANES, atau Word. Satu-satunya retrieval
baru adalah satu putaran legal yang terdokumentasi untuk 23 kandidat bounded-delta
yang sudah berada pada antrean `full_text_review`; tidak ada pencarian database
atau citation chaining baru. Paket retrieval mencatat 12 full text legal
terverifikasi dan 11 `unresolved_access`, lalu 12 teks diekstrak secara hash-
verified.

Paket aktif berada di
`docs/literature_review/final_draft_review/20261005_slr_draft_final_ready_for_supervisor_review/`.
Ia menggabungkan 452 record full-text-review menjadi 70 `include_applied`, 59
`include_methodological`, 12 `unresolved_eligibility`, 17 `background_only`, 23
`exclude`, dan 271 `unresolved_access`. Provisional core 153 record tetap
dipertahankan sebagai snapshot scope: 31 inclusion historis tanpa full text
terdokumentasi dipindahkan ke `unresolved_access` hanya pada ledger turunan sesuai
stopping rule, bukan pada ledger sumber. Semua keputusan bersifat
`draft_final_locked_pending_supervisor_approval`, bukan audit independen atau
persetujuan pembimbing.

Artefak mencakup PRISMA, daftar disposition, CHARMS, evidence matrix
metodologis, PROBAST-style signalling, sintesis naratif, manifest, consistency
checks, dan sheet audit pembimbing. Langkah selanjutnya hanya adjudikasi
pembimbing; jangan melakukan retrieval/search/chaining lanjutan tanpa otorisasi
baru.

### Pembaruan Tahap 3 — 4 Oktober 2026

Atas instruksi `lanjut`, pekerjaan SLR diteruskan sebagai **first pass
provisional** tanpa mengubah ekspor mentah, ledger PubMed historis, atau antrean
kanonik 1.611 record. Paket review full text eksternal berada di
`docs/literature_review/full_text_screening/20261004_cross_source_provisional_full_text_review/`.
Paket tersebut mencakup ledger 57 teks legal terverifikasi, 193 record
`unresolved_access`, matriks CHARMS/evidence, PROBAST-style signalling, accounting
PRISMA provisional, dan sheet audit pembimbing.

Citation chaining terbatas melalui metadata publik OpenAlex berada di
`docs/literature_review/citation_chaining/20261004_limited_provisional_openalex_citation_chaining/`.
Paket ini dibatasi delapan seed dan maksimum 25 forward citations per seed; cap
mengenai M01444 serta M01469. Dari 306 record baru yang disaring, 38 adalah
`full_text_review` (28 P1 dan 10 P2), 77 `background_only`, serta 191 `exclude`;
27 konflik title/DOI tetap `unresolved_duplicate`. Semua angka dan keputusan ini
masih assessment agen tunggal, **bukan audit independen atau hasil final**.

## Checklist Lengkap Sembilan Tahap Utama

`- [x]` berarti desain atau output teknis sudah diverifikasi. `- [ ]` berarti
belum selesai; persetujuan pengguna selalu dicatat terpisah pada kolom review.

> **Catatan pembaruan:** rincian Tahap 3 yang sangat panjang pada tabel berikut
> memuat snapshot interim sampai Batch 01–03. Gunakan pembaruan 4 Oktober 2026
> tepat di atas tabel ini sebagai status aktif yang menggantikannya.

| Tahap inti | Checklist teknis | Review Anda | Yang masih tersisa |
| --- | --- | --- | --- |
| 1. Rumuskan masalah | - [x] Membandingkan CCA, MI, dan IPW.<br>- [x] Fokus skrining disglikemia berbasis HbA1c.<br>- [x] Batas non-kausal dan non-diagnostik ditetapkan. | - [x] Fokus penelitian ditetapkan. | Tidak ada untuk tahap ini. |
| 2. Tentukan data dan outcome | - [x] XPT NHANES resmi lima periode ditetapkan.<br>- [x] Populasi dewasa tanpa diabetes yang dilaporkan ditetapkan.<br>- [x] Outcome primer HbA1c >=5.7% dan outcome sensitivitas >=6.5% ditetapkan.<br>- [x] Panel prediktor primer dan reduced ditetapkan. | - [x] Konsep data dan outcome sudah tersedia. | Review detail definisi cohort bila diperlukan. |
| 3. SLR/literature review | - [x] Protocol SLR dan query PubMed dibuat.<br>- [x] Export, deduplikasi, dan title/abstract screening PubMed dilakukan.<br>- [x] Tujuh batch full-text direkonsiliasi: 129 dari 133 kandidat terdisposisi dan dicatat pada ledger kanonik.<br>- [x] Ekspor mentah Scopus S01 (43 record), S02 (309 record), IEEE Xplore I01 (31 record), dan I02 (485 record) diarsipkan serta divalidasi.<br>- [x] Google Scholar G01–G03 yang belum dijalankan diganti secara transparan oleh OpenAlex O01–O03 pada protocol v0.5.<br>- [x] Arsip OpenAlex O01 (127), O02 (52), dan O03 (200 dari 223 hasil dilaporkan) telah divalidasi baca-saja; hash seluruh arsip cocok dengan manifest.<br>- [x] Deduplikasi deterministik pada 1.899 input menghasilkan 1.620 kelompok unik sementara dan menggabungkan 279 instance berdasarkan DOI ternormalisasi; ekspor mentah serta ledger PubMed tidak berubah.<br>- [x] Review metadata manual berbantuan atas 14 kandidat menghasilkan 10 `merge`, empat `retain_distinct`, nol unresolved, dan 1.611 kelompok unik sementara.<br>- [x] Antrean eksternal 959 record dibagi ke 20 batch non-overlap tanpa mengubah provenance 652 keputusan PubMed.<br>- [x] Batch 01–03 screening title/abstract berbantuan (150 record): 64 `full_text_review`, 59 `background_only`, 27 `exclude`; seluruh keputusan provisional.<br>- [x] Sheet audit menampung 14 keputusan duplikat dan 50 keputusan Batch 01; legal retrieval untuk 22 kandidat Batch 01 menghasilkan sembilan PDF terverifikasi dan satu XML PMC legal tanpa PDF.<br>- [ ] Empat full text PubMed masih tidak dapat diakses.<br>- [ ] Audit pengguna/pembimbing atas 14 keputusan duplikat dan 50 keputusan Batch 01; screen 809 record eksternal serta tindak lanjuti 13 kandidat Batch 01 tanpa PDF terverifikasi. Catat 23 hasil O03 hanya sebagai tidak diambil karena cap 200/223, bukan exclusion.<br>- [ ] Setelah audit, citation chaining, final full-text eligibility, CHARMS/PROBAST, sintesis, dan PRISMA. | - [ ] Audit supervisor/second reviewer. | SLR dilanjutkan atas arahan pengguna. Jangan membuat klaim gap atau kebaruan final sampai batas O03, audit review duplikat/screening, appraisal, dan sintesis ditangani. |
| 4. Kunci protocol analisis | - [x] Eligibility cohort, outcome, prediktor, dan missingness didefinisikan.<br>- [x] Split development, locking validation, dan exploratory temporal test ditetapkan.<br>- [x] Strategi CCA, MI, IPW, IPW trimmed, reduced model, threshold 80%, dan metrik ditetapkan.<br>- [x] Aturan anti-leakage, batas MI kategorik, threshold per strategi, ESS IPW, dan distribusi skor ditulis dalam protocol v0.2. | - [x] Protocol ditinjau dan dikunci bersama. | Tahap 4 selesai; lanjutkan review Tahap 5. |
| 5. Buat dataset analitik | - [x] Script audit dan cohort tersedia.<br>- [x] Audit rerun terhadap XPT resmi selesai pada `docs/audit_output_rerun_20260921/`.<br>- [x] CSV cohort dan manifest baru dibuat pada `data/processed/rerun_20260921/`.<br>- [x] Split, event, ID unik, missingness, dan metadata desain survei diverifikasi. | - [x] Cohort dan aturan pembersihan direview/disetujui. | Tahap 5 selesai. |
| 6. Terapkan CCA, MI, IPW | - [x] Source code CCA, MI, IPW, IPW trimmed, dan reduced model tersedia.<br>- [x] Smoke test selesai pada `results/rerun_20260921_smoke/` dengan 2 imputasi dan 2 fold.<br>- [x] Manifest, anti-leakage, lima strategi, prediksi, threshold OOF, dan struktur output diverifikasi. | - [x] Transisi ke Tahap 7 disetujui melalui guarded notebook run. | Tahap 6 selesai. |
| 7. Latih model temporal | - [x] Konfigurasi split, model, dan threshold ditetapkan.<br>- [x] Tuning elastic-net pada development selesai.<br>- [x] Training primer 20 imputasi/5 fold selesai pada `results/rerun_20260921_primary/`.<br>- [x] Sensitivitas kehamilan ketat dan outcome selesai. | - [x] Output primer direview; transisi ke Tahap 8 disetujui. | Tahap 7 selesai; lanjut evaluasi Tahap 8. |
| 8. Evaluasi dan bandingkan | - [x] Coverage, diskriminasi, kalibrasi, threshold, dan subgroup tersedia dari output primer.<br>- [x] Bootstrap CI 1.000 replikasi pada evaluasi temporal eksploratori selesai.<br>- [x] ESS IPW dan distribusi skor risiko selesai.<br>- [x] Sensitivitas kehamilan ketat dan outcome HbA1c >=6,5% selesai.<br>- [x] Benchmark logistic regression tanpa regularisasi selesai.<br>- [x] Audit interpretasi hasil disiapkan dan disetujui pengguna. | - [x] Review hasil komputasional dan interpretasi disetujui pengguna. | Tahap 8 selesai; tetap gunakan batas eksploratori saat menulis. |
| 9. Tulis hasil dan diskusi | - [x] Draft proposal dan metode tersedia.<br>- [x] Draf narasi hasil Markdown revisi pelaporan v3 tersedia.<br>- [x] Paket tabel CSV dan grafik PNG Tahap 9B v3 dibuat dari output rerun terverifikasi; v2 tetap diarsipkan.<br>- [ ] Pembahasan, keterbatasan, kesimpulan, SLR final, dan revisi pembimbing. | - [x] Draf hasil Tahap 9A–9B v3 ditinjau dan disetujui.<br>- [ ] Pembahasan, keterbatasan, dan kesimpulan belum disusun/direview. | Narasi hasil saat ini: `docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md`; tabel/grafik saat ini: `docs/tahap9_hasil_rerun_20261003_v3/`; pembahasan final menunggu SLR yang sedang dilanjutkan. |

Posisi teknis saat ini: Tahap 4 sampai Tahap 8 sudah diverifikasi serta direview.
Pelaporan hasil Tahap 9A–9B v3 telah ditinjau dan disetujui; pembahasan final
menunggu SLR yang sedang dilanjutkan.

Notebook kanonik Tahap 4 sampai 9B adalah
`notebooks/01_analisis_nhanes.ipynb`. Semua code audit, cohort, model, dan
bootstrap serta pelaporan tersedia langsung pada cell notebook; cell yang dapat
membangun cohort, melatih model, menjalankan bootstrap/sensitivitas/benchmark,
atau membuat artefak pelaporan dipisahkan sebagai cell `EKSEKUSI MANUAL` dan
hanya dijalankan satu per satu setelah instruksi pengguna.

## Arsip Artefak Historis Belum Terverifikasi

Bagian ini menyimpan jejak file dan angka yang sudah ada sebelum reset status.
Tidak satu pun angka cohort, performa, sensitivitas, atau bootstrap di bawah ini
boleh dikutip sebagai hasil penelitian sampai pipeline dijalankan ulang dan
output baru diperiksa.

### 1. Menetapkan fokus dan ruang lingkup penelitian

Status: selesai dan ditinjau bersama.

- Populasi: peserta NHANES usia >=20 tahun, tanpa diabetes yang dilaporkan
  sendiri (`DIQ010 == 2`), dengan HbA1c teramati.
- Kehamilan yang diketahui (`RIDEXPRG == 1`) dikeluarkan dari cohort primer.
- Outcome primer: HbA1c >=5.7% (`dysglycemia_hba1c_5_7`).
- Outcome sensitivitas: HbA1c >=6.5% (`diabetes_hba1c_6_5`).
- HbA1c tidak digunakan sebagai prediktor model.

Artefak: `docs/rancangan_pivot.md` dan `docs/protocol_analisis.md`.

### 2. Audit variabel dan kelayakan cohort NHANES

Status: audit rerun terhadap XPT resmi diverifikasi; build cohort baru masih
menunggu.

- Audit membaca XPT NHANES dari
  `D:\skripsi\eksperimen_skrining_diabetes_nhanes\data\raw`, tanpa memakai
  derived data eksperimen lama.
- Output rerun memverifikasi variabel prediktor, ketersediaan antar-siklus,
  missingness, dan outcome pada lima periode. Metadata desain survei akan
  diverifikasi saat build cohort.
- Panel reduced dipra-spesifikasi: usia, jenis kelamin, ras/etnis, pendidikan,
  riwayat hipertensi, dan riwayat merokok; semua memenuhi kriteria missingness
  development `<=0,5%`.

Artefak: `scripts/audit_pivot_variables.py` dan
`docs/audit_variabel_dan_cohort_rerun_20260921.md`.

### 3. Membangun cohort analitik bersama

Status: CSV dan manifest rerun diverifikasi pada
`data/processed/rerun_20260921/`; CSV serta manifest pada `data/processed/`
level utama tetap arsip historis belum terverifikasi.

Catatan angka historis, bukan hasil penelitian:

| Split waktu | Peserta | Event HbA1c >=5.7% | Complete case panel primer |
| --- | ---: | ---: | ---: |
| Development 2011-2016 | 12.939 | 4.044 | 11.013 |
| Locking validation 2017-Maret 2020 | 6.504 | 2.244 | 5.033 |
| Exploratory temporal test 2021-2023 | 4.698 | 1.387 | 3.869 |

Total cohort: 24.141 peserta unik.

Artefak aktif: `data/processed/rerun_20260921/nhanes_analytic_cohort_v0_1.csv`,
`data/processed/rerun_20260921/nhanes_analytic_cohort_v0_1_manifest.json`, dan
`docs/cohort_rerun_20260921.md`.

### 4. Mengunci protocol perbandingan model

Status: selesai.

- Model primer adalah elastic-net logistic regression.
- Hyperparameter dipilih satu kali pada development complete cases lalu dipakai
  bersama oleh semua strategi untuk menjaga perbandingan konsisten.
- CCA hanya memberi skor pada peserta dengan seluruh panel primer lengkap.
- MI memakai 20 imputasi `IterativeImputer`/`BayesianRidge`, tanpa outcome pada
  proses imputasi validation maupun temporal test.
- IPW memakai completion model `Pr(R=1 | age, sex, race)` dengan bobot stabil.
- Sensitivitas IPW trimming memakai batas persentil 1 dan 99 dari complete cases
  development.
- Threshold tiap strategi dipilih dari prediksi OOF development untuk mencapai
  sensitivity >=80%.

Catatan metodologis: implementasi MI saat ini memperlakukan kode kategori
sebagai angka lalu memetakan hasil imputasi ke kategori valid terdekat. Hal ini
dipertahankan sebagai keterbatasan yang harus dicatat saat hasil diinterpretasikan.

Artefak: `docs/protocol_analisis.md` dan
`scripts/run_temporal_missingness_experiment.py`.

### 5. Mengimplementasikan dan menguji pipeline analisis

Status: smoke test rerun dijalankan pengguna dan outputnya diverifikasi. Ini
bukan training primer penuh atau hasil penelitian.

- Pipeline menjalankan CCA, MI, IPW, IPW trimmed, dan reduced model pada cohort
  rerun menggunakan mode quick (2 imputasi dan 2 fold).
- Tuning, imputasi, completion model, dan model OOF menggunakan development;
  threshold dipilih terpisah dari prediksi OOF development.
- Output mencakup prediksi, threshold, metrik temporal, metrik subgroup, dan
  manifest yang dapat direproduksi. Struktur serta kelengkapannya lulus
  pemeriksaan.

Artefak: `scripts/run_temporal_missingness_experiment.py`,
`results/rerun_20260921_smoke/`, dan
`docs/smoke_test_pipeline_rerun_20260921.md`.

### 6. Menjalankan analisis primer penuh

Status: training primer dijalankan pengguna dari notebook dan output baru
terverifikasi secara teknis.

- Run baru berada pada `results/rerun_20260921_primary/`, memakai 20 imputasi
  dan 5 fold, serta tidak memakai mode quick.
- Manifest, lima threshold OOF, 24 metrik temporal, 110 metrik subgroup, dan
  dua file prediksi lulus pemeriksaan integritas.
- Output primer telah direview hingga Tahap 8. Bootstrap, ESS IPW, distribusi
  skor, kedua sensitivity run, benchmark, serta review interpretasi sudah selesai.

Arsip angka historis pada exploratory temporal test 2021-2023 tetap bukan hasil
yang dapat dikutip:

| Strategi | Coverage | AUROC | Sensitivity | Specificity |
| --- | ---: | ---: | ---: | ---: |
| CCA | 82,35% | 0,7565 | 0,8230 | 0,5644 |
| MI | 100,00% | 0,7526 | 0,8205 | 0,5702 |
| IPW | 82,35% | 0,7565 | 0,8221 | 0,5652 |
| IPW trimmed | 82,35% | 0,7565 | 0,8221 | 0,5648 |
| Reduced model | 99,77% | 0,7225 | 0,8178 | 0,5173 |

Angka historis ini tidak dapat dipakai untuk menyatakan strategi mana yang lebih
baik. Gunakan output primer baru hanya setelah review Tahap 7 dan evaluasi Tahap
8 selesai.

Artefak primer aktif: `results/rerun_20260921_primary/` dan
`docs/training_primer_rerun_20260923.md`. Arsip historis tetap berada pada
`results/temporal_missingness_v0_1/` dan
`docs/hasil_eksploratori_primary.md`.

### 7. Menjalankan sensitivitas yang dipra-spesifikasi

Status: sensitivitas kehamilan ketat, sensitivitas outcome HbA1c >=6,5%, dan
benchmark logistic tanpa regularisasi telah diverifikasi pada rerun baru.

- Rerun sensitivitas kehamilan ketat pada
  `results/rerun_20260923_strict_pregnancy/` mengecualikan perempuan usia 20–44
  tahun tanpa status tidak hamil eksplisit (`pregnancy_status_code != 2`), memakai
  20 imputasi dan 5 fold, dan lulus pemeriksaan teknis.
- Rerun sensitivitas outcome sekunder pada
  `results/rerun_20260923_diabetes_hba1c_6_5/` menggunakan HbA1c >=6,5% dengan
  20 imputasi dan 5 fold, bukan quick mode, dan lulus pemeriksaan teknis.

Artefak:

- `results/temporal_missingness_v0_1_strict_pregnancy/`
- `results/temporal_missingness_v0_1_diabetes_hba1c_6_5/`
- `results/rerun_20260923_strict_pregnancy/`
- `docs/sensitivitas_kehamilan_ketat_rerun_20260923.md`
- `results/rerun_20260923_diabetes_hba1c_6_5/`
- `docs/sensitivitas_outcome_hba1c_6_5_rerun_20260923.md`

## Status SLR

### 8. Menyiapkan pencarian dan screening awal SLR

Status: first pass PubMed telah direkonsiliasi; arsip sumber eksternal tersedia
dan deduplikasi lintas-sumber serta review metadata manual berbantuan telah
selesai. Snapshot interim Batch 01–03 di bawah ini dipertahankan sebagai log
historis. Status aktif 4 Oktober adalah: 959 record eksternal telah disaring
first pass, 250 kandidat telah menjalani legal retrieval, 57 teks legal telah
dinilai secara provisional, dan citation chaining terbatas telah selesai tanpa
retrieval baru. Audit keputusan dan SLR formal masih belum selesai.

- Empat pencarian PubMed menghasilkan 712 hit mentah dan 652 PMID unik.
- Title/abstract screening assisted telah selesai dan menghasilkan 133 kandidat
  full text setelah audit koreksi empat record populasi muda.
- Semua tujuh batch full text telah direkonsiliasi ke ledger kanonik. Dari 133
  kandidat awal, 107 merupakan provisional include, 14 background only, delapan
  exclude, dan empat masih membutuhkan akses full text.
- Bersama enam keputusan P04 sebelumnya, ledger mencatat 109 provisional
  include: 64 applied dan 45 methodological. Semua masih menunggu audit
  supervisor/second reviewer.
- Empat record yang belum dapat diakses adalah PMID `24456075`, `24224751`,
  `21193764`, dan `17563338`.
- Google Scholar G01–G03 tidak pernah dijalankan. Pada 3 Oktober 2026 sumber
  tersebut diganti secara transparan oleh OpenAlex O01–O03 pada protocol SLR
  v0.5; baris Scholar historis tetap tercatat sebagai `superseded_not_run`.
- Validasi baca-saja arsip OpenAlex menemukan O01=127/127, O02=52/52, dan
  O03=200 record diarsipkan dari 223 hasil dilaporkan. Seluruh hash cocok dengan
  manifest; 23 hasil O03 belum diperoleh dan tidak boleh dihitung sebagai telah
  disaring atau dieksklusi.
- Run deterministik pada 1.899 record input kerja (652 PubMed PMID-unik, 352
  Scopus, 516 IEEE Xplore, dan 379 OpenAlex) menghasilkan 1.620 kelompok unik
  sementara serta 279 instance duplikat DOI. Review metadata manual berbantuan
  memutuskan 10 dari 14 pasangan sebagai merge dan empat sebagai retain distinct
  tanpa unresolved. Karena satu komponen berisi tiga record, pengurangan aktual
  adalah sembilan kelompok dan menghasilkan 1.611 kelompok unik sementara.
- Antrean pascareview mempertahankan 652 kelompok dengan provenance PubMed dan
  memisahkan 959 record eksternal ke 20 batch non-overlap. Batch 01–03 (150
  record) telah disaring berbasis title/abstract: 64 `full_text_review`, 59
  `background_only`, dan 27 `exclude`. Seluruh keputusan tetap provisional dan
  memerlukan audit pengguna/pembimbing; 809 record eksternal belum disaring.
- Sheet audit terpisah memuat seluruh 14 keputusan konflik duplikat dan 50
  keputusan Batch 01 dengan kolom audit masih `pending`. Legal-OA metadata check
  untuk 22 kandidat Batch 01 menemukan 14 URL PDF; percobaan awal mengunduh tiga
  PDF. Follow-up legal atas 19 kandidat tanpa PDF terverifikasi mengunduh enam
  PDF tambahan melalui sumber repository/PMC yang diprovenansikan, sehingga total
  sembilan PDF terverifikasi; satu kandidat memiliki XML PMC legal tanpa PDF dan
   13 kandidat masih tanpa PDF terverifikasi. Tidak ada keputusan eligibility full
   text, citation chaining, CHARMS, atau PROBAST dibuat.
- **Pembaruan aktif 4 Oktober 2026:** seluruh 959 screening decision telah
  selesai sebagai first pass; legal retrieval 250 kandidat menghasilkan 57 teks
  legal terverifikasi dan 193 `unresolved_access`; full-text package memuat 11
  provisional applied, 16 methodological, tujuh eligibility-unresolved, 10
  background, dan 13 exclude. Citation chaining yang dibatasi menghasilkan 38
  kandidat full-text-review baru, 77 background, 191 exclude, dan 27 konflik
  identitas. Semua artefak tetap pending audit dan tidak boleh diklaim final.

Artefak utama: `docs/literature_review/`,
`docs/literature_review/pubmed_screening_queue_20260909_initial_title_abstract_screened.csv`,
`docs/literature_review/full_text_screening_log.csv`, dan
`docs/literature_review/pubmed_full_text_queue_20260909_initial.csv`.
Validasi OpenAlex tersimpan pada
`docs/literature_review/openalex_archive_validation_20261003.md`; persiapan
deduplikasi tersimpan pada
`docs/literature_review/cross_source_deduplication_plan_20261003.md` dan
`docs/literature_review/cross_source_deduplication_input_manifest_20261003.json`.
Keluaran deduplikasi berada pada
`docs/literature_review/deduplication/20261003_cross_source/`.
Keluaran pascareview dan keputusan berada pada
`docs/literature_review/deduplication/20261003_cross_source_manual_review/`.
Antrean batch serta keluaran batch 01–03 berada pada
`docs/literature_review/screening_batches/20261003_cross_source_manual_review/`
dan `docs/literature_review/screening_progress/20261004_cross_source_manual_review_batch_03/`.
Sheet audit berada pada
`docs/literature_review/audit_packages/20261004_manual_deduplication_and_batch_01_screening/`;
metadata/percobaan retrieval berada pada
`docs/literature_review/full_text_retrieval/20261004_cross_source_batch_01_openalex_oa_check/`
`, `docs/literature_review/full_text_retrieval/20261004_cross_source_batch_01_legal_oa_pdf_attempt/`,
dan `docs/literature_review/full_text_retrieval/20261004_cross_source_batch_01_legal_retrieval_follow_up/`.
Upaya akses untuk empat record unresolved dicatat pada
`docs/literature_review/full_text_access_log.csv`.

## Arsip Historis: Bootstrap Primer

### 9. Menambahkan confidence interval bootstrap primer

Status: file bootstrap historis tersedia, tetapi belum diverifikasi melalui run
baru.

- Rerun bootstrap percentile terstratifikasi akan memakai 1.000 replikasi pada
  exploratory temporal test primer.
- Kelayakan replikasi, titik estimasi, dan penanganan denominator coverage harus
  diperiksa dari output baru.
- Bootstrap hanya akan menangkap ketidakpastian peserta evaluasi; variasi
  training dan imputasi tetap berada di luar cakupannya.

Artefak: `scripts/bootstrap_temporal_metrics.py` dan
`results/temporal_missingness_v0_1/bootstrap_confidence_intervals_exploratory_temporal_test.csv`.

## Belum Selesai atau Dipause

| Langkah | Status | Alasan atau tindak lanjut |
| --- | --- | --- |
| Review komponen Tahap 8 | selesai serta disetujui pengguna | Interpretasi dicatat di `docs/review_interpretasi_tahap8_rerun_20260923.md`. |
| Benchmark logistic regression | selesai serta terverifikasi teknis | Tidak digunakan untuk memilih model primer. |
| Benchmark logistic regression lampiran | selesai serta terverifikasi teknis | Diringkas pada `docs/benchmark_logistic_tanpa_regularisasi_rerun_20260923.md`. |
| Ringkasan sensitivitas | tersedia | Kehamilan ketat dan outcome HbA1c >=6,5% telah diverifikasi; interpretasi final tetap tertunda. |
| Tahap 3 SLR yang tersisa | dilanjutkan atas arahan pengguna | Mencakup audit 14 keputusan manual dan 50 keputusan Batch 01, tindak lanjut akses 13 kandidat Batch 01 tanpa PDF terverifikasi, empat full text PubMed, dan screening 809 record eksternal. Citation chaining, final full-text eligibility, CHARMS, dan PROBAST ditunda sampai audit tersebut selesai. O03 tetap dilaporkan sebagai 200/223 dengan 23 record tidak diambil akibat cap, bukan exclusion. Deduplikasi serta review manual menghasilkan 1.611 kelompok sementara; Scopus S01–S02, IEEE I01–I02, serta OpenAlex O01–O03 tervalidasi; Google Scholar diganti sebelum dijalankan. |
| Tahap 3 SLR — status aktif 4 Okt | first pass provisional selesai, audit tertunda | Screening eksternal 959, legal retrieval 250, assessment 57 full text legal, dan citation chaining terbatas telah selesai sebagai artefak terpisah. Tersisa audit/reconciliation, empat full text PubMed dan 193 akses eksternal yang unresolved, 27 konflik identitas citation-chain, serta retrieval legal **hanya setelah** audit kandidat baru. Final eligibility, PRISMA, sintesis, CHARMS, dan PROBAST tetap tertunda. |

## Aturan Interpretasi

- Metrik smoke test 2021-2023 tidak boleh dikutip sebagai hasil penelitian.
  Output primer 2021-2023 yang baru telah diverifikasi dan direview, tetapi tetap
  harus disebut exploratory temporal results.
- Tidak ada klaim diagnosis, kausalitas, atau superioritas strategi sebelum CI,
  pemeriksaan sensitivitas, dan penelaahan metodologis selesai.
- SLR belum cukup lengkap untuk klaim bahwa topik ini merupakan studi pertama
  atau memiliki gap yang sudah terkonfirmasi.

## Log Pembaruan Berikutnya

Tambahkan entri baru di bawah ini setiap satu langkah selesai, dengan tanggal,
status, ringkasan output, verifikasi, dan path artefak.

- 15 September 2026: bootstrap 1.000 replikasi untuk metrik temporal primer
  selesai, diverifikasi, dan dicatat pada langkah 9.
- 15 September 2026: roadmap utama diselaraskan ke sembilan tahap penelitian.
- 15 September 2026: checklist roadmap diubah agar kode dan run yang belum
  ditinjau bersama pengguna tidak ditandai selesai.
- 15 September 2026: notebook review pipeline NHANES dibuat dengan source code,
  manifest cohort, dan cell baca-saja untuk metrik primer.
- 15 September 2026: roadmap sembilan tahap diperluas menjadi checklist teknis
  dan checklist review bersama.
- 15 September 2026: aturan eksekusi diubah; pengguna menjalankan kode dan
  asisten memeriksa outputnya.
- 15 September 2026: aturan pelaporan ditetapkan; setiap tahap selesai harus
  diberitahukan dan dijelaskan sebelum pekerjaan berikutnya dimulai.
- 16 September 2026: tujuh batch full-text PubMed direkonsiliasi ke ledger
  kanonik. Dari 133 kandidat, 129 terdisposisi dan empat dipindahkan ke active
  retrieval queue; SLR formal serta audit supervisor masih tertunda.
- 16 September 2026: sintesis studi terdahulu dan metode relevan diterapkan ke
  `scripts/build_proposal_nhanes.py` dan proposal DOCX dibangun ulang. Narasi
  proposal dikoreksi agar hanya memuat isi akademik, tanpa status screening,
  tanggal pencarian, queue, atau hambatan akses internal.
- 16 September 2026: percobaan akses otomatis pada empat landing page penerbit
  menghasilkan HTTP 403; tidak ada teks terbuka pada Europe PMC. Keempat record
  tetap berada pada retrieval queue sampai akses perpustakaan atau penerbit ada.
- 16 September 2026: tabel status ringkas dan checklist prioritas sembilan tahap
  ditambahkan agar urutan pekerjaan dan review bersama mudah dipantau.
- 16 September 2026: Tahap 4 ditinjau dan dikunci bersama. Proposal serta
   dokumen pendukung diselaraskan dengan implementasi aktual; MI kategorik dan
   threshold OOF dipertahankan dengan keterbatasannya dicatat, sedangkan ESS IPW
   dan distribusi skor risiko dikunci sebagai output Tahap 8.
- 21 September 2026: status bukti analitis di-reset. CSV cohort, manifest, dan
  seluruh output `results/` yang sudah ada ditandai sebagai arsip historis belum
  terverifikasi; Tahap 5 sampai 8 kembali menunggu run pengguna dari XPT resmi.
- 21 September 2026: pengguna menjalankan `audit_pivot_variables.py` terhadap
  XPT pada `D:\skripsi\eksperimen_skrining_diabetes_nhanes\data\raw` dan
  menghasilkan `docs/audit_output_rerun_20260921/`. Pemeriksaan integritas
  lulus; cohort strict-pregnancy terverifikasi berjumlah 24.000.
- 21 September 2026: pengguna menjalankan `build_analytic_cohort.py` terhadap
  XPT yang sama dan menghasilkan cohort serta manifest pada
  `data/processed/rerun_20260921/`. CSV memiliki 24.141 ID unik; split, event,
  complete cases, dan metadata desain survei konsisten dengan audit rerun.
- 21 September 2026: pengguna menyetujui review cohort. Tahap 5 ditandai selesai
  dan smoke test Tahap 6 disiapkan untuk cohort rerun dengan output baru pada
  `results/rerun_20260921_smoke/`.
- 21 September 2026: pengguna menjalankan smoke test `--quick` pada cohort rerun
  dan menghasilkan `results/rerun_20260921_smoke/`. Manifest menunjukkan 2
  imputasi dan 2 fold; lima strategi, 24 metrik temporal, 110 metrik subgroup,
  prediction files, serta threshold OOF diverifikasi. Tahap 6 lulus teknis,
  tetapi belum menjadi hasil penelitian dan menunggu review pengguna.
- 21 September 2026: aturan eksekusi ditegaskan kembali: notebook Jupyter menjadi
  antarmuka eksekusi dan dokumentasi kanonik. Notebook
  `notebooks/02_eksekusi_dan_dokumentasi_nhanes.ipynb` dibuat untuk mencatat
  Tahap 5–6 dan menyiapkan cell guarded untuk Tahap 7; file `.py` tetap backend.
- 23 September 2026: seluruh 11 script Python dipindahkan sebagai source code
  cell ke tiga notebook kanonik: `01_analisis_nhanes.ipynb`,
  `02_slr_pubmed.ipynb`, dan `03_proposal_docx.ipynb`. File `.py` dipertahankan
  sebagai salinan referensi. Ketiga notebook tervalidasi; SHA-256 source yang
  tertanam cocok dengan semua file `.py` pada saat migrasi. Rincian ada di
  `docs/migrasi_code_ke_notebook_20260923.md`.
- 23 September 2026: cell review Tahap 6 pada
  `notebooks/01_analisis_nhanes.ipynb` diperluas dan lulus pemeriksaan ulang
  terhadap artefak smoke test yang ada. Guard Tahap 7 tetap `False`; review dan
  persetujuan pengguna masih diperlukan sebelum training primer dijalankan.
- 23 September 2026: pengguna menjalankan training primer Tahap 7 dari
  `notebooks/01_analisis_nhanes.ipynb`. Output baru dibuat pada
  `results/rerun_20260921_primary/`; manifest mencatat 20 imputasi, 5 fold, dan
  `quick_smoke_test=false`. Enam file wajib, lima strategi, threshold OOF, dua
  file prediksi, 24 metrik temporal, dan 110 metrik subgroup lulus pemeriksaan
  teknis. Rincian ada di `docs/training_primer_rerun_20260923.md`.
- 23 September 2026: pengguna menyetujui review output primer Tahap 7 untuk
  dilanjutkan ke Tahap 8. Notebook `01_analisis_nhanes.ipynb` disiapkan dengan
  preflight, bootstrap CI 1.000 replikasi, serta cell diagnostik ESS IPW dan
  distribusi skor risiko. Seluruh guard Tahap 8 tetap `False`; belum ada
  bootstrap atau sensitivity run yang dijalankan.
- 23 September 2026: bootstrap Tahap 8 ditambahkan progress bar Jupyter untuk
  12.000 iterasi internal (12 populasi-strategi evaluasi x 1.000 replikasi).
  Callback progress bersifat opsional dan tidak mengubah perhitungan, seed,
  jumlah replikasi, atau output bootstrap.
- 23 September 2026: pengguna menjalankan bootstrap Tahap 8A pada output primer.
  File `bootstrap_confidence_intervals_exploratory_temporal_test.csv` memiliki
  120 baris dan 1.000 sampel valid untuk setiap metrik yang berlaku; pemeriksaan
  teknis lulus. Rincian ada di `docs/bootstrap_primer_rerun_20260923.md`.
- 23 September 2026: pengguna menjalankan cell Tahap 8B dan menyimpan ESS IPW,
  distribusi skor risiko, serta kuintil risiko pada output primer. Empat baris
  ESS, 10 ringkasan distribusi, dan 50 baris kuintil lulus pemeriksaan teknis.
  Rincian ada di `docs/tahap8_deskriptif_rerun_20260923.md`.
- 23 September 2026: notebook Tahap 8 ditambahkan cell guarded untuk sensitivitas
  kehamilan ketat, outcome HbA1c >=6,5%, serta benchmark logistic regression
  tanpa regularisasi. Seluruh guard sensitivitas/benchmark masih `False`; belum
  ada run tambahan yang dijalankan.
- 23 September 2026: progress bar bertahap ditambahkan pada audit, build cohort,
  training/sensitivity/benchmark, dan bootstrap di notebook analisis. Callback
  progres tidak mengubah konfigurasi, seed, perhitungan, atau format output.
- 23 September 2026: pengguna menjalankan sensitivitas kehamilan ketat pada
  `results/rerun_20260923_strict_pregnancy/`. Manifest menunjukkan 20 imputasi,
  5 fold, outcome primer, dan filter kehamilan ketat aktif; enam artefak wajib,
  24 metrik temporal, 110 metrik subgroup, serta prediksi lulus pemeriksaan
  teknis. Rincian ada di `docs/sensitivitas_kehamilan_ketat_rerun_20260923.md`.
- 23 September 2026: pengguna menjalankan sensitivitas outcome HbA1c >=6,5% pada
  `results/rerun_20260923_diabetes_hba1c_6_5/`. Manifest menunjukkan 20 imputasi,
  5 fold, outcome sensitivitas, dan filter kehamilan ketat tidak aktif; enam
  artefak wajib, 24 metrik temporal, 110 metrik subgroup, serta prediksi lulus
  pemeriksaan teknis. Rincian ada di
  `docs/sensitivitas_outcome_hba1c_6_5_rerun_20260923.md`.
- 23 September 2026: pengguna menjalankan benchmark logistic regression tanpa
  regularisasi pada `results/rerun_20260923_unpenalized_logistic_benchmark/`.
  Manifest menunjukkan `penalty=none`, 20 imputasi, 5 fold, dan outcome primer;
  enam artefak wajib, 24 metrik temporal, 110 metrik subgroup, serta prediksi
  lulus pemeriksaan teknis. Delta AUROC terhadap elastic-net sangat kecil.
  Rincian ada di `docs/benchmark_logistic_tanpa_regularisasi_rerun_20260923.md`.
- 23 September 2026: ledger PubMed SLR diaudit secara baca-saja dan konsisten
  (652 record unik; 109 provisional include; empat full text aktif). Pemeriksaan
  ulang akses terbuka legal melalui metadata/repository tidak menemukan PDF untuk
  empat record unresolved, sehingga tidak ada keputusan screening yang berubah.
  Paket export sumber eksternal dibuat pada
  `docs/literature_review/rencana_eksekusi_slr_20260923.md`.
- 23 September 2026: pengguna menunda seluruh pekerjaan Tahap 3 SLR yang tersisa,
  termasuk retrieval, Scopus, IEEE Xplore, Google Scholar, citation chaining,
  appraisal, dan audit. SLR tidak dipakai untuk klaim gap atau kebaruan final.
- 23 September 2026: draft interpretasi Tahap 8 disiapkan dari output primer,
  bootstrap, diagnostik IPW/distribusi skor, dua sensitivity run, dan benchmark;
  pengguna menyetujui interpretasi tersebut. Tahap 8 ditandai selesai.
- 23 September 2026: draf narasi hasil Tahap 9A dibuat dalam Markdown pada
   `docs/draft_hasil_tahap9_nhanes_rerun_20260923.md`. Dokumen Word tidak diubah;
   pembahasan dan kesimpulan final masih menunggu SLR.
- 24 September 2026: paket pelaporan Tahap 9B dibuat pada
  `docs/tahap9_hasil_rerun_20260924/`. Paket berisi lima tabel CSV, empat grafik
  PNG, README, dan manifest hash sumber yang semuanya ditelusuri ke output rerun
  terverifikasi. Source `build_tahap9_result_artifacts.py` ditanamkan ke notebook
  analisis dengan guard `False`; tidak ada model dilatih ulang, output lama
  ditimpa, dokumen Word diubah, atau pekerjaan SLR dilanjutkan.
- 24 September 2026: revisi visual Tahap 9B dibuat pada
  `docs/tahap9_hasil_rerun_20260924_v2/` tanpa menimpa paket sebelumnya. Grafik
  kuintil kini memakai lima panel dengan persentase pada setiap titik; grafik
  robustness memisahkan AUROC primer dan delta terhadap primer. Tabel keenam
  mencatat event rate serta jumlah peserta tiap kuintil agar semua strategi dapat
  diperiksa secara langsung. Pratinjau v2 ditampilkan pada notebook kanonik.
- 28 September 2026: pengguna mengonfirmasi Tahap 3 SLR tetap dipause karena
  akses Scopus belum tersedia. Tidak ada pencarian, screening, citation chaining,
  appraisal, atau sintesis SLR yang dijalankan.
- 28 September 2026: pengaman eksekusi boolean pada notebook analisis diganti
  dengan cell `EKSEKUSI MANUAL` terpisah. Cell tersebut menolak folder output yang
  sudah ada; source analitis, konfigurasi, artefak hasil, dan dokumen Word tidak
  diubah.
- 3 Oktober 2026: revisi editorial Tahap 9A–9B dibuat tanpa rerun analisis pada
  `docs/draft_hasil_tahap9_nhanes_rerun_20261003_v3.md` dan
  `docs/tahap9_hasil_rerun_20261003_v3/`. Revisi memperjelas temuan utama,
  populasi strategi pada Tabel 2, batas IK bootstrap, istilah/caption, serta tata
  letak Gambar 3; semua tabel v3 cocok dengan v2 dan input/model tidak berubah.
  Paket v2, dokumen Word, dan status pause SLR tetap dipertahankan.
- 3 Oktober 2026: pengguna meninjau dan menyetujui narasi, tabel, dan grafik
  Tahap 9A–9B v3. Persetujuan ini mencakup pelaporan hasil, bukan pembahasan,
  keterbatasan, kesimpulan, revisi Word, atau pekerjaan SLR yang tetap dipause.
- 3 Oktober 2026: pengguna meminta SLR dilanjutkan. Dua ekspor Scopus dari
  pencarian prespesifikasi S01 dan S02 diterima, divalidasi, dan disalin tanpa
  perubahan ke `docs/literature_review/search_exports/external/20261003_external/`.
  Masing-masing berisi 43 dan 309 record; hash, query, dan path sumber dicatat
  pada `scopus_run_manifest.json`. Belum ada deduplikasi, screening, retrieval,
  appraisal, atau sintesis baru dari ekspor tersebut.
- 3 Oktober 2026: ekspor IEEE Xplore I01 diterima, divalidasi, dan disalin tanpa
  perubahan ke `docs/literature_review/search_exports/external/20261003_external/`
  sebagai `I01_ieee_xplore_raw.csv`. Ekspor berisi 31 record; hash, query, dan
  path sumber dicatat pada `ieee_run_manifest.json`. Belum ada deduplikasi,
  screening, retrieval, appraisal, atau sintesis baru dari ekspor tersebut.
- 3 Oktober 2026: lima ekspor IEEE Xplore I02 diterima, divalidasi, dan disalin
  tanpa perubahan ke `docs/literature_review/search_exports/external/20261003_external/`
  sebagai `I02_ieee_xplore_raw_part01.csv` hingga `part05.csv`. Lima bagian
  tersebut mencakup seluruh 485 hasil (100, 100, 100, 100, dan 85 record); hash,
  query, pagination, dan pemeriksaan integritas dicatat pada
  `ieee_run_manifest.json`. Tidak ada deduplikasi, screening, retrieval,
  appraisal, atau sintesis baru dari ekspor tersebut.
- 3 Oktober 2026: protocol SLR diamendemen dari v0.4 ke v0.5 secara transparan.
  Google Scholar G01–G03 yang belum pernah dijalankan diganti oleh OpenAlex
  O01–O03; tiga baris Scholar dipertahankan dalam `search_log.csv` sebagai
  `superseded_not_run` dan tidak masuk hitungan identifikasi.
- 3 Oktober 2026: arsip OpenAlex yang telah ada divalidasi baca-saja terhadap
  `openalex_run_manifest.json`. SHA-256 O01, O02, dan O03 cocok; O01 memuat 127,
  O02 memuat 52, dan O03 memuat 200 record sementara respons melaporkan 223.
  Tidak ada pencarian ulang atau penimpaan ekspor; 23 hasil O03 yang belum
  diperoleh dicatat sebagai keterbatasan retrieval pada
  `docs/literature_review/openalex_archive_validation_20261003.md`.
- 3 Oktober 2026: persiapan deduplikasi lintas-sumber dibuat pada
  `docs/literature_review/cross_source_deduplication_plan_20261003.md` dan
  `docs/literature_review/cross_source_deduplication_input_manifest_20261003.json`.
  Registri mengunci 1.899 record input kerja dan aturan provenance/matching;
  preflight baca-saja hash/jumlah lulus dan folder output target belum ada.
  Deduplikasi, review manual, screening, retrieval, appraisal, atau sintesis
  belum dijalankan.
- 3 Oktober 2026: deduplikasi lintas-sumber deterministik dijalankan dari
  manifest input yang sudah tervalidasi tanpa mengubah ekspor mentah atau ledger
  PubMed. Sebanyak 1.899 record menghasilkan 1.620 kelompok unik sementara dan
  279 instance tergabung berdasarkan DOI ternormalisasi. Antrean review manual
  berisi 14 pasangan (delapan konflik DOI pada judul persis dan enam kandidat
  variasi judul); tidak ada screening atau keputusan eligibility baru. Output,
  summary, dan antrean berada pada
  `docs/literature_review/deduplication/20261003_cross_source/`. O03 tetap
  diperlakukan sebagai 200 record diambil dari 223 hasil dilaporkan; 23 sisanya
  tidak diambil karena cap 200, bukan error.
- 3 Oktober 2026: seluruh 14 kandidat review manual ditinjau berbasis metadata
  yang diarsipkan dan dicatat terpisah tanpa menimpa antrean awal. Sebanyak 10
  pasangan preprint/repository-versi publikasi digabung, empat laporan berbeda
  dipertahankan, dan tidak ada unresolved. Karena tiga preprint/publikasi berada
  dalam satu komponen, 10 keputusan merge mengurangi 1.620 kelompok menjadi
  1.611 kelompok unik sementara. Keputusan, provenance, dan validasi output ada
   pada `docs/literature_review/deduplication/20261003_cross_source_manual_review/`;
   audit pengguna/pembimbing serta screening masih belum dilakukan. O03 tetap
   dicatat sebagai 200/223 dengan 23 record tidak diambil akibat cap 200.
- 4 Oktober 2026: antrean pascareview dibuat sebagai artefak turunan baru tanpa
  mengubah ekspor mentah, ledger PubMed, atau paket deduplikasi. Sebanyak 652
  kelompok hanya membawa provenance keputusan PubMed; 959 record eksternal
  dibagi ke 20 batch non-overlap. Batch 01 (50 record) kemudian disaring secara
  berbantuan dari title/abstract: 22 `full_text_review`, 19 `background_only`,
  dan sembilan `exclude`. Keputusan dan queue hasil berada pada
  `docs/literature_review/screening_progress/20261004_cross_source_manual_review_batch_01/`;
  semua masih provisional, 909 record eksternal belum disaring, dan O03 tetap
  diperlakukan sebagai 200/223 dengan 23 record tidak diambil karena cap 200.
- 4 Oktober 2026: Batch 02 disaring secara berbantuan tanpa mengubah antrean
  sumber atau keputusan Batch 01: 13 `full_text_review`, 29 `background_only`,
  dan delapan `exclude`. Total Batch 01–02 adalah 100 keputusan provisional
  (35 full-text kandidat, 48 background, 17 exclude), dengan 859 record
  eksternal masih pending. Paket audit baru menyiapkan 14 konflik duplikat dan
  50 keputusan Batch 01 tanpa keputusan audit. Legal-OA metadata check untuk 22
  kandidat Batch 01 menemukan 14 URL PDF; percobaan unduh legal berhasil pada
  tiga PDF, sedangkan 19 kandidat tetap memerlukan tindak lanjut akses. Semua
  keputusan eligibility masih tertunda; O03 tetap 200/223 dengan 23 record
  tidak diambil karena cap, bukan exclusion.
- 4 Oktober 2026: Batch 03 disaring secara berbantuan dari antrean Batch 02
  tanpa mengubah ekspor mentah atau ledger: 29 `full_text_review`, 11
  `background_only`, dan 10 `exclude`. Kumulatif Batch 01–03 adalah 150
  keputusan provisional (64 full-text kandidat, 59 background, 27 exclude),
  dengan 809 record eksternal masih pending. Follow-up retrieval legal untuk
  19 kandidat Batch 01 tanpa PDF terverifikasi memakai lokasi OA OpenAlex,
  repository yang diprovenansikan, dan pipeline resmi PMC ESearch–Cloud S3;
  enam PDF tambahan terverifikasi diunduh. Totalnya menjadi sembilan PDF
  terverifikasi, satu XML PMC legal tanpa PDF, dan 13 kandidat masih tanpa PDF
  terverifikasi. Tidak ada eligibility final, citation chaining, CHARMS, atau
  PROBAST dibuat; audit 14 konflik duplikat dan 50 keputusan Batch 01 tetap
  menjadi gerbang minimum. O03 tetap 200/223 dengan 23 record tidak diambil
  karena cap, bukan exclusion.
- 4 Oktober 2026: seluruh Batch 04–20 diselesaikan sebagai screening first pass
  tanpa mengubah ekspor mentah atau ledger PubMed. Total 959 record eksternal
  adalah 250 `full_text_review`, 314 `background_only`, dan 395 `exclude`;
  seluruh keputusan tetap provisional dan audit pembimbing tetap diperlukan.
- 4 Oktober 2026: legal full-text retrieval untuk 250 kandidat eksternal selesai
  melalui lokasi OA OpenAlex, repository yang mendeklarasikan PDF, atau pipeline
  resmi PMC ESearch–Cloud S3 saja. Sebanyak 57 full text terverifikasi diekstrak;
  15 kandidat gagal validasi dan 178 tanpa rute legal tambahan tetap
  `unresolved_access`, bukan exclusion. Paket assessment first pass, matriks
  evidence, PROBAST-style signalling, dan sheet audit berada di
  `docs/literature_review/full_text_screening/20261004_cross_source_provisional_full_text_review/`.
- 4 Oktober 2026: citation chaining OpenAlex terbatas dijalankan dari delapan
  seed full-text provisional. Arsip mencatat 405 edge, 361 laporan kandidat,
  28 kecocokan ke antrean kanonik, 27 konflik title/DOI tidak diselesaikan, dan
  306 record baru yang disaring first pass: 38 `full_text_review`, 77
  `background_only`, serta 191 `exclude`. Forward links dibatasi 25 work/seed
  dan cap mengenai M01444 dan M01469. Tidak ada full text baru diambil; seluruh
  output berada di
  `docs/literature_review/citation_chaining/20261004_limited_provisional_openalex_citation_chaining/`
  dan tetap menunggu audit pengguna/pembimbing.
