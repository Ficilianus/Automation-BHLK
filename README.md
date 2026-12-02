# Hidro Toolkit Dashboard — Aplikasi Web Analisis Hidrologi Lokal

**Hidro Toolkit Dashboard** adalah aplikasi web lokal berbasis **FastAPI + HTML/Tailwind/JavaScript** (berjalan 100% offline di `http://127.0.0.1:8000` tanpa internet, tanpa CDN, dan tanpa login) untuk mengotomasi dua alur kerja utama hidrologi:

1. **Analisis Kekeringan Hidrologi (SPI / SSI)** — mengolah data debit/hujan harian ratusan DAS sekaligus (termasuk workbook multi-pulau/multi-sheet) menjadi indeks kekeringan bulanan beserta klasifikasi McKee.
2. **Analisis Kualitas & Konsistensi Data Curah Hujan (Standar Modul 1 PUPR)** — memeriksa kelengkapan, anomali, duplikat, jarak geografis antar pos, uji statistik resmi sesuai **Modul 1 - Analisis Curah Hujan** (*Balai Teknik Bendungan, Kementerian PUPR*), serta menghasilkan laporan **PDF**, **Excel**, **grafik PNG**, dan **presentasi PowerPoint (.pptx)** secara otomatis.

---

## Halaman & Fitur Aplikasi Web

Aplikasi memiliki 4 halaman utama di `app/web/`:

| Halaman | Berkas | Fungsi Utama |
| :--- | :--- | :--- |
| **Beranda** | `index.html` | Ringkasan modul, status proses aktif, dan akses cepat ke kedua alat analisis serta riwayat. |
| **Analisis SPI / SSI** | `spi.html` | Wizard 5 langkah: pilih dataset, pemindaian sheet/pulau 2 lapis (instan + cache disk), pilih metode & mode ekspor (Pisah / Gabung), pratinjau hasil, dan pantau progres SSE real-time. |
| **Analisis Data Curah Hujan** | `hujan.html` | 4 mode kerja (*Olah & Gabung Data*, *Cek Data Kosong*, *Analisis 10 Tahap*, *Jalankan Seluruh Alur*), pratinjau & koreksi manual koordinat pos, opsi periode (`best10`, `all`, `custom`), opsi Modul 1 & heatmap pembanding, serta pantau progres SSE + pembatalan aman. |
| **Riwayat & Berkas** | `riwayat.html` | Daftar riwayat proses per folder (`hasil/<nama_proses>/`) maupun hasil lama (`(format lama)`), unduh PDF/Excel/PPTX, bangun ulang PPTX dari hasil tersimpan, buka folder langsung di Explorer, dan hapus proses. |

---

## Modul 1: Analisis Kekeringan Hidrologi (SPI / SSI)

### Tujuan
Mengotomasi perhitungan **Standardized Precipitation Index (SPI)** / **Standardized Streamflow Index (SSI)** dari data harian banyak DAS/stasiun secara cepat, konsisten, dan tahan terhadap data tidak lengkap.

### Data & Format Input (`dataset/`)
- Letakkan file `.xlsx` atau `.csv` di folder `dataset/`.
- Mendukung workbook **multi-sheet / multi-pulau** (misalnya `wflow akhir nov 26.xlsx` dengan sheet `jawa`, `bali`, `kalimantan`, `papua`, dll.).
- **Struktur sheet standar:**
  - **Baris 1–5:** Header metadata & nama DAS (5 baris header, kolom `A` = label tanggal, kolom `B` ke kanan = masing-masing DAS).
  - **Baris 6 ke bawah:** Data harian berurutan (kolom `A` = tanggal harian, kolom `B..` = nilai debit/curah hujan numerik).
- Pembacaan file Excel berkecepatan tinggi menggunakan `python-calamine` (dengan pemindaian sheet 2-lapis dan cache disk di `code/_sheet_scan_cache.json`).

### Rumus & Metodologi SPI / SSI

