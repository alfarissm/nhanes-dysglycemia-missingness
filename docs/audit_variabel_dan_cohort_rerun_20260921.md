# Audit Variabel dan Cohort Rerun 2026-09-21

Status: diverifikasi dari output audit yang dijalankan pengguna pada 21 September
2026. Dokumen ini adalah sumber hasil audit aktif; dokumen
`audit_variabel_dan_cohort.md` tetap merupakan arsip historis belum terverifikasi.

## Input dan Artefak

- XPT input: `D:\skripsi\eksperimen_skrining_diabetes_nhanes\data\raw`.
- Script: `scripts/audit_pivot_variables.py`.
- Output: `docs/audit_output_rerun_20260921/`.
- Lima subdirektori periode dan tujuh komponen XPT per periode tersedia:
  `DEMO`, `DIQ`, `GHB`, `BMX`, `BPXO`, `BPQ`, dan `SMQ`.
- Pemeriksaan integritas lulus: total peserta pada `period_feasibility.csv`,
  `missing_patterns.csv`, dan complete-case panel konsisten; usia, jenis kelamin,
  serta ras/etnis tidak memiliki missing value pada seluruh periode.

## Hasil Cohort Primer

| Periode | Peserta | Event HbA1c >=5,7% | Income hilang | Panel kandidat lengkap |
| --- | ---: | ---: | ---: | ---: |
| Development 2011-2016 | 12.939 | 4.044 (31,25%) | 1.095 (8,46%) | 11.013 (85,11%) |
| Validasi 2017-Maret 2020 | 6.504 | 2.244 (34,50%) | 889 (13,67%) | 5.033 (77,38%) |
| Evaluasi temporal eksploratori 2021-2023 | 4.698 | 1.387 (29,52%) | 601 (12,79%) | 3.869 (82,35%) |

Total cohort primer adalah 24.141 peserta. Complete-case panel gabungan
berjumlah 19.915 peserta (82,49%).

## Kehamilan dan Sensitivitas Ketat

| Ringkasan | Jumlah |
| --- | ---: |
| Eligible sebelum mengecualikan kehamilan diketahui | 24.417 |
| Kehamilan diketahui yang dikeluarkan | 276 |
| Cohort primer setelah pengecualian | 24.141 |
| Status kehamilan tidak ditentukan pada perempuan 20-44 tahun | 141 |
| Cohort setelah aturan kehamilan ketat | 24.000 |

Nilai 24.000 konsisten dengan 24.141 dikurangi 141. Nilai ini menggantikan angka
23.999 dalam arsip historis; arsip lama tidak diubah agar jejaknya tetap utuh.

## Missingness yang Terkonfirmasi

- Pola paling umum adalah panel lengkap: 19.915 peserta (82,49%).
- Sebanyak 2.227 peserta (9,22%) hanya kehilangan income-to-poverty ratio.
- Sebanyak 679 peserta (2,81%) kehilangan tekanan darah sistolik dan diastolik
  secara bersamaan.
- Usia, jenis kelamin, dan ras/etnis lengkap pada ketiga periode, sehingga
  memenuhi prasyarat auxiliary variables untuk MI dan completion model IPW.
- Pada development, semua kandidat reduced panel memenuhi kriteria missing rate
  `<=0,5%`: usia, jenis kelamin, ras/etnis 0%; pendidikan 0,04%; riwayat
  hipertensi 0,10%; dan riwayat merokok 0,09%.

Prevalensi dysglycemia yang teramati pada peserta dengan income hilang lebih
tinggi pada setiap periode daripada peserta dengan income teramati: 37,44% vs
30,68% pada development, 36,45% vs 34,19% pada validasi, dan 31,28% vs 29,27%
pada evaluasi temporal. Perbedaan deskriptif ini tidak membuktikan mekanisme
missingness atau kausalitas.

## Keputusan Tahap 5a

Audit data lulus untuk rancangan yang dikunci. Tahap 5 belum selesai karena CSV
cohort dan manifest baru belum dibangun. Jangan menjalankan model, sensitivitas,
atau bootstrap sebelum build cohort baru selesai dan diperiksa.
