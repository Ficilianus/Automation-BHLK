TUGAS: PERBAIKAN MODUL ANALISIS DATA CURAH HUJAN
(folder per proses analisis, koordinat & jarak antar pos, ekspor PPT)

KONTEKS
Modul "Analisis Data Curah Hujan" pada Hidro Toolkit Dashboard (D:\6. Projek automation BHLK; kode hujan ada di paket "hujan\", FastAPI + frontend Stitch) sudah menghasilkan Excel, PDF resmi, dan grafik PNG (grafik_boxplot_bulanan, grafik_deret_bulanan, grafik_heatmap_pos_utama, grafik_hhmt_timeseries, grafik_klimatologi_bulanan, grafik_massa_ganda_rasio, grafik_matriks_korelasi, grafik_overlay_tahunan, grafik_raps, grafik_scatter_regresi, dst.). Saya ingin 3 tambahan.

ATURAN UTAMA
- JANGAN mengubah logika perhitungan statistik/hidrologi yang sudah ada (kelengkapan, HHMT, Chow, RAPS, Spearman, Mann-Kendall, homogenitas, skoring). Perubahan hanya pada penyimpanan hasil, fitur koordinat/jarak, ekspor PPT, dan antarmuka.
- Semua berjalan lokal tanpa internet. Jangan memakai CDN, tile peta online, atau API eksternal.
- Antarmuka mengikuti desain Stitch yang sudah dipakai (kuning-biru, komponen sama). Jangan mendesain ulang gaya.
- Hasil perhitungan lama harus tetap identik (angka, tabel, grafik) kecuali penambahan baru di bawah.
- Jangan menebak diam-diam: tulis asumsi lebih dulu, tanyakan jika ambigu.

TAHAP 0: ANALISIS (singkat, sebelum menulis kode)
Baca kode analisis hujan, pembuat PDF, penyimpan hasil, endpoint, dan UI. Ringkas titik yang diubah. Buka 2-3 file data contoh dan tunjukkan di sel mana koordinat ditemukan dan format isinya, lalu tunggu persetujuan saya untuk asumsi parsing koordinat.

1. FOLDER HASIL PER PROSES ANALISIS
- Di awal (form "Mulai Analisis" pada UI, dan CLI jika ada) tambahkan input wajib "Nama Proses Analisis" (mis. "Citanduy_Nov2026").
- Validasi: tidak kosong, maks 60 karakter, tanpa karakter ilegal Windows (\ / : * ? " < > |), tanpa titik/spasi di ujung, bukan nama yang dicadangkan Windows (CON, NUL, dst.), cegah path traversal. Spasi diganti garis bawah pada nama folder (nama tampilan asli disimpan di metadata).
- Jika nama sudah ada, tampilkan pilihan: "Buat versi baru (_2, _3, ...)" atau "Timpa" (dengan konfirmasi). Default aman: versi baru.
- Semua keluaran satu proses disimpan di folder "hasil\<nama_proses>\" dengan subfolder rapi:
    hasil\<nama_proses>\
      laporan\   (PDF)
      excel\     (hasil_analisis.xlsx)
      grafik\    (semua PNG)
      presentasi\ (PPTX)
      peta\      (peta pos & matriks jarak)
      data\      (data gabungan hasil Menu 1, bila dipakai)
      metadata.json (nama proses, waktu, mode, parameter, versi program, daftar file)
- Ganti tujuan lama "proyek_hujan/output/grafik" dan penyimpanan lain ke struktur ini. Semua path lewat satu konfigurasi.
- Halaman "Riwayat & Hasil" dan "Beranda" harus menampilkan hasil per proses (nama proses, tanggal, daftar file, tombol buka folder / unduh PDF / unduh PPT / hapus proses dengan konfirmasi). Proses lama yang ada di folder "hasil" dibiarkan, tampilkan sebagai "(format lama)", jangan dipindah atau dihapus otomatis.

2. KOORDINAT & JARAK ANTAR POS
a. Ekstraksi koordinat dari data:
- Pada file data pos, biasanya sel A6 berisi "Koordinat" dan sel C6:F6 (merged) berisi titik koordinatnya. Baca nilainya dari sel kiri-atas range merge (gunakan info merged cells, bukan menebak kolom). Cari fleksibel: jika A6 bukan "Koordinat", pindai kolom A baris 1-15 untuk label "Koordinat" (tak peka huruf besar/kecil) dan ambil nilai pada baris yang sama.
- Parser koordinat HARUS toleran terhadap format: desimal ("-7.3456, 108.2345" atau "7.3456 S 108.2345 E"), derajat-menit-detik (7°20'44" LS 108°14'04" BT, termasuk variasi simbol dan LS/BT/S/E/N/W), dan pemisah koma/titik koma/spasi/garis miring. Urutan lat/lon dideteksi dari hemisfer huruf atau, jika tidak ada, dari rentang nilai (Indonesia: lintang -11..6, bujur 95..141). Jika UTM/format asing, jangan menebak: tandai "tidak terbaca" dan minta saya memberi contoh.
- Validasi hasil: dalam rentang bumi, dan peringatan jika di luar wilayah Indonesia atau jika lat/lon kemungkinan tertukar. Koordinat yang gagal dibaca tidak boleh membuat proses error: pos tetap dianalisis, lalu tampilkan peringatan jelas "Koordinat pos X tidak terbaca" dan lewati dari peta/jarak.
- Tampilkan tabel koordinat hasil baca di UI (pos, teks asli, lat, lon, status) sebelum proses dimulai, dan izinkan koreksi manual per pos (input lat/lon) untuk pos yang gagal terbaca.

b. Perhitungan jarak:
- Hitung jarak antar semua pasangan pos dengan rumus Haversine (R = 6371,0088 km) atau geodesik WGS84 (pyproj/geopy bila tersedia, fallback Haversine). Sebutkan metode di laporan.
- Hasilkan matriks jarak (km, 2 desimal) dan daftar pasangan terurut. Khusus: jarak Pos Utama ke tiap Pos Pembanding, serta pos pembanding terdekat dan terjauh.
- Hubungkan dengan analisis yang ada: pada tabel pembanding (korelasi Spearman, kurva massa ganda), tampilkan kolom jarak ke pos utama. Tambahkan grafik kecil jarak vs korelasi (scatter) jika pasangan cukup (>= 3), dengan keterangan bahwa itu indikatif.

c. Visualisasi (matplotlib, offline):
- peta_posisi_pos.png: sebaran pos dalam sumbu bujur-lintang dengan proporsi aspek benar (cos(lintang) tengah), Pos Utama berwarna kuning/emas bertanda berbeda, pembanding biru, label nama pos, garis tipis dari Pos Utama ke tiap pembanding dengan label jarak (km), skala batang, dan panah utara. Tanpa peta dasar online; latar polos bergrid.
- matriks_jarak.png: heatmap matriks jarak dengan angka di tiap sel, paduan warna kuning-biru.
- Jika hanya 1-2 pos berkoordinat valid, buat versi sederhana atau lewati dengan pesan jelas.

d. Masukkan ke PDF: tambah bab "Lokasi & Jarak Antar Pos" berisi tabel koordinat (nama, lintang, bujur), tabel jarak Pos Utama-pembanding, peta, dan heatmap matriks jarak. Masukkan juga sheet baru "Koordinat & Jarak" di Excel hasil. Jangan ada simbol mentah markdown/LaTeX di PDF (aturan sanitasi lama tetap berlaku).

3. EKSPOR KE PPT (PPTX) SIAP PRESENTASI
- Buat file presentasi\<nama_proses>.pptx secara otomatis di akhir proses analisis (opsi centang "Buat PPT" default aktif; tombol "Buat PPT dari hasil ini" juga tersedia di halaman Riwayat untuk proses yang sudah selesai).
- Sumber data: gunakan objek hasil analisis dan file PNG/tabel yang sudah ada (bukan mengurai ulang teks PDF), sehingga angka PPT PERSIS sama dengan PDF. Jika proses lama hanya punya PDF dan PNG, bangun dari PNG, metadata, dan Excel hasil, lalu tulis keterbatasannya.
- Gunakan python-pptx (offline), layout 16:9, tema kuning-biru (biru tua #1E3A8A untuk judul/latar bagian, kuning #FACC15 untuk aksen, font Calibri/Inter bila terpasang), konsisten di semua slide, nomor slide, dan footer berisi nama proses + tanggal.
- Struktur slide:
  1. Judul: nama proses, wilayah/DAS, instansi, pos utama, periode data, tanggal.
  2. Ringkasan eksekutif: skor mutu data (0-100), kategori (Layak / Layak dengan Koreksi / Tidak Layak), 3-5 temuan utama.
  3. Daftar pos & periode data (tabel): pos utama dan pembanding, kelengkapan.
  4. Lokasi pos: peta posisi pos (peta_posisi_pos.png) + tabel jarak ringkas (Pos Utama ke pembanding).
  5. Matriks jarak (heatmap) + catatan terdekat/terjauh.
  6. Kelengkapan & kualitas data: heatmap, rekap kelengkapan tahunan.
  7. Satu slide per grafik: SEMUA PNG di folder grafik\ disertakan, masing-masing dengan judul jelas dan 1-2 kalimat interpretasi otomatis (berbasis angka nyata hasil analisis, bukan template kosong): boxplot bulanan, deret bulanan, heatmap pos utama, HHMT time series, klimatologi bulanan, massa ganda & rasio, matriks korelasi, overlay tahunan, RAPS, scatter regresi, serta grafik lain yang ada. Gambar dipasang proporsional, tidak terpotong, tidak melebihi area slide.
  8. Tabel penting (HHMT berwarna, rekap uji, skor): pecah ke beberapa slide jika panjang; tabel tidak boleh keluar slide dan font minimal 11 pt.
  9. Uji statistik: konsistensi (DMC/Chow/RAPS), tren (Mann-Kendall, Sen), homogenitas 6 uji, independensi serial, masing-masing ringkas.
  10. Kesimpulan & rekomendasi (dari narasi otomatis yang sama dengan PDF).
  11. Lampiran: daftar file hasil dan metodologi singkat (rumus utama, ambang batas).
- Tiap slide punya speaker notes berisi penjelasan lebih rinci agar presenter terbantu.
- Slide yang datanya tidak tersedia (mis. koordinat tidak terbaca) dilewati otomatis dan dicatat di metadata dan log, bukan slide kosong.
- Hindari teks menumpuk: maksimal sekitar 6 butir per slide, kalimat singkat.
- Setelah dibuat, render ulang ke gambar (LibreOffice headless jika tersedia) untuk memeriksa teks/gambar tidak keluar batas. Jika LibreOffice tidak ada, lakukan pemeriksaan geometri lewat kode (semua shape berada di dalam batas slide) dan laporkan bahwa pemeriksaan visual tidak dilakukan.

4. PROGRESS & UI
- Tambahkan tahap baru pada timeline "Proses Berjalan" (SSE): "Membaca koordinat pos", "Menghitung jarak antar pos", "Membuat peta & matriks jarak", "Menyusun PDF", "Menyusun PPT". Tahap lama tidak berubah urutannya.
- State Selesai: tombol "Buka Folder Hasil", "Unduh PDF", "Unduh PPT", "Jalankan Lagi", dan daftar file ringkas.
- Error ramah: file PPT/PDF terbuka di aplikasi lain ("tutup file lalu coba lagi"), nama proses tidak valid, koordinat tidak terbaca (peringatan, bukan kegagalan).
- Batalkan tetap membersihkan folder proses yang setengah jadi (hanya yang dibuat proses ini).
- CLI lama (jika ada) tetap berfungsi dan ikut meminta nama proses.

5. VALIDASI (LAPORKAN HASILNYA)
- Regresi: jalankan analisis pada data contoh, bandingkan angka/tabel/PDF dengan versi sebelum perubahan (selain bab baru), harus identik.
- Parser koordinat: uji dengan format desimal, DMS (LS/BT), format campuran, sel kosong, dan teks tidak terbaca. Tampilkan tabel hasilnya.
- Jarak: verifikasi 2-3 pasangan pos dengan perhitungan independen (mis. geopy/pyproj atau perhitungan manual) dengan selisih < 0,1 km.
- PPT: jumlah slide, cek bahwa SEMUA PNG di folder grafik\ muncul, tidak ada objek di luar slide, buka-ulang file dengan python-pptx tanpa error.
- Folder proses: uji nama ilegal, nama ganda (versi baru dan timpa), pembatalan, proses lama format lama tampil di Riwayat.
- Uji tanpa internet.
- Laporkan waktu proses, ukuran PDF dan PPT, dan daftar file yang diubah. Perbarui README.