1. **Agregasi Bulanan & Deteksi Bulan Tidak Lengkap**
   - Data harian dirata-ratakan per bulan kalender $(y, m)$.
   - Suatu bulan dianggap **lengkap** jika jumlah hari data unik $\ge$ jumlah hari kalender bulan tersebut (misal 31 hari untuk Januari, 28/29 hari untuk Februari). Bulan yang tidak lengkap otomatis dikeluarkan dari perhitungan.
   - Perhitungan parameter dilakukan **terpisah per bulan kalender** (Januari s.d. Desember).

2. **Proporsi Nilai Nol ($q$)**
   $$q = \frac{m}{n}$$
   dengan $m$ = jumlah data bulanan bernilai $\le 0$ dan $n$ = jumlah tahun valid pada bulan kalender tersebut.

3. **Estimasi Parameter Distribusi Gamma ($\alpha$, $\beta$)**
   - **Metode 1 (Template — *Method of Moments*):** Menggunakan seluruh nilai bulanan pada bulan kalender tersebut:
     $$\lambda = \frac{\bar{x}}{s^2}, \qquad \beta = \frac{1}{\lambda} = \frac{s^2}{\bar{x}}, \qquad \alpha = \bar{x} \cdot \lambda = \frac{\bar{x}^2}{s^2}$$
     dengan $\bar{x}$ rata-rata dan $s$ simpangan baku sampel ($\text{ddof} = 1$).
   - **Metode 2 (Estimasi Thom / MLE):** Menggunakan hanya nilai positif ($x_i > 0$):
     $$A = \ln(\bar{x}_{>0}) - \frac{1}{n_{>0}} \sum_{x_i > 0} \ln(x_i), \qquad \alpha = \frac{1 + \sqrt{1 + \frac{4A}{3}}}{4A}, \qquad \beta = \frac{\bar{x}_{>0}}{\alpha}$$
     *(Guard keamanan: jika $n_{>0} < 2$ atau $A \le 0$, parameter ditangani aman tanpa `#DIV/0!` / `#NUM!`.)*

4. **Transformasi ke SPI / SSI**
   $$G(x) = \int_0^x \frac{1}{\beta^\alpha \Gamma(\alpha)} t^{\alpha - 1} e^{-t/\beta} \, dt, \qquad H(x) = q + (1 - q)\cdot G(x), \qquad \text{SPI/SSI} = \Phi^{-1}\big(H(x)\big)$$
   Pada Metode 2: jika $x \le 0$ maka $G(x) = 0$; jika $q = 1$ maka $\text{SPI/SSI} = 0$; dan $H(x)$ dibatasi pada $[10^{-10},\ 1 - 10^{-10}]$.

5. **Klasifikasi Kekeringan McKee (1993) — Metode 2**

   | Rentang Nilai SPI / SSI | Kelas |
   | :--- | :--- |
   | $\le -2{,}0$ | Sangat kering |
   | $-2{,}0 < \text{SPI} \le -1{,}5$ | Kering parah |
   | $-1{,}5 < \text{SPI} \le -1{,}0$ | Kering sedang |
   | $-1{,}0 < \text{SPI} < 1{,}0$ | Normal |
   | $1{,}0 \le \text{SPI} < 1{,}5$ | Basah sedang |
   | $1{,}5 \le \text{SPI} < 2{,}0$ | Sangat basah |
   | $\ge 2{,}0$ | Ekstrem basah |

### Hasil Keluaran SPI / SSI (`data SOS/`)
- **Mode A (Pisah per pulau):** menghasilkan file `<nama_output>_<pulau>.xlsx` di dalam folder `data SOS/<nama_output>/` (masing-masing berisi sheet `SPI`, plus sheet `Kelas`, `Data bulanan`, dan sheet data asli bila opsi `--extra` aktif).
- **Mode B (Gabung jadi satu):** menghasilkan satu file `data SOS/<nama_output>.xlsx` berisi **satu sheet per pulau/sheet** yang dipilih (serta sheet `Kelas_<pulau>` opsional bila `--extra` aktif).

---

## Modul 2: Analisis Data Curah Hujan (Standar Modul 1 PUPR)

