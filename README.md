# Penanganan Nilai Prediktor yang Hilang untuk Skrining Disglikemia pada NHANES

Repositori kode, notebook analisis, manifest konfigurasi, data prediksi, dan artefak hasil untuk penelitian:

> **Penanganan Nilai Prediktor yang Hilang untuk Skrining Disglikemia: Cakupan dan Kalibrasi pada NHANES**  
> Muhamad Al Fariz, Rinto Priambodo, Riny Nurhajati  
> Program Studi Informatika, Fakultas Teknologi dan Desain, Universitas Pembangunan Jaya

## Ringkasan Penelitian

Penelitian ini mengevaluasi strategi penanganan nilai prediktor yang hilang—**Complete-Case Analysis (CCA)**, **Multiple Imputation (MI)** (`IterativeImputer` + `BayesianRidge`, 20 imputasi), **Inverse-Probability Weighting (IPW)**, **IPW-trimmed**, serta **reduced model** (6 prediktor)—untuk skrining disglikemia berbasis HbA1c ≥ 5,7% pada data survei NHANES (n = 24.141 peserta dewasa tanpa diagnosis diabetes sebelumnya):

- **Pengembangan (2011–2016)**: n = 12.939 (4.044 *event*; 11.013 *complete cases*)
- **Validasi awal (2017–Maret 2020)**: n = 6.504 (2.244 *event*; 5.033 *complete cases*)
- **Evaluasi temporal eksploratori (Agustus 2021–Agustus 2023)**: n = 4.698 (1.387 *event*; 3.869 *complete cases*, 829 *incomplete cases* / R=0)

### Temuan Utama (Evaluasi Temporal)

- **Cakupan prediksi**: MI menjangkau 100,00% peserta (4.698/4.698), sedangkan CCA dan kedua varian IPW mencakup 82,35% (3.869/4.698).
- **Kinerja pada *common complete-case* (n = 3.869)**: model 11 prediktor memiliki AUROC berdekatan (0,7565–0,7566; *Brier score* 0,1743–0,1748; *slope* kalibrasi 0,9666–1,0043), sedangkan *reduced model* berada pada AUROC 0,7270.
- **Evaluasi tambahan MI pada peserta tidak lengkap (R=0, n = 829)**: AUROC 0,7340 (IK 95% 0,6996–0,7677), sensitivitas 84,44%, spesifisitas 53,67%, PPV 45,02%, NPV 88,47%, namun terdapat *overprediction* (rerata prediksi 34,73% vs proporsi *outcome* 31,00%; *slope* kalibrasi 0,8106 [IK 95% 0,6692–0,9572]).

## Struktur Repositori

```text
.
├── notebooks/
│   ├── 01_analisis_nhanes.ipynb                  # Notebook kanonik eksperimen primer & sensitivitas
│   ├── 04_analisis_tambahan_r0_kalibrasi.ipynb   # Analisis tambahan post hoc R=0 & kalibrasi
│   ├── 02_slr_pubmed.ipynb                       # Notebook dokumentasi SLR / PubMed
│   ├── 03_proposal_docx.ipynb                    # Generator dokumen proposal
│   └── README_analisis.md
├── scripts/
│   ├── audit_pivot_variables.py                  # Audit kelengkapan variabel NHANES
│   ├── build_analytic_cohort.py                  # Pembentukan kohort analitik bersama dari XPT NHANES
│   ├── run_temporal_missingness_experiment.py    # Pipeline CCA, MI, IPW, IPW-trimmed, & reduced model
│   ├── bootstrap_temporal_metrics.py             # Fixed-prediction bootstrap 1.000 replikasi
│   ├── evaluate_incomplete_cases_calibration.py  # Evaluasi MI pada R=0 & kurva kalibrasi
│   ├── build_tahap9_result_artifacts.py          # Pembuatan tabel CSV & grafik PNG hasil
│   └── ...                                       # Skrip pendukung SLR & utilitas dokumen
├── data/processed/rerun_20260921/
│   ├── nhanes_analytic_cohort_v0_1.csv           # Kohort analitik NHANES (de-identified, n=24.141)
│   └── nhanes_analytic_cohort_v0_1_manifest.json # Manifest spesifikasi kohort
├── results/
│   ├── rerun_20260921_primary/                   # Prediksi tersimpan, metrik, bootstrap, ESS, manifest primer
│   ├── rerun_20260923_diabetes_hba1c_6_5/        # Analisis sensitivitas: outcome HbA1c >= 6,5%
│   ├── rerun_20260923_strict_pregnancy/          # Analisis sensitivitas: eksklusi kehamilan lebih ketat
│   └── rerun_20260923_unpenalized_logistic_benchmark/ # Benchmark regresi logistik tanpa regularisasi
└── docs/
    ├── rancangan_pivot.md                        # Rancangan penelitian
    ├── protocol_analisis.md                      # Protokol analisis & anti-leakage
    ├── analisis_tambahan_r0_kalibrasi_20261104_090604/ # Keluaran & manifest analisis R=0 dan kalibrasi
    └── tahap9_hasil_rerun_20261003_v3/           # Ringkasan tabel & grafik hasil utama
```

## Lingkungan & Reproduksibilitas

Eksperimen primer dan analisis tambahan dijalankan pada Python 3.13 dengan `numpy 2.2.6`, `pandas 2.3.2`, `scikit-learn 1.7.1`, dan `matplotlib 3.10.6`.

```bash
pip install -r requirements.txt
```

Untuk memeriksa kembali hasil evaluasi tambahan R=0 dan kalibrasi dari prediksi primer yang sudah dibekukan (tanpa melatih ulang model):

```bash
python scripts/evaluate_incomplete_cases_calibration.py
```

Seluruh konfigurasi (*seed*, *hyperparameter*, ambang *out-of-fold*, batas *trimming* IPW, dan SHA-256 berkas masukan/keluaran) tercatat pada `results/rerun_20260921_primary/run_manifest.json` dan `docs/analisis_tambahan_r0_kalibrasi_20261104_090604/run_manifest.json`.

## Sumber Data

Data berasal dari arsip publik **National Health and Nutrition Examination Survey (NHANES)** yang diterbitkan oleh National Center for Health Statistics (CDC), mencakup siklus 2011–2016, prapandemi 2017–Maret 2020, dan Agustus 2021–Agustus 2023.
