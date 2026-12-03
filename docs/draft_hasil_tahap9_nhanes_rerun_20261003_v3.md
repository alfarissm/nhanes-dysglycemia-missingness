# Draf Hasil NHANES — Tahap 9A (Revisi Pelaporan v3)

Status: draf narasi hasil berbasis artefak rerun yang telah diverifikasi. Dokumen ini belum merupakan dokumen Word, belum memuat pembahasan literatur, dan tidak memakai klaim gap atau kebaruan karena SLR sedang dipause.

## Temuan Utama

Pada evaluasi temporal eksploratori 2021–2023, Multiple Imputation (MI) memberi prediksi kepada seluruh 4.698 peserta eligible (cakupan 100,00%). Complete-Case Analysis (CCA), IPW, dan IPW-trimmed masing-masing memberi prediksi kepada 3.869 peserta (cakupan 82,35%); dengan demikian, MI mencakup 829 peserta tambahan. Pada subset 3.869 peserta complete-case yang sama, AUROC CCA, MI, IPW, dan IPW-trimmed hampir identik, yaitu 0,7565–0,7566. Hasil ini menunjukkan perbedaan utama pada cakupan prediksi, bukan keunggulan diskriminasi yang jelas di antara strategi full-predictor.

## 1. Cohort Analitik

Cohort analitik terdiri dari 24.141 peserta NHANES dewasa tanpa diabetes yang dilaporkan sendiri, dengan HbA1c teramati. Outcome primer adalah disglikemia berbasis HbA1c ≥5,7%. Periode Agustus 2021 sampai Agustus 2023 diperlakukan sebagai evaluasi temporal eksploratori.

**Tabel 1. Ringkasan cohort analitik per split waktu.**

| Split | Peserta eligible | Event HbA1c ≥5,7% | Event HbA1c ≥6,5% | Peserta complete-case panel primer |
| --- | ---: | ---: | ---: | ---: |
| Development 2011–2016 | 12.939 | 4.044 | 386 | 11.013 |
| Locking validation 2017–Maret 2020 | 6.504 | 2.244 | 227 | 5.033 |
| Evaluasi temporal eksploratori 2021–2023 | 4.698 | 1.387 | 116 | 3.869 |

Model primer, strategi penanganan prediktor hilang, dan threshold telah dikunci pada data development. Detail konfigurasi tersedia pada `docs/protocol_analisis.md` dan manifest rerun; tidak ada tuning atau pemilihan threshold ulang pada evaluasi temporal.

## 2. Cakupan Prediksi dan Kinerja pada Populasi yang Memperoleh Skor

**Tabel 2. Cakupan prediksi dan kinerja temporal pada populasi yang memperoleh skor dari strategi masing-masing.**

| Strategi | Peserta diberi skor / eligible | Cakupan | AUROC | AUPRC | Brier score | Sensitivitas | Spesifisitas |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CCA | 3.869 / 4.698 | 82,35% | 0,7565 | 0,5157 | 0,1748 | 82,30% | 56,44% |
| MI | 4.698 / 4.698 | 100,00% | 0,7526 | 0,5143 | 0,1768 | 82,05% | 57,02% |
| IPW | 3.869 / 4.698 | 82,35% | 0,7565 | 0,5158 | 0,1747 | 82,21% | 56,52% |
| IPW-trimmed | 3.869 / 4.698 | 82,35% | 0,7565 | 0,5158 | 0,1747 | 82,21% | 56,48% |
| Reduced | 4.687 / 4.698 | 99,77% | 0,7225 | 0,4718 | 0,1840 | 81,78% | 51,73% |

MI memberi prediksi untuk seluruh peserta eligible. CCA, IPW, dan IPW-trimmed hanya memberi prediksi kepada peserta dengan panel prediktor primer lengkap. Model reduced mencapai cakupan mendekati MI; pada populasi yang memperoleh skornya, AUROC adalah 0,7225, AUPRC 0,4718, dan Brier score 0,1840.

