Kamu bekerja di proyek "Hidro Toolkit Dashboard" (FastAPI + HTML/Tailwind/JS, 100% offline di 127.0.0.1:8000, tanpa CDN, tanpa internet).  Tolong implementasikan 3 fitur berikut pada Modul 2 (Analisis Data Curah Hujan).

LANGKAH AWAL (wajib)
Baca dulu kode yang relevan sebelum mengubah apa pun: app/api_hujan.py, app/services_hujan.py, app/config.py, app/web/hujan.html (beserta JS-nya), hujan/config.py, dan modul di hujan/src/ yang menangani pembacaan koordinat, jarak Haversine, PDF, Excel, dan PPTX. Buat rencana singkat dulu (file yang diubah, pendekatan), lalu kerjakan. Jangan merusak fitur yang sudah ada dan jaga kompatibilitas dengan hasil lama di hasil/.

FITUR 1: Dataset curah hujan dikelompokkan per DAS (folder)
- Struktur baru: dataset_hujan/<NamaDAS>/<NamaPos>.xlsx (contoh: dataset_hujan/Citanduy/Ciamis.xlsx).
- Pindahkan semua file .xlsx pos yang sekarang ada di dataset_hujan/ ke dataset_hujan/Citanduy/. Lakukan migrasi sekali jalan dengan aman (jangan menghapus, jangan menimpa file bernama sama, dan laporkan hasilnya).
- Setiap subfolder di dataset_hujan/ dianggap satu DAS. Folder baru yang saya tambahkan nanti harus terdeteksi otomatis tanpa mengubah kode.
- Buat endpoint API untuk daftar DAS beserta jumlah pos di tiap DAS, dan untuk daftar pos per DAS. Endpoint yang sudah ada (pemilihan pos, Olah & Gabung Data, dll.) harus menerima parameter DAS.
- Di UI halaman Analisis Data Curah Hujan, tambahkan dropdown/filter "DAS" di bagian paling atas. Semua daftar pos (pos utama, pos pembanding, mode Olah & Gabung, Cek Data Kosong) hanya menampilkan pos dari DAS yang dipilih. Ada juga opsi "Semua DAS" bila memungkinkan, dengan label pos berformat "NamaPos (DAS)".
- Hasil gabungan dan folder proses harus tetap konsisten. Pertimbangkan hasil/gabungan/<NamaDAS>/ agar pos bernama sama di DAS berbeda tidak saling menimpa. Catat DAS yang dipakai di metadata.json.
- Fallback: file .xlsx yang masih langsung di dataset_hujan/ (tanpa subfolder) tetap terbaca, ditampilkan sebagai DAS "(tanpa DAS)".

FITUR 2: Peta Indonesia di halaman "Analisis 10 Tahap" dan "Jalankan Seluruh Alur"
- Tampilkan peta Indonesia interaktif pada kedua mode tersebut, dengan titik untuk setiap pos hujan berdasarkan koordinatnya (dari KetStat C7:K7 format DMS, atau koreksi manual yang sudah ada). Konversi DMS ke desimal dengan benar (LS/BB bernilai negatif).
- WAJIB OFFLINE: tanpa Leaflet CDN, tanpa tile online, tanpa API peta eksternal. Gunakan berkas GeoJSON/SVG batas Indonesia yang disimpan lokal di app/web/assets/ dan digambar dengan SVG atau Canvas lewat JavaScript murni (proyeksi equirectangular sederhana sudah cukup). Jika perlu membuat/menyederhanakan data batas, simpan sebagai berkas lokal yang ringan. Jelaskan sumber datanya dan pastikan lisensinya boleh dipakai.
- Peta mengikuti filter DAS: hanya titik pos dari DAS terpilih yang tampil (zoom/fit otomatis ke sebaran titik agar titik tidak menumpuk di satu pulau). Titik dari DAS lain boleh ditampilkan redup bila "Semua DAS" dipilih.
- Interaksi: hover/klik titik menampilkan nama pos, DAS, dan koordinat. Warna titik membedakan: pos utama, pos pembanding terpilih, dan pos lain. Klik titik boleh dipakai untuk memilih pos utama/pembanding, sinkron dengan kontrol pilihan yang sudah ada. Pos tanpa koordinat ditandai dalam daftar "koordinat belum tersedia" dan tidak digambar.
- Peta harus tetap responsif dan tidak memperlambat halaman.

FITUR 3: Jarak antar SEMUA pos di laporan
Saat ini laporan hanya membandingkan jarak pos utama ke tiap pos pembanding. Ubah agar menampilkan jarak antar semua pasangan pos yang dianalisis. Contoh: 1 pos utama + 4 pembanding = 5 pos, sehingga 10 pasangan.
- Pakai fungsi Haversine yang sudah ada (R = 6371,0088 km) untuk semua pasangan C(n,2).
- PDF: (a) tabel matriks jarak n x n (km, 2 desimal), (b) tabel daftar pasangan terurut dari terdekat ke terjauh, (c) gambar diagram jaringan/peta posisi relatif pos dengan garis di antara semua pos dan label jarak (km) pada setiap garis, pos utama diberi warna berbeda. Pastikan label tidak saling bertumpuk (atur offset/posisi label) dan tetap terbaca untuk 5 pos, lebih baik lagi sampai sekitar 8 pos.
- Perbaiki juga gambar peta/posisi pos (peta/peta_posisi_pos.png) agar menampilkan jarak semua pasangan, bukan hanya dari pos utama.
- Excel: tambahkan sheet baru "Matriks_Jarak_Antar_Pos" (matriks + daftar pasangan) pada hasil_analisis.xlsx, tanpa menghapus sheet yang ada.
- PPTX: tambahkan slide matriks jarak dan diagram jaringan, dengan rumus Haversine di speaker notes.
- Sheet/grafik "Jarak vs Korelasi" yang ada tetap berfungsi. Bila relevan, perluas agar mencakup semua pasangan tanpa mengubah perhitungan skor mutu data.

KETENTUAN UMUM
- Jangan mengubah rumus statistik Modul 1, skoring, atau klasifikasi. Fitur ini hanya soal pengelompokan data, tampilan peta, dan laporan jarak.
- Kode, komentar, dan teks UI dalam bahasa Indonesia sesuai gaya proyek.
- Tambahkan/perbarui tes di tests/test_modul_hujan.py: jumlah pasangan = n(n-1)/2, matriks simetris dengan diagonal 0, nilai Haversine dibandingkan dengan perhitungan independen, konversi DMS ke desimal, dan deteksi folder DAS. Jalankan seluruh tes sampai lolos.
- Perbarui README.md (struktur dataset_hujan/<DAS>/, filter DAS, peta, dan laporan jarak semua pos).
- Setelah selesai, beri ringkasan singkat: file yang diubah, hasil migrasi folder, hasil tes, dan hal yang perlu saya cek manual di browser.