# Rancangan Pivot: Missingness dan Transportabilitas Skrining Disglikemia

Status: scope dan rancangan feasibility. Protocol implementasi analisis ada di
`docs/protocol_analisis.md`; audit feasibility dan cohort rerun dari XPT resmi
telah diverifikasi pada `docs/audit_variabel_dan_cohort_rerun_20260921.md` dan
`docs/cohort_rerun_20260921.md`, sedangkan modeling masih tertunda. First pass
PubMed telah direkonsiliasi, sedangkan systematic literature review formal masih
tertunda.

## Judul Kerja

**Dampak Penanganan Data Hilang terhadap Transportabilitas Temporal Model
Skrining Disglikemia Berbasis HbA1c pada Data NHANES**

Subjudul metode: *Perbandingan Complete-Case Analysis, Multiple Imputation,
dan Inverse-Probability Weighting.*

## Pertanyaan Penelitian

Apakah pembatasan hanya pada peserta dengan data prediktor lengkap mengubah
kelayakan, diskriminasi, kalibrasi, dan performa temporal model skrining
disglikemia berbasis HbA1c bila dibandingkan dengan multiple imputation dan
inverse-probability weighting (IPW)?

Ini bukan pertanyaan "model mana paling akurat". Fokusnya adalah dampak
keputusan penanganan data hilang terhadap hasil model ketika diuji pada periode
NHANES yang lebih baru.

## Kebaruan yang Dapat Diklaim

Targeted literature search belum menemukan studi yang menggabungkan seluruh
elemen berikut dalam satu rancangan:

- Adult NHANES dengan kehamilan yang diketahui dikeluarkan, serta label skrining
  HbA1c tanpa diagnosis diabetes mandiri.
- Perbandingan langsung Complete-Case Analysis, multiple imputation, dan IPW.
- Validasi maju secara temporal hingga NHANES August 2021-August 2023.
- Pelaporan kalibrasi, kelayakan pemberian prediksi, dan perubahan subgroup,
  bukan AUROC saja.

Kebaruan bersifat **pertanyaan metodologis empiris**, bukan algoritma imputation
atau machine-learning baru. Jangan mengklaim penelitian pertama sebelum
systematic literature review formal selesai.

## Mengapa Kandidat Ini Dipilih

- Topik sebelumnya duplikatif pada level target, data, dan Conformal
  Prediction. Kandidat ini menggeser masalah utama menjadi selection akibat data
  hilang.
- Income-to-poverty ratio dan prediktor sosial-ekonomi lain berpotensi tidak
  lengkap pada data survei; audit rerun akan mengukur pola serta perubahannya
  antarperiode.
- Complete-case restriction dapat mengubah peserta yang menerima prediksi dan
  tidak boleh diasumsikan netral tanpa pengujian empiris.
- Metodenya feasible dengan CPU dan data publik; tidak membutuhkan dokter,
  aplikasi klinis, atau algoritma baru yang tidak dapat dibuktikan.

## Cohort dan Label Awal

- Peserta primer: usia minimal 20 tahun tanpa laporan diabetes, dengan HbA1c
  teramati, dan tanpa kehamilan yang diketahui (`RIDEXPRG != 1`). NHANES hanya
  merilis `RIDEXPRG` pada perempuan usia 20-44 tahun; kode `3` berarti status
  tidak dapat ditentukan dan dipertahankan pada analisis primer.
- Sensitivitas kehamilan: keluarkan perempuan usia 20-44 tahun bila
  `RIDEXPRG != 2`, sehingga status kehamilan yang tidak dapat ditentukan tidak
  masuk cohort.
- Outcome utama: `LBXGH >= 5.7`, disebut **HbA1c-defined dysglycemia screening
  outcome**, bukan diagnosis.
- Outcome sekunder: `LBXGH >= 6.5` untuk kandidat diabetes belum terdiagnosis.
- HbA1c hanya menjadi reference outcome dan tidak boleh menjadi prediktor.
- Rancangan waktu: 2011-2016 untuk pengembangan, 2017-March 2020 untuk validasi
  temporal awal/pemeriksaan pipeline, dan August 2021-August 2023 sebagai
  exploratory temporal evaluation. Periode evaluasi tidak digunakan untuk
  keputusan tuning baru.

Penggunaan label 5,7 persen meningkatkan jumlah event untuk analisis missingness
tanpa menghapus analisis sekunder pada ambang 6,5 persen.

### Audit Kecukupan yang Direncanakan

Audit akan memakai peserta usia minimal 20 tahun tanpa laporan diabetes dan
dengan HbA1c teramati. Prediktor yang hilang akan dipertahankan; kehamilan yang
diketahui akan dikeluarkan.

| Periode | Peran | Keluaran audit yang akan dicatat |
| --- | --- | --- |
| Pengembangan 2011-2016 | Pengembangan dan penguncian keputusan | Sampel eligible, event, prevalensi, income hilang, dan panel lengkap |
| Validasi 2017-Maret 2020 | Validasi temporal awal | Sampel eligible, event, prevalensi, income hilang, dan panel lengkap |
| Evaluasi temporal eksploratori Agustus 2021-Agustus 2023 | Evaluasi periode terbaru | Sampel eligible, event, prevalensi, income hilang, dan panel lengkap |

Kecukupan event, missingness, dan kelengkapan panel akan dinilai setelah audit
rerun. Nilai akhir harus dihitung ulang jika panel prediktor atau recoding berubah.