Nilai AUROC pada Tabel 2 tidak digunakan untuk menentukan strategi yang lebih baik karena populasi yang memperoleh skor berbeda. Perbandingan diskriminasi yang adil dilakukan pada subset complete-case yang sama pada bagian berikutnya.

## 3. Perbandingan pada Subset Complete-Case yang Sama

Sebanyak 3.869 peserta temporal memiliki seluruh prediktor primer dan menjadi populasi yang sama untuk membandingkan strategi. Interval kepercayaan (IK) 95% berasal dari 1.000 replikasi bootstrap pada sampel evaluasi; IK ini bukan uji beda berpasangan antarstrategi.

**Tabel 3. Perbandingan kinerja pada subset complete-case yang sama.**

| Strategi | AUROC (IK 95%) | AUPRC | Brier score | Calibration intercept | Calibration slope |
| --- | ---: | ---: | ---: | ---: | ---: |
| CCA | 0,7565 (0,7411–0,7711) | 0,5157 | 0,1748 | -0,1645 | 0,9666 |
| MI | 0,7566 (0,7412–0,7729) | 0,5174 | 0,1743 | -0,1211 | 1,0043 |
| IPW | 0,7565 (0,7404–0,7716) | 0,5158 | 0,1747 | -0,1627 | 0,9711 |
| IPW-trimmed | 0,7565 (0,7410–0,7722) | 0,5158 | 0,1747 | -0,1627 | 0,9711 |
| Reduced | 0,7270 (0,7103–0,7417) | 0,4725 | 0,1819 | -0,0604 | 1,0006 |

AUROC strategi full-predictor berada pada kisaran 0,7565–0,7566 pada subset yang sama. IK 95% masing-masing tumpang tindih secara luas. Oleh karena bootstrap yang tersedia adalah IK metrik individual, hasil ini dilaporkan sebagai tidak menunjukkan keunggulan diskriminasi yang jelas, tanpa menyatakan kesetaraan atau superioritas statistik. Calibration slope strategi full-predictor berada dekat 1, sedangkan calibration intercept tetap sedikit negatif; kalibrasi tidak disebut sempurna dan belum dilakukan recalibration pada periode temporal.

## 4. Threshold, Diagnostik IPW, dan Pemeringkatan Risiko

Pada estimasi titik temporal, sensitivitas outcome primer berkisar dari 81,78% sampai 82,30%. Nilai tersebut menggunakan threshold yang telah dikunci dari prediksi out-of-fold development dan tidak dipilih ulang dari evaluasi temporal.

Untuk IPW, effective sample size (ESS) pada evaluasi temporal adalah 3.862,2 dari 3.869 complete cases (99,83%). Bobot IPW berkisar 0,922–1,170; trimming pada persentil ke-1 dan ke-99 membatasi rentang atas menjadi 1,130 serta menghasilkan metrik yang hampir sama. ESS tinggi menunjukkan tidak ada ketidakstabilan bobot besar pada data ini, tetapi tidak membuktikan asumsi missing at random atau positivity.

Proporsi outcome meningkat dari kuintil skor risiko terendah ke tertinggi pada semua strategi. Sebagai contoh, CCA meningkat dari 3,75% pada Q1 menjadi 54,91% pada Q5, sedangkan MI meningkat dari 4,26% menjadi 53,94%.

## 5. Analisis Sensitivitas

Pada analisis sensitivitas kehamilan ketat, AUROC temporal outcome primer berubah sekitar -0,0003 sampai -0,0006 di seluruh strategi. Cakupan dan pola relatif antarstrategi tetap serupa dengan analisis primer.

Pada outcome sensitivitas HbA1c ≥6,5%, jumlah event temporal adalah 94 pada CCA/IPW dan 116 pada MI/reduced. AUROC CCA/IPW sekitar 0,802 dan MI 0,793, sedangkan reduced 0,673. Outcome ini lebih jarang dan berbeda dari outcome primer; hasilnya dilaporkan sebagai sensitivitas terpisah dan tidak dibandingkan langsung sebagai perubahan performa terhadap outcome primer.

