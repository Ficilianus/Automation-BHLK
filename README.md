# Otomasi Analisis Kekeringan Hidrologi (SPI / SSI)

Program CLI Python untuk mengotomasi perhitungan indeks kekeringan hidrologi **SPI (*Standardized Precipitation Index*) / SSI (*Standardized Streamflow Index*)** dari data debit harian per Daerah Aliran Sungai (DAS) dan mengekspor hasilnya ke workbook Excel (`.xlsx`).

## Tujuan Program

1. **Mengotomasi pengolahan data debit harian** (ratusan DAS sekaligus, mis. 493 DAS) dari format Excel/CSV menjadi indeks kekeringan bulanan secara cepat dan konsisten.
2. **Menjaga kualitas data** dengan mendeteksi hari hilang pada deret waktu harian serta mengeluarkan bulan terakhir yang jumlah harinya belum lengkap secara kalender.
3. **Menyediakan dua metode perhitungan** (Metode 1 sesuai template awal dan Metode 2 berbasis estimasi Thom/MLE dari nilai positif).
4. **Menghasilkan output ringkas** dalam satu sheet gabungan `SPI` (serta sheet pendukung opsional melalui `--extra`).

---

## Rumus & Metodologi

### 1. Agregasi Bulanan & Deteksi Bulan Tidak Lengkap
- Data debit harian dirata-ratakan per bulan kalender $(y, m)$.
- Suatu bulan dianggap **lengkap** jika jumlah hari data unik $\ge$ jumlah hari kalender pada bulan tersebut. Bulan yang tidak lengkap otomatis dikeluarkan dari perhitungan.
- Seluruh perhitungan parameter dilakukan **terpisah per bulan kalender** (Januari s.d. Desember, masing-masing menggunakan seluruh tahun yang tersedia untuk bulan tersebut).

### 2. Proporsi Nilai Nol ($q$)
$$q = \frac{m}{n}$$
dengan $m$ adalah jumlah data bulanan bernilai $\le 0$ dan $n$ adalah jumlah tahun valid pada bulan kalender tersebut.

### 3. Estimasi Parameter Distribusi Gamma ($\alpha$, $\beta$)

#### Metode 1 (Template — *Method of Moments*)
Menggunakan seluruh nilai bulanan pada bulan kalender tersebut:
$$\lambda = \frac{\bar{x}}{s^2}, \qquad \beta = \frac{1}{\lambda} = \frac{s^2}{\bar{x}}, \qquad \alpha = \bar{x} \cdot \lambda = \frac{\bar{x}^2}{s^2}$$
dengan $\bar{x}$ adalah rata-rata dan $s$ adalah simpangan baku sampel ($\text{ddof} = 1$).

#### Metode 2 (Catatan Mentor — Estimasi Thom / MLE)
Menggunakan hanya nilai positif ($x_i > 0$) pada bulan kalender tersebut:
$$A = \ln(\bar{x}_{>0}) - \frac{1}{n_{>0}} \sum_{x_i > 0} \ln(x_i)$$
$$\alpha = \frac{1 + \sqrt{1 + \frac{4A}{3}}}{4A}, \qquad \beta = \frac{\bar{x}_{>0}}{\alpha}$$
*(Guard keamanan: jika $n_{>0} < 2$ atau $A \le 0$, parameter ditangani secara aman tanpa menghasilkan error `#DIV/0!` / `#NUM!`.)*

### 4. Transformasi Probabilitas Kumulatif ke SPI / SSI
$$G(x) = \int_0^x \frac{1}{\beta^\alpha \Gamma(\alpha)} t^{\alpha - 1} e^{-t/\beta} \, dt$$
$$H(x) = q + (1 - q) \cdot G(x)$$
$$\text{SPI/SSI} = \Phi^{-1}\big(H(x)\big)$$
dengan $\Phi^{-1}$ adalah invers fungsi distribusi normal baku (`NORM.S.INV`).
- Pada **Metode 2**, jika $x \le 0$ maka $G(x) = 0$; jika $q = 1$ maka $\text{SPI/SSI} = 0$; dan $H(x)$ dibatasi ke rentang $[10^{-10},\ 1 - 10^{-10}]$.

### 5. Klasifikasi Kekeringan McKee (1993) — Metode 2

| Rentang Nilai SPI / SSI | Kelas |
| :--- | :--- |
| $\le -2.0$ | Sangat kering |
| $-2.0 < \text{SPI} \le -1.5$ | Kering parah |
| $-1.5 < \text{SPI} \le -1.0$ | Kering sedang |
| $-1.0 < \text{SPI} < 1.0$ | Normal |
| $1.0 \le \text{SPI} < 1.5$ | Basah sedang |
| $1.5 \le \text{SPI} < 2.0$ | Sangat basah |
| $\ge 2.0$ | Ekstrem basah |

---

## Struktur Folder

