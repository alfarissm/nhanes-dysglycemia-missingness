# Analisis tambahan MI incomplete cases dan kalibrasi

Analisis ini **post hoc dan eksploratori**, dilaksanakan pada 4 November 2026 setelah hasil primer dan diagnostik review dilihat. Keluaran tambahan dipisahkan dari `results/rerun_20260921_primary/`; tidak ada model outcome/imputer yang dilatih ulang, probabilitas diubah, atau threshold dipilih ulang.

## Temuan utama

Pada 829 peserta temporal dengan setidaknya satu prediktor panel penuh hilang:

- Event HbA1c ≥5,7%: 257 (31,00%).
- AUROC MI: 0,7340 (IK bootstrap tambahan 95% 0,6996–0,7677).
- Average precision/AUPRC: 0,5143 (0,4559–0,5792).
- Brier score: 0,1885 (0,1763–0,2021).
- Intercept kalibrasi bersama slope: −0,2935 (−0,4720–−0,1223).
- Slope kalibrasi: 0,8106 (0,6692–0,9572).
- Sensitivitas: 84,44% (80,07–88,54%); spesifisitas: 53,67% (49,12–57,97%).
- Rerata prediksi 34,73%, proporsi outcome 31,00%; selisih 3,73 poin persentase (IK 95% 0,92–6,54).
- TP=217, FN=40, FP=265, TN=307 pada threshold tetap 0,2656301555210833.

Perluasan coverage MI tidak dengan sendirinya menunjukkan manfaat klinis. Temuan agregat dan kurva menunjukkan kecenderungan overprediction, sementara ketidakpastian tetap kondisional pada probabilitas model yang dibekukan. Tidak dilakukan uji selisih R=0 terhadap R=1 atau uji superioritas/kesetaraan antarmodel.

## Metode ketidakpastian

- Tiga populasi MI dievaluasi: seluruh eligible (4.698), lengkap/R=1 (3.869), dan tidak lengkap/R=0 (829).
- Dalam tiap populasi: 1.000 bootstrap peserta biasa dengan pengembalian, tanpa stratifikasi outcome; percentile 95% CI. Seed dasar 20261104 dengan offset 0, 1, 2. Seluruh 36 kombinasi populasi/metrik memiliki 1.000 replikasi valid.
- Bootstrap primer sebelumnya berstrata outcome; interval tambahannya tidak mengganti interval primer. Tambahan ini mengizinkan frekuensi event bervariasi saat resampling.
- Model, imputer, probabilitas ensemble, dan threshold tetap. Regresi kalibrasi diestimasi ulang untuk penghitungan metrik tiap bootstrap, bukan untuk memperbarui model prediksi.
- Kurva: maksimum 10 bin kuantil per kombinasi model/populasi. Panel A membandingkan lima strategi pada common complete-case tanpa bobot. Panel B–D berisi MI pada total/R=1/R=0 dengan IK Wilson 95% pointwise untuk proporsi outcome per bin. Tidak ada pita simultan dan bukan interval probabilitas individual.
- Catatan istilah: yang tersimpan dan digunakan di sini adalah probabilitas ensemble, yakni rata-rata prediksi dari 20 model; analisis tambahan tidak memerlukan objek 20 estimator terlatih.

## Reproduksi dan berkas

Script: `scripts/evaluate_incomplete_cases_calibration.py`.

Gunakan folder keluaran baru yang memuat salinan rencana tambahan; script menolak folder yang sudah mempunyai `run_manifest.json`.

```powershell
python scripts/evaluate_incomplete_cases_calibration.py --output-dir "docs/<folder_baru>" --n-bootstrap 1000 --seed 20261104
```

- `PROTOKOL_TAMBAHAN.md`: rencana yang dicatat sebelum bootstrap tambahan, dengan status post hoc yang eksplisit.
- `execution_plan.json`: waktu mulai, input/hash, dan konfigurasi.
- `mi_population_summary.csv`: titik estimasi dan confusion counts.
- `mi_bootstrap_confidence_intervals.csv`: 36 interval metrik individual dan replikasi valid.
- `mi_bootstrap_replicates.csv`: 3.000 baris hasil replikasi untuk pemeriksaan kuantil.
- `calibration_bins.csv`: 80 bin dari delapan kombinasi model/populasi.
- `figure_05_calibration_temporal.png` dan `.pdf`: visualisasi empat panel.
- `run_manifest.json`: checksum, versi software, ringkasan, dan validasi.
- `evaluate_incomplete_cases_calibration_source.py`: snapshot source yang dijalankan.

Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the American Statistical Association, 22*(158), 209–212. https://doi.org/10.1080/01621459.1927.10502953

Integrasi Word dan validasi independen disimpan di `D:\skripsi\99_Arsip_Dokumen\tambahan_r0_kalibrasi_20261104_090604\`.
