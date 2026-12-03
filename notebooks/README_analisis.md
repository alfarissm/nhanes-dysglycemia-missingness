# Panduan notebook analisis NHANES

## Berkas utama

- **Notebook kanonik:** [`01_analisis_nhanes.ipynb`](01_analisis_nhanes.ipynb).
- **Pratinjau tanpa kernel:** [`01_analisis_nhanes.html`](01_analisis_nhanes.html).
- Notebook analisis lain tidak diubah pada perapihan ini. Notebook transisi lama bukan pengganti notebook kanonik.

## Cara membaca

1. Buka notebook melalui Jupyter Notebook, JupyterLab, atau editor yang mendukung `.ipynb`. Kode, tabel, dan PNG yang sudah tersimpan tetap terlihat; tidak perlu menjalankan analisis untuk membacanya.
2. Gunakan tabel **Navigasi notebook** untuk berpindah ke Tahap 5–10. Jalur ringkas: Tahap 5.3 → 7.2 → 8.1.1/8.2/8.3 → 9B.2 → 10.2–10.4.
3. Setiap blok diberi penjelasan: **persiapan/definisi**, **baca-saja**, atau **EKSEKUSI MANUAL**. Urutan seluruh 39 sel kode tetap sama.
4. Bila hendak menyegarkan tampilan, jalankan hanya persiapan yang diperlukan dan sel baca-saja secara berurutan. Tahap 10 memiliki persiapan checksum serta definisi sumber mandiri; tidak perlu menjalankan kembali training Tahap 5–9.
5. Jangan memakai **Run All** atau **Run All Above**. Sepuluh sel bertag `manual-execution` tetap ada dan dapat membuat keluaran bila dipanggil. Tag/warna bukan pengaman otomatis. Reproduksi Tahap 10 tetap dinonaktifkan melalui `EXECUTE_STAGE10 = False`.

Nomor `In [...]` dan timestamp berasal dari eksekusi historis yang dipertahankan, bukan nomor urutan baru. Sebagian sel definisi/pembuatan artefak memang belum mempunyai execution count; perapihan tidak mengarang output untuk sel tersebut. Pesan status lama atau widget progress bukan status analisis baru.

HTML pendamping menyajikan seluruh kode dan output statis tanpa kernel dan tanpa skrip eksternal. Tabel dan PNG tetap dapat dibaca secara offline; progress widget interaktif dari sesi lama tidak dijanjikan berfungsi. Metadata widget/output asli tetap disimpan di `.ipynb`.

## Apa yang dirapikan pada 6 November 2026

- Judul, heading, navigasi, tabel artefak aktif, dan panduan membaca metrik.
- Navigasi Tahap 10 digabungkan ke tabel utama, bukan baris tabel terpisah yang rusak.
- Penjelasan singkat sebelum helper, definisi sumber, dan pemanggilan manual.
- Format 30 dari 39 sel kode dirapikan dengan Ruff 0.12.11, panjang baris sasaran 100. Struktur AST seluruh sel tetap identik.
- Sel bertambah dari **74 menjadi 94** karena penambahan **20 sel Markdown**, bukan sel analisis baru. Sel kode tetap 39.
- Tampilan input/output tidak disembunyikan atau digulung secara vertikal oleh metadata sel. Tidak ada output yang dibersihkan atau dihapus.

## Yang tidak berubah

- Semua output, execution count, dan timestamp eksekusi sel lama dipertahankan persis.
- Urutan dan ID sel kode, nilai konfigurasi, perhitungan, model, serta batas anti-overwrite.
- Literal snapshot sumber Tahap 9 dan Tahap 10, termasuk helper, tetap identik dan hash-nya cocok dengan provenance awal. Kode tetap tertanam langsung dalam notebook.
- Cohort, prediksi, hasil primer/sensitivitas/benchmark, bootstrap tersimpan, gambar analisis, script referensi, notebook lain, skripsi, dan artikel jurnal tidak diubah.
- Tidak ada sel analisis yang dijalankan; pemeriksaan kode hanya melalui parsing AST, kompilasi tanpa eksekusi, serta validasi format notebook.

Evaluasi temporal dan tambahan R=0 tetap eksploratori. Perapihan tidak membuktikan asumsi missingness, superioritas antarmetode, atau manfaat klinis.

## Backup dan bukti pemeriksaan

Folder: `D:\skripsi\99_Arsip_Dokumen\rapi_notebook_20261106_163941\`.

- `01_analisis_nhanes.ipynb`: salinan asli sebelum perapihan.
- `validasi_perapihan.json`: validasi struktur, AST, keluaran, penanda manual, snapshot, PNG, dan 142 berkas terlindungi.
- `pemeriksaan_sel_kode.json`: pemeriksaan dan checksum setiap sel kode.
- `perubahan_markdown.json`: perubahan teks setiap sel Markdown lama.
- `LAPORAN_PERAPIHAN.md`: ringkasan dan cara pemulihan.
- Riwayat penerapan juga dicatat di `D:\skripsi\99_Arsip_Dokumen\RIWAYAT_VERSI.md`.

### Mengembalikan notebook sebelumnya

```powershell
Copy-Item "D:\skripsi\99_Arsip_Dokumen\rapi_notebook_20261106_163941\01_analisis_nhanes.ipynb" "D:\skripsi\pivot_missingness_disglikemia_nhanes\notebooks\01_analisis_nhanes.ipynb" -Force
```

SHA-256 notebook setelah revert harus:

```text
f0863e34276c41f1d64c07043c10960feb7f15b2b91c4f0d74aef0265898793d
```

Jika notebook sedang terbuka di editor, simpan/tutup pekerjaan yang diperlukan terlebih dahulu sebelum melakukan pemulihan, lalu muat ulang berkas dari disk. HTML pendamping adalah pratinjau versi rapi dan tidak menggantikan berkas `.ipynb`.