```text
.
├── app/                   # Aplikasi Web Lokal (FastAPI + UI Statis Tanpa CDN)
│   ├── server.py          # Server lokal 127.0.0.1:8000
│   ├── config.py          # Konfigurasi path terpusat
│   ├── jobs.py            # Manajer job, antrean tunggal, pembatalan, SSE
│   ├── api_spi.py         # Endpoint API modul SPI/SSI
│   ├── api_hujan.py       # Endpoint API modul Curah Hujan
│   ├── api_files.py       # Endpoint Riwayat, unduh, hapus, buka folder
│   ├── services_spi.py    # Pembungkus murni kode SPI
│   ├── services_hujan.py  # Pembungkus murni kode Hujan
│   └── web/               # HTML/JS/CSS & font lokal (jalan offline)
├── code/                  # Modul inti & CLI lama SPI/SSI
├── hujan/                 # Modul inti Analisis Curah Hujan (salinan Proyek B)
├── design/                # File HTML & PNG referensi desain Stitch
├── dataset/               # Input data debit harian SPI/SSI (.xlsx / .csv)
├── dataset_hujan/         # Input data mentah curah hujan per pos (.xlsx)
├── templete/              # Template referensi Excel SPI
├── data SOS/              # Lokasi hasil analisis SPI/SSI (.xlsx)
├── hasil/                 # Lokasi hasil analisis curah hujan (PDF, Excel, grafik/, gabungan/)
├── requirements.txt       # Dependensi gabungan (SPI + Hujan + FastAPI/Uvicorn)
└── run_app.bat            # Peluncur otomatis aplikasi web lokal (Windows)
```

## Cara Menjalankan

### 1. Mode Aplikasi Web Lokal (Disarankan)
Klik dua kali **`run_app.bat`** atau jalankan dari terminal:
```bat
run_app.bat
```
Skrip akan menyiapkan `.venv`, menginstal `requirements.txt` bila perlu, menjalankan server lokal pada `http://127.0.0.1:8000`, dan membuka browser secara otomatis. Aplikasi berjalan 100% lokal (tanpa hosting, tanpa login, tanpa internet).

### 2. Mode CLI Lama (Tetap Didukung)
```bash
pip install -r requirements.txt
python code/main.py
# Contoh multi-pulau via CLI:
python code/main.py --file "wflow akhir nov 26.xlsx" --sheets jawa,bali --mode pisah --method 2 --output SPI_Test
```

## Dukungan Dataset Multi-Sheet / Multi-Pulau (SPI/SSI)
- Pada aplikasi web, langkah **Pilih Pulau / Sheet** memindai seluruh sheet secara 2-lapis (header instan + tanggal akhir di latar belakang dengan cache disk).
- **Mode A (Pisah per pulau):** menghasilkan `<nama_output>_<pulau>.xlsx` di subfolder `data SOS/<nama_output>/`. Opsi `--extra` menyertakan sheet pendukung per pulau.
- **Mode B (Gabung jadi satu):** menghasilkan satu file `data SOS/<nama_output>.xlsx` berisi gabungan union `(Year, Month)`. Bulan tidak lengkap tetap dievaluasi per pulau; sel di luar rentang tanggal pulau dibiarkan kosong. Jika terdapat kode DAS ganda lintas sheet, kolom diberi awalan nama sheet. Opsi `--extra` di Mode B hanya menyertakan sheet `Kelas` gabungan untuk Metode 2.

## Lokasi Hasil & Cara Menambah Dataset
- **Hasil SPI / SSI:** tersimpan di folder `data SOS/` (`.xlsx`).
- **Hasil Analisis Curah Hujan:** tersimpan per proses di folder `hasil/<nama_proses>/` dengan subfolder `laporan/` (PDF), `excel/` (`hasil_analisis.xlsx` + sheet `Koordinat & Jarak`), `grafik/` (PNG + scatter jarak vs korelasi), `presentasi/` (`<nama_proses>.pptx`), `peta/` (`peta_posisi_pos.png`, `matriks_jarak.png`), `data/`, dan `metadata.json`. Data gabungan awal tersimpan di `hasil/gabungan/` beserta file pendamping `<NamaPos>_koordinat.json`. Proses lama di root `hasil/` tetap dipertahankan dengan tanda `(format lama)`.
- **Menambah Dataset SPI/SSI:** letakkan file `.xlsx` atau `.csv` ke folder `dataset/`, lalu klik **Segarkan** di halaman *Analisis SPI / SSI*.
- **Menambah Dataset Curah Hujan:** letakkan file Excel mentah per pos hujan ke folder `dataset_hujan/`, lalu jalankan tab **Olah & Gabung Data** di halaman *Analisis Data Curah Hujan*.

Pada mode interaktif, program akan menanyakan:
1. Nomor file dataset dari folder `dataset/`
2. Pilihan metode (`[1]` Metode 1 Template atau `[2]` Metode 2 Mentor)
3. Nama file hasil (disimpan otomatis ke folder `data SOS/`)
4. Opsi sheet data pendukung (`[y/N]`):
   - **`N` (Default)**: hanya membuat 1 sheet `SPI` berisi nilai angka hasil perhitungan (ukuran file kecil ~1–2 MB, proses cepat).
   - **`y` (`--extra`)**: menyertakan sheet `Kelas` (khusus Metode 2), `Data bulanan` (rumus `AVERAGEIFS`), dan `jawa` (data harian asli).

> **Catatan:** Nilai pada sheet `SPI` (dan `Kelas`) adalah nilai angka statis yang dihitung langsung oleh program Python (disimpan pada presisi penuh dengan format tampilan `0.000`), bukan rumus Excel hidup.
