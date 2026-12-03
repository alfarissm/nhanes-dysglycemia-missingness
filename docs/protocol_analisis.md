# Protocol Analisis: Missingness dan Evaluasi Temporal

Status: v0.2; keputusan Tahap 4 telah ditinjau bersama. Rerun primer,
sensitivitas, benchmark, dan bootstrap telah dijalankan serta diverifikasi secara
teknis; interpretasi Tahap 8 telah direview dan disetujui pengguna.

## Ringkasan Sederhana

Penelitian ini menguji apakah cara menangani prediktor yang hilang mengubah
model skrining disglikemia ketika model diterapkan pada periode NHANES yang
lebih baru. Model dan outcome dibuat sama; yang dibedakan hanya strategi
missing-data: CCA, MI, dan IPW.

Ini bukan penelitian penyebab diabetes, diagnosis klinis, atau perlombaan banyak
algoritma machine learning.

## 1. Pertanyaan dan Target Prediksi

Pertanyaan utama: pada peserta dewasa NHANES tanpa diabetes yang dilaporkan,
bagaimana CCA, MI, dan IPW memengaruhi coverage, diskriminasi, dan kalibrasi
model untuk memprediksi outcome skrining `HbA1c >= 5.7%` pada periode yang lebih
baru?

- Outcome primer: `dysglycemia_hba1c_5_7` dari `LBXGH >= 5.7`.
- Outcome sekunder/sensitivitas: `diabetes_hba1c_6_5` dari `LBXGH >= 6.5`.
- HbA1c adalah reference outcome, bukan prediktor.
- Target adalah prediksi individual pada sampel eligible dengan HbA1c teramati,
  bukan estimasi prevalensi nasional atau kausalitas.

## 2. Data, Cohort, dan Waktu

Rerun akan memakai komponen XPT NHANES resmi dari lima periode. Data derived dan
hasil proyek lama tidak boleh digunakan sebagai input rerun.

| Peran | Periode | Output cohort yang akan dicatat |
| --- | --- | --- |
| Development | 2011-2012, 2013-2014, 2015-2016 | Peserta eligible, event primer, missingness, dan complete cases |
| Locking validation | 2017-March 2020 | Peserta eligible, event primer, missingness, dan complete cases |
| Exploratory temporal evaluation | August 2021-August 2023 | Peserta eligible, event primer, missingness, dan complete cases |

Kriteria cohort primer:

- usia `>= 20` tahun;
- `DIQ010 == 2` atau tidak melaporkan diagnosis diabetes;
- HbA1c teramati;
- kehamilan yang diketahui dikeluarkan (`RIDEXPRG == 1`);
- missing predictor tidak menjadi kriteria eligibility.

Sensitivitas kehamilan membuang perempuan usia 20-44 tahun yang tidak memiliki
status eksplisit tidak hamil (`RIDEXPRG != 2`).

Untuk rerun, August 2021-August 2023 dilabeli exploratory temporal evaluation,
bukan holdout konfirmatori. Tidak ada keputusan tuning baru yang boleh diambil
dari periode ini.

Cohort analitik rerun telah dibangun dari XPT resmi pada
`data/processed/rerun_20260921/nhanes_analytic_cohort_v0_1.csv`. Manifest dan
verifikasi split tersedia pada `docs/cohort_rerun_20260921.md`. File cohort pada
`data/processed/` level utama tetap diperlakukan sebagai arsip historis.

## 3. Prediktor dan Definisi Missingness

Panel kandidat yang telah diaudit pada rerun 2026-09-21:

- `age_years`, `sex_code`, `race_ethnicity_code`;
- `education_code`, `income_to_poverty_ratio`;
- `bmi`, `waist_cm`, `systolic_bp_mean`, `diastolic_bp_mean`;
- `hypertension_history_code`, `ever_smoked_code`.

Kode nonrespons `7` dan `9` pada pendidikan, riwayat hipertensi, dan riwayat
merokok direkode sebagai missing. Rerata tekanan darah dihitung dari pembacaan
yang tersedia sebelum strategi missing-data diterapkan.

Definisikan indikator kelengkapan `R=1` bila seluruh panel prediktor primer
teramati, dan `R=0` bila minimal satu prediktor hilang. Usia, jenis kelamin, dan
ras/etnis dipra-spesifikasi sebagai auxiliary variables. Audit rerun
`docs/audit_output_rerun_20260921/` memverifikasi ketersediaannya pada seluruh
peserta sebelum dipakai.

## 4. Strategi yang Dibandingkan

