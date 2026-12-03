# Draft Review Interpretasi Tahap 8 — Rerun 23 September 2026

Status: seluruh komponen komputasional telah diverifikasi; dokumen ini menyiapkan
interpretasi akhir untuk review pengguna. Evaluasi NHANES 2021–2023 tetap disebut
**evaluasi temporal eksploratori**, bukan validasi konfirmatori atau bukti siap
implementasi klinis.

## Jawaban Ringkas Pertanyaan Penelitian

Pada desain dan cohort ini, strategi penanganan prediktor hilang lebih banyak
mengubah **berapa banyak peserta yang menerima skor** daripada kemampuan model
full-predictor membedakan risiko pada peserta yang sama.

- MI memberi skor kepada seluruh 4.698 peserta temporal yang eligible (coverage
  100%).
- CCA, IPW, dan IPW-trimmed hanya dapat memberi skor kepada 3.869 peserta lengkap
  (coverage 82,35%).
- Reduced model memberi skor kepada 4.687 peserta (99,77%), tetapi diskriminasinya
  lebih rendah.
- Pada common complete-case subset yang sama, CCA, MI, IPW, dan IPW-trimmed
  memiliki AUROC yang hampir identik, sekitar 0,7565.

## Hasil Primer pada Evaluasi Temporal Eksploratori

| Strategi | Peserta diberi skor | Coverage | AUROC pada populasi strategi | AUROC pada common complete-case (95% CI bootstrap) |
| --- | ---: | ---: | ---: | ---: |
| CCA | 3.869 | 82,35% | 0,7565 | 0,7565 (0,7411–0,7711) |
| MI | 4.698 | 100,00% | 0,7526 | 0,7566 (0,7412–0,7729) |
| IPW | 3.869 | 82,35% | 0,7565 | 0,7565 (0,7404–0,7716) |
| IPW-trimmed | 3.869 | 82,35% | 0,7565 | 0,7565 (0,7410–0,7722) |
| Reduced | 4.687 | 99,77% | 0,7225 | 0,7270 (0,7103–0,7417) |

AUROC pada populasi strategi tidak boleh dipakai sendirian untuk memilih antara
MI dan CCA/IPW karena populasi yang memperoleh skor berbeda. Perbandingan
diskriminasi paling adil berada pada common complete-case subset.

Interval kepercayaan AUROC CCA, MI, IPW, dan IPW-trimmed saling tumpang tindih
secara luas. Bootstrap yang dilakukan menghitung CI metrik individual, bukan
bootstrap perbedaan berpasangan; karena itu hasil ini tidak membuktikan bahwa
strategi-strategi tersebut identik atau berbeda secara statistik. Kesimpulan yang
tepat adalah: **tidak tampak keunggulan diskriminasi yang jelas** di antara empat
strategi full-predictor pada analisis ini.

Reduced model memiliki coverage hampir setara MI, tetapi AUROC common complete-case
lebih rendah sekitar 0,03 dan Brier score lebih buruk daripada strategi
full-predictor. Ini adalah trade-off coverage versus informasi prediktor, bukan
bukti bahwa reduced model tidak berguna di semua konteks.

## Threshold, Kalibrasi, dan Pemeringkatan Risiko

- Semua threshold dipilih dari prediksi out-of-fold development dan mencapai
  target sensitivitas minimal 80% di development. Tidak ada threshold yang dipilih
  ulang dari evaluasi temporal.
- Pada titik estimasi temporal, sensitivitas berada pada 81,78%–82,30% untuk
  outcome primer. Namun, beberapa batas bawah CI bootstrap berada sedikit di bawah
  80%; target 80% adalah target development, bukan jaminan performa temporal.
- Pada common complete-case subset, calibration slope berada dekat 1 dan CI-nya
  mencakup 1. Calibration intercept untuk strategi full-predictor sedikit negatif
  dan CI-nya tidak mencakup 0. Jadi, kalibrasi tidak boleh disebut sempurna dan
  belum dilakukan recalibration pada periode temporal.
