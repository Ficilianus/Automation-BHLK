REVISI OUTPUT (perubahan dari versi sebelumnya)

Logika perhitungan Metode 1 dan Metode 2 TIDAK berubah. Yang berubah hanya lokasi penyimpanan dan tampilan hasil.

1. LOKASI OUTPUT
- File hasil disimpan di folder "data SOS" (pakai spasi, persis seperti itu), bukan lagi "output".
- Folder dibuat otomatis jika belum ada. Path dibuat relatif terhadap lokasi program, dan ditampilkan ke user di akhir proses.
- Pertanyaan nama output di CLI tetap ada, hanya folder tujuannya yang berubah.
- Ganti semua referensi "output" di kode, README, dan pesan CLI.

2. TAMPILAN HASIL (SATU SHEET GABUNGAN, TANPA BLOK PERHITUNGAN)
Sheet per-DAS yang memuat blok Mean, St.Dev, lambda, beta, alpha, n, freq, q, Bin/Limit dan tabel AC:AP tidak lagi ditampilkan. Gantinya, buat SATU sheet bernama "SPI" dengan format berikut:
- Baris 1 (header): A1 = "Year", B1 = "Month", C1 dst. = nama sheet DAS dari baris 5 sheet "jawa" (mis. jawa_L0001, jawa_L0002, ...), satu kolom per DAS, urutan sama dengan dataset.
- Baris 2 dst.: satu baris per bulan lengkap, urut kronologis (Year, Month: 2001 1, 2001 2, ...). Mode normal berjumlah 309 baris data karena bulan tidak lengkap dikeluarkan.
- Isi sel = nilai SPI (Metode 1: SPI template; Metode 2: SPI/SSI hasil metode mentor), berupa ANGKA (bukan rumus), disimpan presisi penuh dan ditampilkan dengan number format "0.000".
- Tanpa merge cell, tanpa warna khusus. Header tebal, freeze panes di C2 (baris header dan kolom Year/Month tetap terlihat), lebar kolom DAS seragam (sekitar 11), kolom Year/Month sempit.
- Sel yang tidak bisa dihitung (mis. data kosong) dibiarkan kosong, bukan "#N/A" atau 0.

3. SHEET TAMBAHAN
- Default: file output hanya berisi sheet "SPI". Perhitungan internal tetap dilakukan di Python (sesuai rumus template untuk Metode 1, Thom/MLE untuk Metode 2), tanpa menulis blok parameter ke Excel.
- Sediakan opsi CLI --extra (tanya "Sertakan sheet data pendukung? [y/N]"). Jika y, tambahkan:
  a. "Data bulanan": format dan rumus AVERAGEIFS persis seperti template (agar bisa ditelusuri).
  b. "jawa": data harian asli.
  c. "Kelas": tabel dengan struktur sama seperti "SPI", isinya klasifikasi McKee per sel (hanya Metode 2 / jika diminta).
- Tanpa opsi ini, ukuran file harus jauh lebih kecil dari versi sebelumnya (target beberapa MB, bukan >100 MB).

4. VALIDASI ULANG
- Bandingkan sheet "SPI" baru dengan hasil versi sebelumnya (atau nilai cached sheet jawa_L0001 di template untuk DAS L0001, mode --include-incomplete): selisih maksimum harus <= 1e-6 untuk semua DAS yang diuji.
- Cek jumlah kolom DAS = 493, jumlah baris data = 309, tidak ada #N/A atau #NUM! di sheet.
- Laporkan ukuran file dan waktu proses, lalu tampilkan 10 baris pertama beberapa DAS pertama sebagai contoh.

5. PERSYARATAN LAIN
- Perbarui README (lokasi output "data SOS", penjelasan sheet "SPI", opsi --extra).
- Karena nilai statis (bukan rumus hidup), tulis catatan singkat di README bahwa hasil dihitung oleh program dan bukan rumus Excel.
- Jika ada ambiguitas, tuliskan asumsimu lebih dulu dan tanya sebelum lanjut.