## 6. Benchmark Regresi Logistik Tanpa Regularisasi

Benchmark regresi logistik tanpa regularisasi menghasilkan perubahan AUROC temporal terhadap elastic-net antara -0,00001 dan +0,00052. Perubahan ini kecil untuk seluruh strategi; pada pipeline ini, diskriminasi temporal yang dilaporkan tidak banyak berubah pada benchmark tanpa regularisasi.

## 7. Batas Pelaporan Draf

- Evaluasi temporal 2021–2023 tetap eksploratori.
- IK bootstrap adalah IK metrik individual dan bukan uji beda berpasangan antarstrategi.
- Hasil subgroup tersedia dalam artefak, tetapi tanpa IK bootstrap subgroup atau uji fairness formal; tidak dibuat klaim perbedaan kelompok dalam narasi ini.
- Draf ini hanya menuliskan hasil. Pembahasan, keterbatasan lengkap, kesimpulan, dan konteks penelitian terdahulu menunggu SLR yang sedang dipause.

## 8. Paket Tabel dan Gambar Tahap 9B

Paket pelaporan revisi tersedia pada `docs/tahap9_hasil_rerun_20261003_v3/`. Paket ini hanya merangkum artefak rerun terverifikasi dan tidak mengubah cohort atau model.

- Tabel 1: `table_01_cohort_split.csv` — ukuran cohort, event, dan complete case pada setiap split.
- Tabel 2: `table_02_primary_temporal_strategy_scored.csv` — cakupan dan metrik pada populasi yang memperoleh skor dari setiap strategi.
- Tabel 3: `table_03_primary_common_complete_case.csv` — perbandingan subset complete-case yang sama dan IK bootstrap AUROC 95%.
- Tabel 4: `table_04_ipw_ess_temporal.csv` — ESS serta distribusi bobot IPW.
- Tabel 5: `table_05_sensitivity_benchmark.csv` — analisis sensitivitas dan benchmark.
- Tabel 6: `table_06_risk_quintile_event_rate_temporal.csv` — jumlah peserta dan proporsi outcome pada setiap kuintil skor risiko.

![Gambar 1. Cakupan prediksi pada evaluasi temporal eksploratori.](tahap9_hasil_rerun_20261003_v3/figure_01_coverage_temporal.png)

![Gambar 2. AUROC pada subset complete-case yang sama (n=3.869) dengan IK bootstrap 95%; IK tersebut adalah IK metrik individual, bukan uji beda berpasangan antarstrategi.](tahap9_hasil_rerun_20261003_v3/figure_02_auroc_common_complete_case.png)

![Gambar 3. Proporsi outcome HbA1c ≥5,7% menurut kuintil skor risiko per strategi.](tahap9_hasil_rerun_20261003_v3/figure_03_risk_quintile_event_rate.png)

![Gambar 4. Kestabilan AUROC pada analisis sensitivitas dan benchmark. Panel kiri menunjukkan AUROC elastic-net primer; panel kanan menunjukkan perubahan terhadap primer (garis 0 berarti tidak ada perubahan).](tahap9_hasil_rerun_20261003_v3/figure_04_robustness_auroc.png)

## Artefak Sumber

- `docs/cohort_rerun_20260921.md`
- `results/rerun_20260921_primary/run_manifest.json`
- `results/rerun_20260921_primary/temporal_metrics.csv`
- `results/rerun_20260921_primary/bootstrap_confidence_intervals_exploratory_temporal_test.csv`
- `results/rerun_20260921_primary/stage8_ipw_weight_ess.csv`
- `results/rerun_20260921_primary/stage8_risk_score_quintiles.csv`
- `docs/review_interpretasi_tahap8_rerun_20260923.md`
- `docs/tahap9_hasil_rerun_20261003_v3/report_manifest.json`
