STATUS PENGERJAAN:
- [x] TAHAP 0: ANALISIS — SELESAI (desain Stitch diunduh ke `design/`, kedua proyek dipetakan)
- [x] TAHAP 1: BACKEND [SELESAI] — SELESAI (FastAPI + Uvicorn 127.0.0.1, job manager + SSE + pembatalan, pembungkus murni SPI & Hujan, keamanan path traversal)
- [x] TAHAP 2: FRONTEND [SELESAI] — SELESAI (4 halaman Stitch di app/web/, semua aset Tailwind/Inter/Material Symbols/logo lokal, SSE Proses Berjalan & auto-restore saat refresh)
- [x] TAHAP 3: PELUNCUR & DOKUMEN [SELESAI] — SELESAI (run_app.bat, requirements.txt gabungan tanpa konflik, README.md diperbarui)
- [x] TAHAP 4: VALIDASI — SELESAI (Regresi SPI M1 & M2, Regresi Hujan, Uji Pembatalan/Konflik/Lock/Offline/Refresh)

PERAN
Kamu adalah Senior Full-Stack Developer (Python + frontend) yang ahli membungkus skrip Python menjadi aplikasi web lokal. Gabungkan dua proyek otomasi saya menjadi SATU aplikasi web yang berjalan lokal (tanpa hosting, tanpa login) dengan tampilan dari desain Stitch.

SUMBER DESAIN (STITCH)
Project: "Hidro Toolkit Dashboard", ID 11212791024340287128. Layar:
1. Beranda - Hidro Toolkit: a61e442c6d914c77adc9548a41152c84
2. Analisis SPI / SSI - Hidro Toolkit: 892d04ea781847efbf7c5cb104aeb1ce
3. Riwayat & Hasil - Hidro Toolkit: 11b683d1050340d4b28ee08b5c864b70
4. Analisis Data Curah Hujan - Hidro Toolkit: 59aae26145424732b4e25f51c872e4e8
- Ambil gambar dan kode tiap layar lewat tool Stitch (get_screen atau sejenisnya), lalu unduh URL hosting-nya dengan `curl -L` ke folder "design/" (simpan .html dan .png per layar).
- Jika tool Stitch tidak tersedia, JANGAN mengarang desain: berhenti dan minta saya mengekspor HTML dari Stitch ke "design/".
- Gambar (.png) dipakai sebagai acuan visual. Pada akhir pekerjaan, bandingkan hasil akhir dengan gambar itu dan laporkan perbedaannya.

SUMBER KODE
- Proyek A (SPI/SSI): D:\6. Projek automation BHLK (folder code/, dataset/, templete/, data SOS/). Ini juga folder tujuan akhir.
- Proyek B (analisis hujan/laporan): D:\2. magang\Citanduy (proyek_hujan/, code/gabungData.py, code/cekDataKosong.py, dll).
- SALIN (bukan pindah) kode yang diperlukan dari Proyek B ke D:\6. Projek automation BHLK. Jangan menghapus atau mengubah apa pun di D:\2. magang\Citanduy. Jangan menyalin data mentah besar, file hasil lama, atau cache.
- Hormati nama file dan folder yang sudah ada di Proyek A. Hindari bentrok nama (dua-duanya punya "dataset/" dan "code/"): data SPI tetap di "dataset/", data hujan ke "dataset_hujan/", dan kode hujan ke paket sendiri. Semua path ada di SATU file konfigurasi (config), tidak hardcode di banyak tempat.

STRUKTUR TARGET (usulan, boleh disesuaikan dengan alasan)
D:\6. Projek automation BHLK\
  app\
    server.py          (FastAPI, hanya bind 127.0.0.1)
    jobs.py            (manajer job, antrean, pembatalan, progress)
    api_spi.py, api_hujan.py, api_files.py
    web\               (HTML/CSS/JS hasil desain, semua aset LOKAL)
  code\                (kode SPI yang sudah ada)
  hujan\               (kode Proyek B yang disalin: modul src/, config.py, dst.)
  design\              (hasil unduhan Stitch)
  dataset\  dataset_hujan\  templete\  data SOS\  hasil\
  requirements.txt, run_app.bat, README.md

TAHAP 0: ANALISIS (WAJIB SEBELUM MENULIS KODE) [SELESAI]
1. Unduh desain Stitch dan rangkum: komponen tiap layar, elemen interaktif, aset eksternal yang dipakai (CDN Tailwind, Google Fonts, ikon).
2. Baca kedua proyek. Petakan: titik masuk, fungsi yang bisa dipanggil sebagai library, bagian yang masih memakai input() / print() / tqdm, dan lokasi output.
3. Tampilkan ringkasan, daftar file yang akan disalin, dan asumsimu. Tanyakan hal yang ambigu, lalu tunggu persetujuan saya sebelum Tahap 1.