| Strategi | Data pengembangan | Cara memberi prediksi pada evaluasi | Konsekuensi coverage |
| --- | --- | --- | --- |
| CCA | Hanya `R=1` | Hanya peserta `R=1` | Peserta dengan prediktor hilang tidak menerima prediksi |
| MI | Semua peserta eligible | Imputasi prediktor hilang, lalu rata-rata prediksi dari beberapa imputasi | Dapat memberi prediksi bila auxiliary variables tersedia |
| IPW | Hanya `R=1`, diberi bobot completion | Hanya peserta `R=1` | Sama seperti CCA; IPW tidak mengisi nilai prediktor |
| Reduced high-coverage model | Panel lebih kecil yang dipilih sebelum modeling | Sesuai kelengkapan panel reduced | Sensitivitas untuk nilai informasi versus coverage |

CCA dan IPW memakai panel prediktor serta model yang sama. IPW hanya mengubah
bobot peserta complete case untuk mengurangi masalah selection; IPW tidak dapat
menghasilkan skor bagi peserta yang nilai prediktornya hilang.

### MI Primer

- Gunakan 20 dataset imputasi stochastic chained-equation.
- Implementasi memakai `sklearn.experimental.IterativeImputer` dengan
  `BayesianRidge`, `sample_posterior=True`, dan 20 iterasi maksimum. Setiap
  imputasi memakai random seed berbeda.
- Prediktor numerik dibatasi pada rentang yang diamati di development. Kode
  pendidikan, hipertensi, dan merokok yang hilang diubah ke kategori valid
  terdekat setelah imputasi.
- Pemetaan ke kategori valid terdekat adalah pendekatan praktis, bukan model
  imputasi kategorik khusus. Keterbatasan ini harus disebutkan saat hasil MI
  diinterpretasikan.
- Model imputasi di-fit hanya pada data development dan seluruh preprocessing
  berada di dalam fold training saat tuning.
- MI primer bersifat outcome-blind agar mendekati penggunaan skrining: outcome
  tidak digunakan untuk mengimputasi data validation atau temporal test.
- Sensitivitas outcome-assisted MI pada development boleh dilakukan kemudian,
  tetapi harus dilabeli analisis evaluatif, bukan alur prediksi saat deployment.

### IPW Primer

- Fit model peluang completion `Pr(R=1 | age, sex, race/ethnicity)` pada data
  development saja.
- Gunakan bobot inverse-probability yang distabilkan pada complete cases.
- Laporkan distribusi bobot dan effective sample size.
- Analisis sensitivitas memakai clipping bobot pada persentil ke-1 dan ke-99
  dari bobot development; batas ini tidak dipilih dari temporal test.

Reduced high-coverage model memakai kriteria pra-spesifikasi missing rate
`<= 0.5%` pada development. Kandidat panelnya adalah `age_years`, `sex_code`,
`race_ethnicity_code`, `education_code`, `hypertension_history_code`, dan
`ever_smoked_code`; pemenuhan kriteria harus dikonfirmasi oleh audit rerun.

## 5. Model dan Pencegahan Leakage

Model primer adalah elastic-net logistic regression. Logistic regression biasa
menjadi benchmark sensitivitas, bukan kompetitor algoritma utama.

- Encoding kategori, standardisasi numerik, imputasi, dan tuning dilakukan dari
  data training saja.
- Hyperparameter elastic-net bersama untuk semua strategi dipilih satu kali
  pada complete cases development dengan stratified cross-validation dan AUROC
  sebagai metrik pemilihan. `l1_ratio` dan kekuatan regularisasi kemudian
  dicatat pada manifest run.
- Setelah hyperparameter ditetapkan, prediksi 5-fold out-of-fold development
  dibuat untuk setiap strategi guna memilih threshold. Ini bukan nested
  cross-validation penuh; evaluasi temporal tetap dipisahkan dari seluruh
  proses pengembangan tersebut.
- Locking validation 2017-March 2020 dipakai untuk memeriksa pipeline yang telah
  dipilih dari development dan menjalankan sensitivitas yang telah ditetapkan.
- Tidak ada outcome dari validation atau temporal test yang digunakan pada
  imputasi, completion model, standardisasi, tuning, atau kalibrasi primer.
- HbA1c tidak pernah menjadi fitur model atau auxiliary variable pada alur
  prediksi primer.

## 6. Evaluasi yang Dikunci

Untuk setiap strategi, laporkan:

