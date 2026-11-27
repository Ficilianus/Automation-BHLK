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
├── code/
│   ├── main.py            # Alur CLI interaktif & argumen opsional
│   ├── reader.py          # Pembaca dataset (.xlsx/.csv), deteksi hari hilang & bulan tidak lengkap
│   ├── metode.py          # Perhitungan Metode 1 & Metode 2 (SciPy/NumPy)
│   ├── builder.py         # Penulis workbook Excel dengan XlsxWriter
│   ├── validator.py       # Validasi regresi, SciPy, dan LibreOffice headless
│   └── requirements.txt
├── dataset/               # Input data debit harian (.xlsx / .csv) [diabaikan Git]
├── templete/              # Template referensi Excel [diabaikan Git]
└── data SOS/              # Folder output hasil (.xlsx) [diabaikan Git]
```

## Instalasi & Cara Pakai

```bash
pip install -r code/requirements.txt
python code/main.py
```

Pada mode interaktif, program akan menanyakan:
1. Nomor file dataset dari folder `dataset/`
2. Pilihan metode (`[1]` Metode 1 Template atau `[2]` Metode 2 Mentor)
3. Nama file hasil (disimpan otomatis ke folder `data SOS/`)
4. Opsi sheet data pendukung (`[y/N]`):
   - **`N` (Default)**: hanya membuat 1 sheet `SPI` berisi nilai angka hasil perhitungan (ukuran file kecil ~1–2 MB, proses cepat).
   - **`y` (`--extra`)**: menyertakan sheet `Kelas` (khusus Metode 2), `Data bulanan` (rumus `AVERAGEIFS`), dan `jawa` (data harian asli).

> **Catatan:** Nilai pada sheet `SPI` (dan `Kelas`) adalah nilai angka statis yang dihitung langsung oleh program Python (disimpan pada presisi penuh dengan format tampilan `0.000`), bukan rumus Excel hidup.