TAHAP 1: BACKEND [SELESAI]
- FastAPI + Uvicorn, hanya 127.0.0.1 (bukan 0.0.0.0).
- JANGAN mengubah logika perhitungan di kedua proyek. Yang boleh dirombak hanya lapisan antarmuka: pisahkan fungsi inti dari CLI (input/print) menjadi fungsi murni yang menerima parameter dan callback progress `on_progress(persen, tahap, pesan)`. CLI lama harus tetap berfungsi.
- Job dijalankan di proses/thread terpisah agar UI tidak membeku. Hanya satu job aktif dalam satu waktu (tolak atau antrekan job kedua dengan pesan jelas). Tombol "Batalkan" benar-benar menghentikan job dan membersihkan file setengah jadi.
- Progress real-time lewat Server-Sent Events (SSE): event berisi persen, nama tahap, status tiap tahap (selesai / berjalan / menunggu), baris log berstempel waktu, dan waktu berjalan. Jika koneksi putus lalu tersambung lagi, UI harus bisa melanjutkan job yang sedang berjalan.
- Endpoint minimal:
  * SPI: daftar dataset (nomor, nama, ukuran, tanggal), jalankan (file, metode 1/2, nama output, opsi sheet pendukung), progress, batalkan.
  * Hujan: daftar folder data, daftar pos dari file, jalankan salah satu dari 4 mode (Olah & Gabung, Cek Data Kosong, Analisis Kualitas 10 Tahap, Seluruh Alur) dengan parameter (folder, nama DAS, instansi opsional, pos utama, minimal 2 pos pembanding, mode periode: semua / 10 tahun terbaik / tanggal kustom).
  * Riwayat: daftar file di "data SOS" dan "hasil" (nama, tipe, ukuran, tanggal), unduh, hapus (dengan konfirmasi), buka folder (os.startfile di Windows).
- Validasi input di server (nama file ilegal, pos pembanding kurang dari 2, tanggal tidak valid). Pesan error berbahasa Indonesia yang ramah, misalnya "File sedang dibuka di Excel, tutup lalu coba lagi".
- Keamanan lokal: cegah path traversal pada endpoint unduh, hapus, dan buka. Hanya file di dalam folder output yang diizinkan.

TAHAP 2: FRONTEND [SELESAI]
- Ubah HTML Stitch menjadi halaman yang berfungsi dan IKUTI desain: warna, font, jarak, komponen. Jangan mendesain ulang.
- Semua aset (CSS, font, ikon, JS) disimpan LOKAL di app/web/ supaya jalan tanpa internet. Jangan mengandalkan CDN.
- Ganti data contoh/dummy di desain dengan data nyata dari API. Layar yang dihubungkan: Beranda (aktivitas terakhir dari riwayat nyata), Analisis SPI/SSI (wizard 4 langkah), Analisis Data Curah Hujan (4 tab), Riwayat & Hasil (tabel dengan pencarian dan filter).
- Tampilan "Proses Berjalan": progress bar, timeline tahap, log langsung (auto-scroll, kombinasi kuning-biru seperti desain), tombol Batalkan dan Sembunyikan log, state Selesai (tombol Buka Folder Hasil / Unduh / Jalankan Lagi) dan state Error (tombol Coba Lagi). Semuanya digerakkan oleh event SSE nyata, bukan animasi palsu.
- Jika proses sedang berjalan lalu halaman di-refresh, tampilan proses harus kembali muncul.

TAHAP 3: PELUNCUR & DOKUMEN [SELESAI]
- run_app.bat: membuat/mengaktifkan venv, menginstal requirements.txt jika perlu, menjalankan server, dan otomatis membuka browser ke http://127.0.0.1:<port>.
- requirements.txt gabungan dari kedua proyek (tanpa versi yang bentrok) plus fastapi dan uvicorn. Jika ada paket yang bentrok, laporkan.
- README: cara menjalankan, struktur folder, lokasi hasil ("data SOS" untuk SPI, "hasil" untuk laporan hujan), cara menambah dataset.

TAHAP 4: VALIDASI (LAPORKAN HASILNYA) [SELESAI]
1. Regresi SPI: jalankan Metode 1 dan Metode 2 lewat web pada data contoh, lalu bandingkan dengan hasil CLI lama (selisih maksimum <= 1e-6).
2. Regresi hujan: jalankan analisis lewat web pada data contoh dari Proyek B, bandingkan angka, tabel, dan file hasil (Excel/PDF/PNG) dengan hasil skrip aslinya.
3. Uji pembatalan, error file terkunci, input tidak valid, refresh saat proses berjalan, dan dua job bersamaan.
4. Uji tanpa internet (cabut koneksi atau blokir CDN) untuk memastikan tidak ada aset eksternal.
5. Jelaskan kode apa yang disalin dari Proyek B (daftar file) dan konfirmasi D:\2. magang\Citanduy tidak berubah.

ATURAN KERJA
- Urutan: Tahap 0 -> tunggu persetujuan saya -> Tahap 1-3 -> Tahap 4 -> laporan akhir singkat (apa yang jadi, hasil validasi, keterbatasan).
- Jangan menebak diam-diam. Tulis asumsi, lalu tanyakan.
- Kode modular dengan komentar bahasa Indonesia.