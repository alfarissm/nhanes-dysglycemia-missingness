# Verifikasi Bootstrap Tahap 8A Rerun 2026-09-23

Status: bootstrap dijalankan oleh pengguna pada output primer Tahap 7 dan telah diverifikasi secara teknis. Ini adalah interval kepercayaan evaluasi-sampel; bukan uji beda berpasangan antarstrategi dan bukan retraining model.

## Input dan Output

- Input primer: `results/rerun_20260921_primary/`.
- Split: `exploratory_temporal_test` (2021–2023).
- Output: `results/rerun_20260921_primary/bootstrap_confidence_intervals_exploratory_temporal_test.csv`.
- Metode: stratified evaluation-sample percentile bootstrap.
- Replikasi yang diminta: 1.000.
- Seed: `20260915`.

## Pemeriksaan Integritas

- Output memiliki 120 baris: 12 kombinasi strategi/populasi evaluasi x 10 metrik.
- Lima strategi dan seluruh populasi evaluasi yang dipra-spesifikasi tersedia.
- Semua metrik yang berlaku memiliki 1.000 sampel bootstrap valid.
- Titik estimasi bootstrap cocok dengan `temporal_metrics.csv`, dan setiap titik berada di dalam CI 95%-nya.
- Coverage pada `common_complete_case` sengaja tidak dihitung; kolomnya kosong dan memiliki nol sampel valid sesuai desain fungsi bootstrap.

## Batas Interpretasi

- CI ini menggambarkan ketidakpastian sampling pada peserta evaluasi temporal eksploratori saja.
- CI tidak menangkap ketidakpastian dari retraining, tuning, atau multiple imputation.
- CI tidak boleh digunakan sebagai uji signifikansi perbedaan antarstrategi.
- Periode 2021–2023 tetap harus disebut evaluasi temporal eksploratori.

## Langkah Berikutnya

Lanjutkan 8B secara terpisah: simpan dan review ESS IPW, distribusi skor risiko, dan ringkasan subgroup. Sensitivity analysis serta benchmark logistic regression tetap menunggu review komponen tersebut.