### Tujuan
Melakukan audit mutu, kelengkapan, deteksi anomali, verifikasi silang antar pos hujan, serta uji statistik kelayakan seri hujan sesuai **Modul 1 - Analisis Curah Hujan** (*Balai Teknik Bendungan, Kementerian PUPR*) dan **Water Resources Council (1981)** sebelum data digunakan untuk analisis debit banjir desain.

### Data & Format Input

1. **Data Mentah Per Pos (`dataset_hujan/`):**
   - Satu file `.xlsx` per pos hujan (misal `Ciamis.xlsx`, `Cineam.xlsx`, `post Danasari.xlsx`).
   - **Sheet tahunan:** bernama 2 digit atau 4 digit tahun (misal `'14'` / `'2014'`), berisi matriks **Tanggal (`1..31`) × Bulan (`Jan..Des`)**. Tanggal kalender yang tidak ada (misal 30/31 Februari, 31 April) otomatis diabaikan.
   - **Koordinat Pos (opsional otomatis):** dibaca dari sheet `KetStat` baris ke-7 (`C7:K7`) berformat DMS (`Derajat | Menit | Detik | LS/LU | - | Derajat | Menit | Detik | BT/BB`). Jika tidak terbaca, tersedia input koreksi manual di UI sebelum analisis dijalankan.

2. **Data Gabungan Terstandarisasi (`hasil/gabungan/`):**
   - Dihasilkan oleh tab **Olah & Gabung Data**, berisi `<NamaPos>_curah_hujan.xlsx` (kolom `no`, `tanggal` `YYYY-MM-DD`, `curah hujan (mm)`) dan file pendamping `<NamaPos>_koordinat.json`.

### 4 Mode Kerja di Halaman Curah Hujan
1. **Olah & Gabung Data:** Menggabungkan sheet-sheet tahunan dari `dataset_hujan/` dalam rentang tahun pilihan ke `hasil/gabungan/` serta mengekstrak metadata koordinat.
2. **Cek Data Kosong:** Memeriksa kelengkapan setiap tahun pada file gabungan (jumlah hari terisi, null, persentase kosong, dan rincian per bulan).
3. **Analisis 10 Tahap:** Menjalankan seluruh rangkaian audit mutu, uji statistik Modul 1, koordinat & jarak, heatmap, PDF, Excel, dan PPTX ke folder proses `hasil/<nama_proses>/`.
4. **Jalankan Seluruh Alur:** Menggabungkan tahap Olah & Gabung + Cek Data Kosong + Analisis 10 Tahap dalam satu proses terpadu.

### Metodologi & Rumus Resmi (Modul 1 - Analisis Curah Hujan)

Seluruh uji statistik resmi dijalankan pada seri **HHMT** (*Hujan Harian Maksimum Tahunan*) per pos urut kronologis dengan tingkat signifikansi $\alpha = 0{,}05$ (`DEFAULT_ALPHA = 0.05` di `hujan/config.py`):

1. **Penyaringan Seri HHMT Awal**
   - Tahun dengan data hilang $> 20\%$ (`BATAS_DATA_HILANG_TAHUNAN = 0.20`) atau kosong total dikeluarkan dari seri uji statistik.
   - Nilai $\text{HHMT} < 50\text{ mm}$ (`AMBANG_HHMT_MIN_MODUL1 = 50.0`) dibuang terlebih dahulu sesuai Bab 3 Modul 1. Seluruh tahun yang dibuang dicatat beserta alasannya.
   - Jika panjang seri $n < 20$, laporan menampilkan peringatan *"kurang dari 20 tahun, hasil kurang andal"*; jika $n < 10$, uji outlier tidak dapat dijalankan.

2. **Uji Outlier — Water Resources Council (1981), Bab 3.1**
   - Transformasi logaritma: $y_i = \log_{10}(\text{HHMT}_i)$, rata-rata $\bar{y}$, simpangan baku sampel $S_y$ ($\text{ddof} = 1$), koefisien skewness sampel $C_s$ (koreksi bias).
   - Batas outlier:
     $$Y_H = \bar{y} + K_n S_y, \qquad Y_L = \bar{y} - K_n S_y, \qquad \text{Batas (mm)} = 10^Y$$
     dengan $K_n$ dari **Tabel 3.1 Modul 1** ($n = 10..140$, interpolasi linier di antara titik tabel; $n > 140$ ditandai di luar tabel).
   - Aturan pemeriksaan: $C_s > +0{,}4$ periksa **atas saja**; $C_s < -0{,}4$ periksa **bawah saja**; $-0{,}4 \le C_s \le +0{,}4$ periksa **keduanya**.
   - Outlier bawah langsung dibuang; outlier atas ditandai *"perlu diverifikasi kebenarannya"* (hanya dibuang jika opsi *"Buang outlier atas yang tidak terverifikasi"* dicentang).