## Panel Prediktor Awal

Panel harus ditetapkan sebelum modeling dan tersedia sebelum pemeriksaan HbA1c:

- Usia, jenis kelamin, kelompok ras/etnis yang dapat diharmonisasi.
- Pendidikan dan income-to-poverty ratio (`INDFMPIR`).
- BMI, lingkar pinggang, rerata tekanan darah sistolik/diastolik.
- Riwayat hipertensi terlapor serta riwayat pernah merokok (`SMQ020`) bila
  harmonisasi disetujui.

Pendidikan, income, dan karakteristik sosial-ekonomi menjadi sumber missingness
yang diteliti. Variabel dengan perubahan instrumen substansial antarperiode,
misalnya alkohol dan aktivitas fisik, tidak dimasukkan tanpa harmonisasi yang
terverifikasi.

## Perbandingan yang Dikunci

1. **Complete-Case Analysis (CCA):** hanya peserta dengan prediktor lengkap.
2. **Multiple Imputation (MI):** imputasi outcome-blind hanya memakai data
   pengembangan; prediksi dari beberapa dataset imputasi dirata-ratakan. Kode
   kategori yang hilang dipetakan ke kategori valid terdekat dan keterbatasan
   pendekatan praktis ini harus diungkapkan.
3. **IPW:** model dilatih pada complete cases dengan bobot peluang kelengkapan
   yang dibangun dari usia, jenis kelamin, dan ras/etnis yang tersedia lengkap.
4. **Reduced high-coverage model:** sensitivity analysis dengan panel
   pra-spesifikasi ber-missingness rendah, untuk memisahkan nilai informasi dari
   kerugian coverage.

Model primer harus satu model terkalibrasi dengan hyperparameter yang dipilih
satu kali pada development complete cases menggunakan cross-validation dan
AUROC. Threshold dipilih terpisah per strategi dari prediksi out-of-fold
development. Logistic Regression dapat menjadi benchmark sensitivitas. Fokusnya
adalah strategi data hilang, bukan algorithm bake-off.

## Evaluasi

- Proporsi peserta yang menerima prediksi dari setiap strategi.
- AUROC, AUPRC, Brier score, calibration intercept, dan calibration slope.
- Sensitivity, specificity, PPV, dan NPV pada threshold terpisah per strategi
  yang dikunci dari data pengembangan.
- Performa pada common complete-case temporal test dan cakupan prediksi pada
  seluruh peserta dengan outcome teramati.
- Perubahan performa menurut usia, jenis kelamin, dan kelompok ras/etnis.
- Distribusi skor risiko pada peserta yang menerima prediksi, distribusi bobot
  IPW, effective sample size, dan sensitivity trimming bobot.
- Sensitivitas bobot survei NHANES untuk deskripsi populasi, tanpa mengklaim
  validitas inferensi survei penuh bila belum memakai resampling strata/PSU.

## Batas Klaim

- MI dan IPW bergantung pada asumsi missing at random, positivity, dan model
  completion yang tidak dapat diverifikasi sepenuhnya dari data.
- Tidak boleh menyatakan bahwa CCA menyebabkan bias; yang dapat diuji adalah
  perbedaan estimasi/performa antarstrategi.
- Tidak boleh menyatakan diagnosis, manfaat klinis, atau prevalensi nasional.
- Outcome yang diimputasi tidak dipakai untuk mengklaim akurasi prediktif;
  evaluasi akurasi memakai HbA1c yang teramati.
- Pemetaan hasil imputasi numerik ke kategori valid terdekat adalah
  keterbatasan implementasi MI primer, bukan imputasi kategorik khusus.

## Literatur Pembeda Awal

- Yoo, Maggiore, dan Jolliet (2026), *Journal of Clinical Epidemiology*:
  NHANES self-assessment dysglycemia screening dengan validasi periode baru,
  tetapi bukan perbandingan CCA-MI-IPW.
  https://doi.org/10.1016/j.jclinepi.2026.112266
- De Silva, Jonsson, dan Demmer (2020), *JAMIA*: machine learning NHANES
  prediabetes dengan MICE, tetapi tanpa IPW dan tanpa forward temporal design.
  https://doi.org/10.1093/jamia/ocz204
- Li, Taylor, Spratt, Karnes, dan Schipper (2021), *Statistics in Medicine*:
  perbandingan MI, IPW, dan AIPW untuk evaluasi AUC/Brier dengan kovariat
  hilang, tetapi bukan aplikasi skrining NHANES atau imputasi saat deployment.
  https://doi.org/10.1002/sim.8978
- Deforth, Heinze, dan Held (2024), *Journal of Clinical Epidemiology*:
  simulasi dampak algoritma imputasi pada prediction model, bukan NHANES.
  https://doi.org/10.1016/j.jclinepi.2024.111539
- Kalpourtzi, Carpenter, dan Touloumi (2024), *Journal of Survey Statistics and
  Methodology*: MI/IPW pada survei kompleks, bukan health screening prediction.
  https://doi.org/10.1093/jssam/smac039

## Next Step

Pertahankan detail teknis di `docs/protocol_analisis.md` dan gunakan ledger SLR
untuk menuntaskan empat full text yang belum terakses, sumber prespesifikasi
lain, citation chaining, dan audit supervisor sebelum klaim gap atau kebaruan
final dibuat.