- coverage: proporsi peserta dengan outcome teramati yang menerima prediksi;
- AUROC dan AUPRC;
- Brier score, calibration intercept, dan calibration slope;
- sensitivity, specificity, PPV, dan NPV;
- distribusi skor risiko pada peserta yang tercakup: jumlah peserta, median,
  IQR, persentil ke-5 dan ke-95, serta prevalensi outcome menurut kuintil skor;
- hasil menurut usia 20-39, 40-59, dan 60 tahun ke atas, jenis kelamin, serta
  kelompok ras/etnis NHANES;
- distribusi bobot dan effective sample size (ESS) untuk IPW. ESS dihitung
  sebagai `(sum(w)^2) / sum(w^2)` pada complete cases yang menerima prediksi.
- interval kepercayaan bootstrap untuk metrik individual. Bootstrap primer
  saat ini tidak digunakan sebagai uji perbedaan berpasangan antarstrategi.

Untuk IPW, laporkan juga metrik complete-case yang dibobot menggunakan model
completion dari development sebagai sensitivitas terhadap selection. Metrik
utama common complete-case tetap dilaporkan tanpa bobot agar semua strategi
dapat dibandingkan pada peserta yang sama.

Dua populasi evaluasi harus selalu dipisahkan:

1. Seluruh peserta temporal dengan outcome teramati untuk melaporkan coverage.
2. Common complete-case temporal subset agar diskriminasi dan kalibrasi CCA, MI,
   dan IPW dapat dibandingkan pada peserta yang sama.

Threshold skrining primer dipilih terpisah untuk setiap strategi dari prediksi
out-of-fold development, setelah hyperparameter bersama ditetapkan, untuk
mencapai sensitivity minimal 80 persen. Untuk setiap strategi, dipakai cutoff
tertinggi yang masih mencapai target tersebut. Threshold dikunci sebelum
locking validation dan tidak boleh dipilih ulang dari temporal test.

## 7. Analisis Sensitivitas

- outcome `HbA1c >= 6.5`;
- aturan kehamilan ketat;
- reduced high-coverage predictor panel;
- outcome-assisted MI pada development, dengan label evaluatif;
- trimming IPW yang telah dipra-spesifikasi;
- deskripsi berbobot survei NHANES bila harmonisasi bobot, strata, dan PSU telah
  diverifikasi. Ini bukan inferensi survei primer.

## 8. Keputusan Sebelum Kode Modeling

Sudah dikunci untuk implementasi awal:

- cohort primer dan sensitivity kehamilan;
- outcome primer dan sekunder;
- panel kandidat prediktor;
- tiga strategi utama dan benchmark reduced;
- split waktu;
- model primer dan metrik inti;
- 20 imputasi stochastic chained-equation berbasis scikit-learn;
- propensity model IPW, stabilisasi bobot, dan clipping persentil 1/99;
- panel reduced high-coverage;
- threshold terpisah per strategi dengan sensitivity minimal 80 persen;
- pelaporan distribusi skor risiko dan ESS IPW pada Tahap 8;
- larangan leakage dan status eksploratori temporal test.

Logistic regression tanpa regularisasi akan dilaporkan sebagai sensitivitas di
lampiran. Tidak digunakan untuk memilih klaim primer.

## 9. Batas Klaim

- Tidak menyatakan CCA menyebabkan bias; yang diuji adalah perbedaan coverage
  dan performa antarstrategi.
- Tidak menyatakan diagnosis atau manfaat klinis.
- Asumsi MAR, positivity, dan model completion tidak dapat dibuktikan hanya dari
  data ini.
- Threshold development memakai hyperparameter yang telah dipilih dari seluruh
  development, sehingga bukan estimasi nested cross-validation penuh.
- SLR yang ditunda harus diselesaikan sebelum klaim gap atau kebaruan final.

## 10. Arsip Artefak Analitis

Folder `results/temporal_missingness_v0_1/`, ringkasan pada
`docs/hasil_eksploratori_primary.md`, dan file bootstrap yang ada di dalamnya
merupakan arsip historis belum terverifikasi. File tersebut tidak boleh dipakai
sebagai hasil penelitian. Rerun primer akan memakai 20 imputasi dan 5 fold;
bootstrap primer direncanakan memakai 1.000 replikasi setelah output primer baru
diverifikasi.

Smoke test rerun yang diverifikasi tersimpan pada
`results/rerun_20260921_smoke/` dan diringkas pada
`docs/smoke_test_pipeline_rerun_20260921.md`. Smoke test tersebut memakai 2
imputasi dan 2 fold hanya untuk memeriksa pipeline; bukan hasil primer.