3. **Uji Trend — Spearman Rank, Bab 3.2**
   $$R_{sp} = 1 - \frac{6 \sum_{i=1}^{n} D_i^2}{n(n^2 - 1)}, \qquad D_i = K_{xi} - K_{yi}, \qquad t_t = R_{sp}\sqrt{\frac{n - 2}{1 - R_{sp}^2}}, \qquad \nu = n - 2$$
   dengan $K_{yi} = 1..n$ (kronologis) dan $K_{xi}$ peringkat nilai kecil ke besar (nilai kembar/*ties* memakai rata-rata peringkat). Tidak ada trend jika $t(\nu, 2{,}5\%) < t_t < t(\nu, 97{,}5\%)$.

4. **Uji Stabilitas Varians (F) & Mean (t), Bab 3.3**
   - Seri dibagi dua bagian kronologis: $n_1 = \lfloor n/2 \rfloor$, $n_2 = n - n_1$.
   - **Uji F (Stabilitas Varians):** $F_t = \frac{s_1^2}{s_2^2}$ ($\nu_1 = n_1 - 1$, $\nu_2 = n_2 - 1$), diuji dua sisi pada $\alpha = 5\%$: stabil jika $F(\nu_1,\nu_2, 2{,}5\%) < F_t < F(\nu_1,\nu_2, 97{,}5\%)$.
   - **Uji t (Stabilitas Mean — *Pooled Variance*):**
     $$t_t = \frac{\bar{x}_1 - \bar{x}_2}{\sqrt{\dfrac{(n_1-1)s_1^2 + (n_2-1)s_2^2}{n_1 + n_2 - 2}\left(\dfrac{1}{n_1} + \dfrac{1}{n_2}\right)}}, \qquad \nu = n_1 + n_2 - 2$$
     Stabil jika $t(\nu, 2{,}5\%) < t_t < t(\nu, 97{,}5\%)$.

5. **Uji Independensi Serial Lag-1 — Box-Jenkins (1970), Bab 3.4**
   $$r_1 = \frac{\sum_{i=1}^{n-1}(x_i - \bar{x})(x_{i+1} - \bar{x})}{\sum_{i=1}^{n}(x_i - \bar{x})^2}, \qquad L = \frac{-1 - 1{,}96\sqrt{n - 2}}{n - 1}, \qquad U = \frac{-1 + 1{,}96\sqrt{n - 2}}{n - 1}$$
   Data dinyatakan independen jika $L < r_1 < U$ (disertai catatan jumlah celah tahun bila ada tahun yang dibuang).

6. **Skoring Mutu Data (0–100)**
   - **Kelengkapan Pos Utama (20%)** + **Kelengkapan Pos Pembanding (10%)**
   - **Validitas Fisik & Kejadian Ekstrem (20%)** *(penalti dari data negatif, run identik, ekstrem $>150\text{ mm}$ tak terkonfirmasi, dan bulan basah nol palsu)*
   - **Uji Outlier WRC 1981 (10%)**: tidak ada = `10`, hanya bawah dibuang = `8`, atas belum verifikasi / tidak dapat diuji = `5`
   - **Uji Trend Spearman Modul 1 (10%)**: tidak ada trend = `10`, ada trend = `4`, tidak dapat diuji = `5`
   - **Uji Stabilitas F & t (15%)**: lolos keduanya = `15`, lolos satu = `9`, gagal keduanya = `4`
   - **Uji Independensi Box-Jenkins $r_1$ (15%)**: lolos = `15`, gagal = `7`, $n$ kecil = `10`
   - **Klasifikasi Akhir:** $\ge 80$ = **Layak**, $60\text{–}79{,}9$ = **Layak dengan Koreksi**, $< 60$ = **Tidak Layak**.

7. **Audit Tambahan, HHMT/HHMB, Duplikat Harian Bulanan & Geospasial**
   - **Tabel HHMT Berwarna & HHMB Pos Target:** Merah pudar (`#F7C6C6`) untuk $> 150\text{ mm}$ / anomali, Kuning pudar (`#FFF2A8`) untuk duplikat, Abu-abu (`#E7E9ED`) untuk tidak lengkap/kosong.
   - **Deteksi Duplikat Data Harian 1 Bulan Penuh:** Memeriksa kesamaan data harian hari demi hari (dari tanggal 1 s/d akhir bulan, mengecualikan bulan kosong/0 mm total), baik **intra-pos** pada Pos Target maupun **antar-pos** (Pos Target vs setiap Pos Pembanding), lalu menampilkannya di PPT dan sheet `Duplikat_Bulanan_Antar_Pos`.
   - **Jarak Geografis Haversine ($R = 6371{,}0088\text{ km}$) Antar Semua Pasangan Pos:** Menghitung jarak untuk seluruh pasangan $C(n,2) = \frac{n(n-1)}{2}$ (matriks simetris $n \times n$, daftar pasangan terurut, diagram jaringan semua pasangan dengan label jarak anti-tumpuk pada `peta_posisi_pos.png`, serta grafik indikatif `jarak_vs_korelasi.png`).
- **Pengelompokan Per DAS & Peta Indonesia Offline:** Dataset mentah dikelompokkan dalam `dataset_hujan/<NamaDAS>/<NamaPos>.xlsx` (mis. `dataset_hujan/Citanduy/Ciamis.xlsx`; file langsung di root terbaca sebagai `(tanpa DAS)`), dan hasil gabungan per DAS disimpan di `hasil/gabungan/<NamaDAS>/`. Halaman web dilengkapi dropdown **Filter DAS** (termasuk opsi *Semua DAS*) dan **Peta Indonesia Interaktif 100% offline** berbasis SVG + GeoJSON lokal (`app/web/assets/indonesia.geojson`, disederhanakan dari Natural Earth 110m Public Domain/CC0).
   - **Heatmap 2 Versi + Selisih:** Membandingkan **Versi A (Data Mentah sebelum pipeline)** dan **Versi B (Setelah Pipeline)** pada skala warna gabungan seragam (0–100% kelengkapan & 0–maks gabungan mm), disertai gambar **Selisih (B - A)** bila ada perubahan.
   - **Uji Tambahan (di luar Modul 1):** Mann-Kendall, Sen's slope, IQR/MAD/Grubbs, Soewarno/Durbin-Watson/Runs Test, Pettitt, SNHT, Buishand, von Neumann, Double Mass Curve (Chow Test), dan RAPS disajikan hanya di lampiran PDF/PPT/Excel (dikontrol flag `TAMPILKAN_UJI_TAMBAHAN` di `hujan/config.py`) dan tidak memengaruhi skor maupun kesimpulan utama.

### Hasil Keluaran Analisis Curah Hujan (`hasil/<nama_proses>/`)
Setiap proses disimpan terisolasi dalam folder `hasil/<nama_proses>/`:
- `laporan/Laporan_Analisis_Hujan_*.pdf`: Laporan PDF resmi lengkap (ringkasan eksekutif, kelengkapan, heatmap mentah vs pipeline, anomali, HHMT berwarna, klimatologi, perbandingan pos, metodologi & 4 grafik uji Modul 1, kesimpulan, geospasial, serta lampiran Uji Tambahan).
- `excel/hasil_analisis.xlsx`: Workbook lengkap berisi sheet `Status_Kelengkapan`, `Statistik_Deskriptif`, `Total_Tahunan`, `HHMT`, `Rincian_HHMT`, `HHMB_Pos_Utama`, `Duplikat_Bulanan_Antar_Pos`, `Korelasi_Spearman_Pos`, `Data_Ekstrem`, `Pencilan_Outlier`, `Rekap_Uji_Statistik`, `Uji Modul 1`, `Heatmap Data`, `Koordinat & Jarak`, `Matriks_Jarak_Antar_Pos`, dan `Uji_Tambahan_Non_Modul1`.
- `presentasi/<nama_proses>.pptx`: Presentasi PowerPoint 16:9 siap tayang dengan tabel berwarna, grafik resolusi tinggi, dan *speaker notes* rumus lengkap.
- `grafik/`: Seluruh PNG 200 DPI (`grafik_heatmap_pos_utama_mentah.png`, `grafik_heatmap_pos_utama_pipeline.png`, `grafik_heatmap_pos_utama_selisih.png`, 4 grafik uji Modul 1, klimatologi, boxplot, overlay, matriks korelasi, scatter regresi, HHMT, massa ganda, RAPS, jarak vs korelasi).
- `peta/`: Peta offline sebaran pos hujan (`peta_posisi_pos.png`).
- `metadata.json` & `log_proses.txt`: Metadata proses dan catatan eksekusi lengkap.

---

## Struktur Folder Proyek

```text
.
├── app/                   # Aplikasi Web Lokal (FastAPI + UI Statis 100% Offline)
│   ├── server.py          # Server lokal 127.0.0.1:8000 & manajemen proses
│   ├── config.py          # Konfigurasi path & validasi nama proses
│   ├── jobs.py            # Manajer job tunggal, SSE stream, JSON-safe converter, pembatalan aman
│   ├── api_spi.py         # Endpoint API modul SPI/SSI
│   ├── api_hujan.py       # Endpoint API modul Curah Hujan
│   ├── api_files.py       # Endpoint Riwayat, unduh, hapus, build ulang PPT, buka folder
│   ├── services_spi.py    # Layanan eksekusi SPI/SSI
│   ├── services_hujan.py  # Layanan eksekusi Analisis Curah Hujan & Modul 1
│   └── web/               # HTML/JS/CSS & aset lokal (index, spi, hujan, riwayat)
├── code/                  # Modul inti & CLI SPI/SSI (reader, metode, builder, main)
├── hujan/                 # Modul inti Analisis Curah Hujan (config.py & src/)
├── referensi/             # Dokumen referensi standar (Modul 1 Analisis Curah Hujan.pdf)
├── tests/                 # Pengujian otomatis (test_modul_hujan.py)
├── dataset/               # Input dataset debit/hujan harian SPI/SSI (.xlsx / .csv)
├── dataset_hujan/         # Input data mentah per DAS: dataset_hujan/<NamaDAS>/<NamaPos>.xlsx
├── templete/              # Template referensi Excel SPI
├── data SOS/              # Output analisis SPI/SSI (.xlsx)
├── hasil/                 # Output gabungan & folder hasil per proses curah hujan
├── requirements.txt       # Dependensi Python
└── run_app.bat            # Peluncur otomatis aplikasi web lokal (Windows)
```

---

## Cara Menjalankan

### 1. Mode Aplikasi Web Lokal (Disarankan)
Klik dua kali **`run_app.bat`** atau jalankan dari terminal:
```bat
run_app.bat
```
Skrip otomatis menyiapkan `.venv`, memeriksa dependensi `requirements.txt`, menyalakan server lokal pada `http://127.0.0.1:8000`, dan membuka browser.

### 2. Mode CLI SPI / SSI
```bash
pip install -r requirements.txt
python code/main.py
# Contoh multi-pulau via CLI:
python code/main.py --file "wflow akhir nov 26.xlsx" --sheets jawa,bali --mode pisah --method 2 --output SPI_Test
```

---

## Pengujian Otomatis

Untuk memverifikasi seluruh perhitungan **Modul 1 - Analisis Curah Hujan** (perbandingan independen numpy/scipy dengan toleransi `1e-9`, nilai tetap Tabel 3.1 $K_n$, kasus tepi, heatmap 2 versi + selisih, serta konsistensi PDF/PPT/Excel Citanduy):

```bat
.venv\Scripts\python.exe tests\test_modul_hujan.py
```