- Event rate meningkat konsisten dari kuintil skor terendah ke tertinggi. Contoh
  pada CCA: 3,75% di Q1 menjadi 54,91% di Q5; pada MI: 4,26% menjadi 53,94%.
  Ini mendukung kemampuan pemeringkatan risiko, bukan bukti manfaat klinis.

## IPW dan Subgroup

- ESS IPW adalah 99,83% dari complete cases pada evaluasi temporal; bobot IPW
  berada sekitar 0,922–1,170 dan trimming hampir tidak mengubah hasil.
- Temuan ini menunjukkan tidak ada instabilitas bobot besar pada data tersebut,
  tetapi tidak membuktikan asumsi MAR, positivity, atau bahwa IPW bebas bias.
- Output subgroup tersedia, tetapi tidak memiliki CI bootstrap subgroup atau uji
  fairness formal. AUROC dan threshold metric bervariasi antarusia dan kelompok
  ras/etnis; variasi tersebut bersifat deskriptif dan tidak boleh dipakai untuk
  klaim perbedaan kelompok.

## Sensitivitas dan Benchmark

1. **Kehamilan ketat:** perubahan AUROC primer hanya sekitar -0,0003 sampai
   -0,0006. Kesimpulan coverage dan diskriminasi tidak berubah.
2. **Outcome HbA1c >=6,5%:** AUROC temporal CCA/IPW sekitar 0,80 dan MI sekitar
   0,79, tetapi outcome ini jauh lebih jarang (94–116 event) dan berbeda dari
   outcome primer. Angka ini bukan delta performa yang dapat dibandingkan langsung
   dengan HbA1c >=5,7%; threshold metric serta AUPRC harus dibaca hati-hati.
3. **Benchmark tanpa regularisasi:** delta AUROC terhadap elastic-net hanya
   -0,00001 sampai +0,00052. Kesimpulan utama tidak bergantung pada penggunaan
   elastic-net.

## Klaim yang Didukung dan yang Tidak Didukung

### Didukung

- Dalam cohort dan pipeline ini, MI meningkatkan coverage dibanding CCA/IPW tanpa
  peningkatan diskriminasi yang jelas pada peserta complete-case yang sama.
- IPW dan IPW-trimmed memberikan hasil sangat mirip dengan CCA; bobot yang diamati
  stabil.
- Reduced predictor panel meningkatkan coverage, tetapi dengan penurunan
  diskriminasi pada evaluasi ini.
- Kesimpulan utama stabil terhadap aturan kehamilan ketat dan benchmark tanpa
  regularisasi.

### Tidak Didukung

- Klaim superioritas statistik atau universal untuk MI, CCA, atau IPW.
- Klaim diagnosis, manfaat klinis, kausalitas, atau kesiapan implementasi model.
- Klaim bahwa MAR/positivity terbukti, IPW bebas bias, atau hasil mewakili seluruh
  populasi nasional.
- Klaim gap/kebaruan final sebelum SLR yang ditunda diselesaikan.

## Artefak Dasar

- `results/rerun_20260921_primary/temporal_metrics.csv`
- `results/rerun_20260921_primary/bootstrap_confidence_intervals_exploratory_temporal_test.csv`
- `results/rerun_20260921_primary/stage8_ipw_weight_ess.csv`
- `results/rerun_20260921_primary/stage8_risk_score_distribution.csv`
- `results/rerun_20260921_primary/stage8_risk_score_quintiles.csv`
- `docs/sensitivitas_kehamilan_ketat_rerun_20260923.md`
- `docs/sensitivitas_outcome_hba1c_6_5_rerun_20260923.md`
- `docs/benchmark_logistic_tanpa_regularisasi_rerun_20260923.md`

## Keputusan Review yang Dibutuhkan

Jika pengguna menyetujui interpretasi ini, Tahap 8 dapat ditandai selesai dari
sisi review. Tahap 9 tetap menunggu SLR yang ditunda serta instruksi pengguna
untuk mulai menulis narasi hasil dan diskusi.
