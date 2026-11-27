# Otomasi Analisis Kekeringan Hidrologi (SPI / SSI)

Program CLI Python untuk mengotomasi pembuatan workbook Excel analisis kekeringan (Standardized Precipitation / Streamflow Index) dari data debit harian.

## Struktur Folder

```text
project/
├── templete/          # Berisi file template .xlsx (dicari otomatis)
├── dataset/           # Tempat menaruh file data debit harian (.xlsx / .csv)
├── data SOS/          # Folder penyimpanan file hasil (.xlsx)
└── code/
    ├── main.py        # Alur CLI interaktif
    ├── reader.py      # Pembaca dataset, deteksi hari hilang & bulan tidak lengkap
    ├── metode.py      # Perhitungan Metode 1 (Template) & Metode 2 (Mentor/Thom MLE)
    ├── builder.py     # Penulis workbook Excel dengan XlsxWriter
    ├── validator.py   # Validasi regresi, SciPy, dan LibreOffice headless
    ├── requirements.txt
    └── README.md
```

## Instalasi Dependensi

```bash
pip install -r code/requirements.txt
```

## Format Hasil (Sheet `SPI`)

Secara default, file hasil di folder `data SOS/` hanya berisi **satu sheet gabungan bernama `SPI`**:
- **Baris 1 (Header)**: `Year`, `Month`, lalu seluruh kode DAS (mis. `jawa_L0001`, `jawa_L0002`, ...) dengan format tebal dan *freeze panes* di `C2`.
- **Baris 2 dst.**: Satu baris per bulan lengkap secara kronologis (bulan terakhir yang belum lengkap otomatis dikeluarkan).
- **Isi Sel**: Nilai angka statis hasil perhitungan program (disimpan pada presisi penuh dengan tampilan format angka `0.000`). **Catatan**: nilai pada sheet `SPI` (dan `Kelas`) dihitung langsung oleh program Python dan **bukan rumus Excel**. Sel yang datanya kosong dibiarkan kosong (*blank*).

## Cara Pakai

Jalankan mode CLI interaktif dari root proyek:

```bash
python code/main.py
```

Program akan meminta:
1. Nomor file dataset dari folder `dataset/`
2. Pilihan metode:
   - `[1]` **Metode 1 (Template)**: Method of Moments per bulan kalender pada seluruh data.
   - `[2]` **Metode 2 (Mentor)**: Estimasi Thom/MLE hanya pada nilai `> 0` per bulan kalender, penanganan `q` dan batas `H` di `[1E-10, 1-1E-10]`, serta klasifikasi McKee.
3. Nama file hasil (tanpa `.xlsx`, otomatis disimpan ke `data SOS/`).
4. Konfirmasi sheet pendukung (`Sertakan sheet data pendukung? [y/N]`):
   - Jika `y` (atau lewat flag `--extra`), workbook akan menyertakan sheet `Kelas` (khusus Metode 2), `Data bulanan` (dengan rumus `AVERAGEIFS`), dan `jawa` (data harian asli).

### Argumen Opsional (untuk pengujian / otomasi)

```bash
# Proses penuh Metode 2 ke folder data SOS/ dengan validasi
python code/main.py --file dataset/jawa.xlsx --method 2 --output hasil_spi_jawa --validate

# Sertakan sheet pendukung (--extra)
python code/main.py --file dataset/jawa.xlsx --method 2 --output hasil_spi_extra --extra

# Validasi regresi Metode 1 terhadap template (menyertakan bulan tidak lengkap)
python code/main.py --file "templete/template SOS/jawa (1).xlsx" --method 1 --output regresi_m1 --das L0001 --include-incomplete --validate
```
