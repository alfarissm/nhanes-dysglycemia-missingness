# Verifikasi Training Primer Tahap 7 Rerun 2026-09-23

Status: training primer dijalankan oleh pengguna dari notebook Jupyter dan outputnya telah diverifikasi secara teknis. Artefak ini belum menyelesaikan Tahap 8 dan belum menjadi kesimpulan tesis.

## Input dan Output

- Notebook eksekusi: `notebooks/01_analisis_nhanes.ipynb`.
- Source code tertanam: `run_temporal_missingness_experiment.py`; hash source cocok dengan file `.py` referensi yang dipertahankan.
- Cohort: `data/processed/rerun_20260921/nhanes_analytic_cohort_v0_1.csv`.
- Output: `results/rerun_20260921_primary/`.
- Manifest dibuat: `2026-09-23T03:08:12+00:00`.
- Notebook mencatat durasi eksekusi sekitar 2,8 menit.

## Konfigurasi Terverifikasi

- Bukan mode quick/smoke test (`quick_smoke_test=false`).
- Outcome primer: `dysglycemia_hba1c_5_7`.
- Multiple imputation: 20 imputasi.
- Cross-validation: 5 fold.
- Kehamilan ketat: tidak diterapkan pada primary run.
- Lima strategi tersedia: CCA, MI, IPW, IPW-trimmed, dan reduced model.
- Auxiliary predictor IPW sesuai protocol: usia, jenis kelamin, dan ras/etnis.

## Pemeriksaan Integritas Output

- Enam artefak wajib tersedia: manifest, threshold OOF, metrik temporal, metrik subgroup, dan dua file prediksi.
- `temporal_metrics.csv` memiliki 24 baris, `subgroup_metrics.csv` 110 baris, dan threshold OOF lima baris.
- Semua threshold berasal dari OOF development dan mencapai target sensitivitas minimal 80%.
- File prediksi berisi tepat 6.504 ID unik locking validation dan 4.698 ID unik evaluasi temporal eksploratori; ID tersebut cocok dengan cohort rerun.
- MI memberi prediksi untuk seluruh peserta pada kedua split. CCA, IPW, dan IPW-trimmed memberi prediksi hanya pada complete-case panel primer, sesuai rancangan.
- Coverage, jumlah peserta scored, probabilitas prediksi, bobot IPW, dan seluruh metrik numerik konsisten serta finite.

## Mengapa Run Relatif Cepat

Durasi sekitar 2,8 menit masuk akal untuk cohort development 12.939 peserta dan 11 prediktor: model yang dipakai adalah elastic-net logistic regression, jumlah fitur kecil, dan tuning `GridSearchCV` menggunakan semua core CPU yang tersedia (`n_jobs=-1`). Kecepatan bukan tanda mode quick karena manifest secara eksplisit mencatat 20 imputasi dan 5 fold.

## Batas Interpretasi dan Langkah Berikutnya

- Output primer telah direview pengguna dan transisi ke Tahap 8 disetujui.
- Jangan menyimpulkan strategi terbaik atau menulis klaim tesis final sebelum evaluasi Tahap 8 selesai.
- Bootstrap CI, ESS IPW, distribusi skor risiko, sensitivity analysis, benchmark logistic regression, dan audit interpretasi belum dijalankan.
- Langkah berikutnya adalah menjalankan komponen Tahap 8 secara terpisah.
