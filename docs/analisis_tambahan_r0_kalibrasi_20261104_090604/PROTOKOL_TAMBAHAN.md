# Rencana analisis tambahan: peserta incomplete dan kalibrasi

Tanggal: 4 November 2026. Status: **eksploratori, ditentukan setelah hasil primer dan diagnostik review telah dilihat**. Ini bukan praregistrasi atau perubahan retrospektif terhadap protokol primer v0.2. Rencana ini dicatat sebelum perhitungan bootstrap tambahan.

## Tujuan

1. Menggambarkan kualitas probabilitas MI pada peserta temporal dengan setidaknya satu prediktor panel penuh tidak teramati (R=0).
2. Menampilkan kurva kalibrasi berkelompok dari prediksi temporal tersimpan.

## Data dan pembekuan model

- Input: kohort aktif `data/processed/rerun_20260921/`, manifest primer, metrik primer, dan `predictions_exploratory_temporal_test.csv` pada `results/rerun_20260921_primary/`.
- Outcome: HbA1c ≥5,7%; cohort eligible dengan HbA1c teramati.
- R=1/R=0 diverifikasi terhadap kelengkapan seluruh prediktor dalam kohort.
- Probabilitas MI adalah rata-rata 20 model tersimpan. Model outcome, imputer, hyperparameter, serta threshold development dibekukan. Tidak ada training ulang, pemilihan threshold baru, atau recalibration untuk mengganti prediksi.
- Fitting regresi kalibrasi hanya merupakan penghitungan metrik diagnostik; bukan pelatihan ulang model prediksi untuk digunakan pada peserta.

## Estimasi dan ketidakpastian

- Ringkasan MI: seluruh temporal eligible, R=1, dan R=0. Tidak ada uji selisih antarkelompok atau klaim kesetaraan/superioritas.
- Metrik: AUROC, average precision/AUPRC, Brier score, intercept dan slope regresi kalibrasi bersama, sensitivitas, spesifisitas, PPV, NPV, proporsi outcome, rerata prediksi, dan selisih rerata prediksi terhadap proporsi outcome.
- Threshold primer MI diambil persis dari manifest development.
- Bootstrap tambahan: **1.000 replikasi peserta dengan pengembalian tanpa stratifikasi outcome**, dalam masing-masing populasi, seed dasar `20261104`. Ukuran tiap sampel bootstrap sama dengan ukuran populasi yang diulang; jumlah event dapat berubah.
- IK 95%: persentil 2,5 dan 97,5. Laporkan jumlah replikasi valid. Estimasi metrik memerlukan kedua kelas outcome; catat kegagalan dan peringatan.
- Target IK adalah ketidakpastian evaluasi peserta dengan model, probabilitas, dan threshold tetap. Skema ini berbeda dari bootstrap primer yang mempertahankan jumlah event/non-event, dan tidak mencakup seluruh uncertainty training/MI atau struktur survei PSU/strata.

## Kurva kalibrasi

- Maksimum 10 kelompok kuantil menurut probabilitas dalam tiap kombinasi model/populasi; ties dapat mengurangi jumlah kelompok.
- Titik menampilkan rerata probabilitas dan proporsi outcome per kelompok. Garis penghubung bersifat deskriptif, bukan model kalibrasi yang dipakai untuk memperbarui skor.
- Panel A: CCA, MI, IPW, IPW-trimmed, reduced pada common complete-case yang sama.
- Panel B–D: MI seluruh eligible, R=1, dan R=0. Total dan subset saling beririsan, bukan kelompok independen.
- Panel B–D menampilkan IK binomial Wilson 95% pointwise untuk proporsi outcome dalam bin. IK ini berbeda dari bootstrap metrik dan bukan pita simultan atau ketidakpastian prediksi individual.
- Garis diagonal menyatakan kecocokan ideal probabilitas–proporsi outcome. Kurva berkelompok dapat menyembunyikan penyimpangan di dalam bin.

## Batas interpretasi

Tidak ada pengujian manfaat klinis, generalisasi representatif nasional, pembuktian MAR/positivity, atau evaluasi MNAR dari analisis ini. Probabilitas bersifat fixed ensemble predictions; variasi imputasi/training tidak diulang. Kinerja R=0 tidak dibandingkan secara inferensial dengan R=1. Keluaran primer dan delapan gambar sebelumnya dipertahankan.

## Reproduksibilitas

Script: `scripts/evaluate_incomplete_cases_calibration.py`. Keluaran tambahan disimpan pada folder baru ini, terpisah dari hasil primer. Manifest mencatat checksum input/script/output, versi software, konfigurasi, validasi ID dan metrik, serta waktu pelaksanaan.

Rujukan IK Wilson: Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. Journal of the American Statistical Association, 22(158), 209–212. https://doi.org/10.1080/01621459.1927.10502953
