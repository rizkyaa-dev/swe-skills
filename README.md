# SWE Skills

Kumpulan panduan kerja untuk asisten AI saat membantu mengembangkan dan merawat perangkat lunak.

> **PERINGATAN — NO WARRANTY:** Seluruh skill disediakan apa adanya, tanpa garansi. Penggunaan dan akibatnya menjadi tanggung jawab pengguna. Batas tanggung jawab pemilik repo berlaku sejauh yang diizinkan hukum. Baca [ini](#tanpa-garansi-dan-batas-tanggung-jawab).

Setiap **skill** berisi petunjuk untuk jenis pekerjaan tertentu. Ada skill untuk memahami proyek, memperbaiki bug, membuat API, memeriksa keamanan, sampai menilai kesiapan rilis. Tujuannya membantu asisten bekerja dengan arah yang jelas dan menunjukkan bukti hasilnya.

Pilih sesuai kebutuhan. Untuk pekerjaan sederhana, satu skill bisa cukup.

## Bingung mulai dari mana?

| Kebutuhanmu | Skill yang cocok |
|---|---|
| Punya ide fitur, tetapi aturannya belum jelas | [requirements-design](requirements-design/SKILL.md) |
| Baru membuka proyek dan belum tahu cara kerjanya | [architecture-discovery](architecture-discovery/SKILL.md) |
| Ingin membuat atau mengubah API dan layanan di belakang aplikasi | [backend-api-implementation](backend-api-implementation/SKILL.md) |
| Ada bug, crash, atau fitur lama yang rusak | [bugfix-diagnosis](bugfix-diagnosis/SKILL.md) |
| Upaya perbaikan bug belum berhasil dan perlu investigasi lebih dalam | [bug-investigation](bug-investigation/SKILL.md) |
| Ingin memperkuat tes otomatis | [test-hardening](test-hardening/SKILL.md) |
| Perlu mengubah tabel, kolom, atau memindahkan data | [database-migration](database-migration/SKILL.md) |
| Ingin menaikkan versi paket atau library | [dependency-upgrade](dependency-upgrade/SKILL.md) |
| Aplikasi lambat, boros memori, atau sulit dipantau | [performance-observability](performance-observability/SKILL.md) |
| Ingin memeriksa celah keamanan | [security-review](security-review/SKILL.md) |
| Perlu meninjau pengelolaan data pribadi | [data-privacy-compliance](data-privacy-compliance/SKILL.md) |
| Aplikasi yang sedang dipakai pengguna mengalami gangguan mendesak | [incident-hotfix](incident-hotfix/SKILL.md) |
| Ingin menilai apakah suatu versi sudah siap dirilis | [release-readiness](release-readiness/SKILL.md) |
| Perlu mengoperasikan aplikasi desktop Windows | [computer-use-mk3](computer-use-mk3/SKILL.md) |

## Cara menggunakan

1. clone ke folder skill harness. atau minta ai "pasangin https://github.com/rizkyaa-dev/swe-skills.git ke skill ku"
2. Pastikan asisten AI bisa membaca skill dan bahan proyek yang diperlukan. Jika aplikasi AI-mu mendukung pemasangan skill, ikuti cara pemasangan aplikasi tersebut.
3. Sebutkan nama skill, tujuan pekerjaan, dan batasannya dalam permintaanmu.
4. Berikan konteks yang kamu punya, seperti langkah munculnya masalah, pesan error, atau contoh hasil yang diharapkan. Jangan sertakan password, token, atau data pribadi yang tidak diperlukan.

Contoh permintaan:

> Gunakan bugfix-diagnosis untuk memperbaiki crash saat membuka halaman profil. Crash terjadi setelah login dengan akun baru. Cari penyebabnya, perbaiki, lalu jelaskan pemeriksaan yang sudah dijalankan.

atau

> /bugfix-diagnosis perbaiki crash saat membuka halaman profil. Crash terjadi setelah login dengan akun baru. Cari penyebabnya, perbaiki, lalu jelaskan pemeriksaan yang sudah dijalankan.

atau

> @bugfix-diagnosis perbaiki crash saat membuka halaman profil. Crash terjadi setelah login dengan akun baru. Cari penyebabnya, perbaiki, lalu jelaskan pemeriksaan yang sudah dijalankan.


Jika hanya ingin analisis, tulis batasannya dengan jelas, misalnya **"analisis saja, jangan ubah file"**. Untuk bug membandel yang sudah gagal diperbaiki, gunakan `bug-investigation` seperti dijelaskan di bawah.

## Penjelasan setiap skill

### requirements-design — memperjelas kebutuhan

Membantu mengubah ide atau permintaan yang masih kabur menjadi kebutuhan yang bisa dikerjakan dan diperiksa. Misalnya: siapa yang boleh memakai fitur, data apa yang diperlukan, apa yang terjadi saat input salah, dan seperti apa hasil yang dianggap selesai.

**Enak dipakai saat:** kamu tahu tujuan akhirnya, tetapi detail perilaku atau batas pekerjaannya belum jelas.

Hasilnya berupa spesifikasi dan brief implementasi yang bisa digunakan tanpa skill pendamping tertentu. Jika permintaanmu hanya spesifikasi, pekerjaan berhenti pada spesifikasi. Jika implementasi juga sudah diminta, pekerjaan dapat dilanjutkan setelah kebutuhan cukup jelas.

> Gunakan requirements-design untuk menyusun kebutuhan fitur undangan anggota tim. Tentukan hak akses, masa berlaku undangan, kondisi gagal, dan cara memeriksa hasilnya. Spesifikasi saja dulu.

### architecture-discovery — memahami isi proyek

Membantu mencari bagian awal aplikasi, hubungan antarmodul, aliran data, penyimpanan, dan cara menjalankan pemeriksaan proyek. Penjelasan harus didukung oleh file dan kode yang ditemukan.

**Enak dipakai saat:** baru menerima proyek, ingin memahami modul yang belum dikenal, atau perlu mengetahui bagian mana yang akan terdampak perubahan.

Fokusnya pemetaan dan pemahaman. Panduan ini masih memiliki instruksi khusus Google Antigravity dan Codebase Memory; lihat catatan kompatibilitas sebelum memakai harness lain.

> Gunakan architecture-discovery untuk menjelaskan alur login proyek ini, mulai dari permintaan masuk sampai pemeriksaan akun. Sertakan lokasi kode yang mendukung penjelasanmu.

### backend-api-implementation — membuat bagian belakang aplikasi

Membantu membangun API, yaitu jalur komunikasi yang dipakai aplikasi untuk meminta atau menyimpan data. Skill ini memperhatikan validasi input, hak akses, penyimpanan data, dan respons saat terjadi kegagalan.

**Enak dipakai saat:** menambah endpoint, mengubah layanan backend, atau membuat aturan pemrosesan data.

> Gunakan backend-api-implementation untuk menambahkan API pembuatan produk. Periksa input, batasi siapa yang boleh mengaksesnya, dan uji respons berhasil maupun gagal sesuai pola proyek.

### bugfix-diagnosis — mencari penyebab dan memperbaiki bug

Membantu menelusuri penyebab masalah, menerapkan perbaikan yang terarah, dan memeriksa apakah masalah benar-benar teratasi. Perubahan dijaga agar tetap berkaitan dengan penyebab dan perlindungan terhadap bug yang sama.

**Enak dipakai saat:** aplikasi crash, hasil perhitungan salah, fitur lama rusak setelah perubahan, atau tes yang seharusnya stabil kadang gagal.

> Gunakan bugfix-diagnosis untuk memperbaiki daftar belanja yang terduplikasi setelah tombol simpan ditekan dua kali. Periksa penyebabnya dan uji agar kasus yang sama tidak terulang.

### bug-investigation — mendalami bug yang membandel

Digunakan setelah upaya `bugfix-diagnosis` belum berhasil. Skill ini memperdalam penyelidikan melalui bukti, aliran data, riwayat percobaan, dan perbandingan beberapa kemungkinan penyebab.

**Enak dipakai saat:** bug terus kembali, hanya muncul sesekali, atau beberapa percobaan perbaikan belum menjelaskan penyebabnya.

Skill ini khusus analisis dan tidak menerapkan patch. Hasilnya berupa penjelasan penyebab yang didukung bukti, tingkat kepastian, atau pemeriksaan berikutnya yang paling membantu. Temuannya dapat dibawa kembali ke `bugfix-diagnosis` untuk perbaikan yang diotorisasi.

> Perbaikan sebelumnya belum menyelesaikan bug logout acak. Gunakan bug-investigation untuk meninjau bukti dan percobaan sebelumnya. Analisis saja, jangan ubah kode.

### test-hardening — memperkuat tes otomatis

Membantu membuat tes yang memeriksa perilaku penting, termasuk input kosong, batas nilai, kegagalan, dan hubungan antarbagian aplikasi. Tes diupayakan stabil dan tidak bergantung pada urutan atau jeda waktu sembarangan.

**Enak dipakai saat:** tes sering tidak konsisten, bug penting lolos dari pengujian, atau tes hanya mencakup kondisi berhasil.

> Gunakan test-hardening untuk memperkuat tes proses impor data. Cakup file kosong, baris tidak valid, kegagalan penyimpanan, dan hasil impor yang berhasil.

### database-migration — mengubah struktur dan isi database

Membantu merencanakan perubahan tabel, kolom, indeks, dan perpindahan data. Perubahan juga perlu mempertimbangkan data lama, versi aplikasi yang masih berjalan, dan cara pemulihan ketika proses gagal.

**Enak dipakai saat:** menambah kolom, mengubah hubungan data, membuat indeks, atau mengisi data lama dalam jumlah besar. Pengisian ulang data lama ini biasa disebut *backfill*.

> Gunakan database-migration untuk menambahkan status arsip pada dokumen lama. Siapkan perubahan skema, pengisian data, pemeriksaan kompatibilitas, dan rencana pemulihannya.

### dependency-upgrade — menaikkan versi paket atau library

Membantu memperbarui komponen yang digunakan proyek sambil memeriksa perubahan cara pakai, kecocokan versi, dan hasil pengujiannya. Skill ini juga memperhatikan instalasi yang gagal sebagian atau pekerjaan yang terputus.

**Enak dipakai saat:** perlu menaikkan versi library, memperbaiki masalah kompatibilitas, atau memakai versi yang menangani temuan keamanan.

Ada helper checkpoint untuk mencatat keadaan pekerjaan dan bukti pemeriksaan. Kebutuhan Python serta cara pencatatan saat helper tidak tersedia dijelaskan pada bagian kompatibilitas.

> Gunakan dependency-upgrade untuk memperbarui library HTTP ke versi yang diminta. Periksa perubahan API, sesuaikan pemakaian yang terdampak, dan bandingkan hasil tes sebelum serta sesudah perubahan.

### performance-observability — mengukur dan memperbaiki kinerja

Membantu mencari bagian yang membuat aplikasi lambat atau boros sumber daya melalui pengukuran. Skill ini juga membantu menambahkan log, metrik, dan jejak permintaan agar perilaku aplikasi lebih mudah diamati.

**Enak dipakai saat:** halaman lambat, penggunaan memori terus naik, permintaan database terlalu banyak, animasi tersendat, atau informasi pemantauan belum cukup.

Hasil perbaikan harus dibedakan dari dugaan: angka peningkatan perlu pengukuran yang sebanding, dan pemeriksaan yang belum dilakukan harus disebutkan.

> Gunakan performance-observability untuk mencari penyebab halaman katalog lambat. Ukur kondisi awal, cari hambatan utamanya, lalu bandingkan hasil setelah perbaikan yang diperlukan.

### security-review — memeriksa keamanan

Membantu menelusuri apakah input, hak akses, konfigurasi, atau komponen aplikasi dapat menimbulkan masalah keamanan. Dugaan awal harus diperiksa sebelum dilaporkan sebagai temuan yang terbukti.

**Enak dipakai saat:** meninjau perubahan sensitif, API baru, pengaturan akses, pengolahan file, atau keamanan bagian aplikasi tertentu.

Hasil review menjelaskan temuan, bukti, dampak, dan bagian yang belum diperiksa. Kesimpulannya berlaku pada cakupan yang ditinjau.

> Gunakan security-review untuk memeriksa fitur unduh dokumen. Pastikan pengguna tidak bisa membaca dokumen milik pengguna lain. Laporkan temuan dan buktinya; jangan ubah kode dulu.

### data-privacy-compliance — menjaga pengelolaan data pribadi

Membantu memeriksa data pribadi apa yang dikumpulkan, siapa yang dapat membacanya, ke mana data dikirim, berapa lama disimpan, serta bagaimana diperbarui atau dihapus. Contohnya nama, email, nomor telepon, dan data sensitif lainnya.

**Enak dipakai saat:** membuat fitur ekspor atau penghapusan akun, memeriksa kebocoran data di log, mengatur persetujuan penggunaan data, atau mengirim data ke layanan pihak ketiga.

Hasilnya berupa penilaian dan kontrol teknis. Klaim kepatuhan terhadap aturan tertentu tetap membutuhkan verifikasi sesuai konteksnya.

> Gunakan data-privacy-compliance untuk meninjau penghapusan akun. Petakan data pribadi di database, cache, file, dan layanan pihak ketiga. Jelaskan data mana yang dapat dihapus serta keputusan retensi yang masih diperlukan.

### incident-hotfix — menangani gangguan mendesak

Membantu memulihkan layanan yang sedang bermasalah dengan tindakan yang terarah, pemeriksaan sesuai waktu yang tersedia, dan rencana pemulihan jika tindakan tersebut menimbulkan masalah baru.

**Enak dipakai saat:** aplikasi yang sedang digunakan mengalami gangguan serius, seperti banyak permintaan gagal atau fungsi utama tidak tersedia.

Fokus awalnya pemulihan layanan. Perbaikan permanen dan tindak lanjut tetap dicatat. Deployment atau perubahan pada sistem aktif mengikuti izin yang benar-benar diberikan.

> Gunakan incident-hotfix untuk menyiapkan penanganan gangguan login. Utamakan pemulihan fungsi utama, pertahankan bukti error, dan siapkan langkah pembatalan perubahan. Jangan deploy sebelum diotorisasi.

### release-readiness — memeriksa kesiapan rilis

Membantu menilai apakah versi aplikasi tertentu sudah memenuhi syarat untuk dirilis. Bukti pemeriksaan dihubungkan dengan versi, hasil build, lingkungan tujuan, dan kebijakan proyek yang dinilai.

**Enak dipakai saat:** hendak menerbitkan paket, membagikan aplikasi desktop, atau memasang versi layanan baru.

Hasilnya adalah **GO** jika syarat wajib yang dinilai terpenuhi atau memiliki pengecualian yang sah, atau **NO-GO** jika masih ada penghambat. Keputusan tersebut merupakan penilaian kesiapan; pelaksanaan rilis tetap memerlukan otorisasi yang sesuai.

> Gunakan release-readiness untuk menilai versi yang akan dirilis. Periksa bukti CI, kompatibilitas, keamanan, pemantauan, dan recovery yang berlaku. Berikan GO atau NO-GO beserta alasannya. Jangan jalankan deployment.

### computer-use-mk3 — mengoperasikan aplikasi Windows

Membantu membuka dan mengoperasikan aplikasi desktop Windows melalui pencarian aplikasi, pemeriksaan identitas jendela, input mouse/keyboard, screenshot, dan rekaman singkat.

**Enak dipakai saat:** pekerjaan perlu dilakukan melalui tampilan aplikasi desktop, termasuk langkah berulang yang hasilnya dapat diperiksa.

Skill ini membutuhkan Windows dan lingkungan Python yang sesuai. Hasil tindakan perlu diamati; keberhasilan mengirim klik atau mengetik saja belum membuktikan aplikasi mencapai hasil yang diinginkan.

> Gunakan computer-use-mk3 untuk membuka Kalkulator di Windows, memasukkan perhitungan, dan memeriksa hasil yang tampil.

## Beberapa skill terlihat mirip. Pilih yang mana?

| Perbandingan | Pembeda utamanya |
|---|---|
| `requirements-design` dan `architecture-discovery` | Yang pertama memperjelas apa yang perlu dibuat. Yang kedua memetakan cara proyek yang ada bekerja. |
| `bugfix-diagnosis` dan `bug-investigation` | Yang pertama mencari penyebab sekaligus memperbaiki. Yang kedua menjadi investigasi analisis-saja setelah upaya perbaikan belum berhasil. |
| `bugfix-diagnosis` dan `incident-hotfix` | Bugfix mengejar perbaikan penyebab. Hotfix mengutamakan pemulihan layanan saat gangguan mendesak. |
| `security-review` dan `data-privacy-compliance` | Security memeriksa kelemahan perlindungan sistem. Privacy berfokus pada penggunaan dan siklus hidup data pribadi. Keduanya dapat saling melengkapi. |
| `test-hardening` dan `release-readiness` | Test hardening memperkuat pengujian. Release readiness menilai bukti dan syarat rilis secara keseluruhan. |

Contoh perpindahan yang masuk akal: mulai dengan `bugfix-diagnosis`; jika perbaikan belum berhasil, dalami melalui `bug-investigation`; setelah penyebab cukup jelas, lanjutkan perbaikan yang diotorisasi. Urutan penggunaan menyesuaikan kebutuhan pekerjaan.

## Kompatibilitas dan kebutuhan alat

- **Aplikasi AI/harness:** cara memuat skill mengikuti aplikasi yang digunakan. Pastikan asisten dapat membaca `SKILL.md` dan mengakses alat proyek yang diperlukan. README ini tidak menjanjikan bahwa setiap tool tersedia pada semua aplikasi AI.
- **architecture-discovery:** masih memuat instruksi khusus Google Antigravity dan integrasi Codebase Memory. Pemanggilan tool, lokasi konfigurasi, dan format tautan perlu disesuaikan jika lingkungannya berbeda.
- **computer-use-mk3:** ditujukan untuk desktop Windows dan menggunakan script Python. Lihat [panduan utamanya](computer-use-mk3/SKILL.md) untuk alur penggunaan dan referensi persiapan. Sesuaikan contoh lokasi instalasi dengan lokasi skill sebenarnya.
- **dependency-upgrade:** helper checkpoint membutuhkan Python 3.12 atau lebih baru. Jika helper tidak tersedia, panduan menyediakan pencatatan manual dengan batasan yang harus disebutkan. Detailnya ada di [execution-and-recovery.md](dependency-upgrade/references/execution-and-recovery.md).
- **Tool proyek:** pemeriksaan seperti build, tes, profiler, atau audit menggunakan alat yang sesuai dengan proyek. Keterbatasan akses dan pemeriksaan yang belum berjalan perlu dilaporkan dengan jelas.

## Isi folder skill

Setiap folder skill memiliki `SKILL.md` sebagai panduan utama. Beberapa juga mempunyai:

- `references/`: penjelasan tambahan yang dibaca sesuai kebutuhan.
- `scripts/`: alat bantu untuk pekerjaan tertentu.

Asisten tetap mengikuti tujuan, batasan, dan izin pengguna. Penggunaan skill tidak dengan sendirinya mengizinkan commit, push, pengiriman pesan, atau perubahan pada sistem produksi.

## Istilah singkat

| Istilah | Arti sederhana |
|---|---|
| Repository / repo | Tempat menyimpan kode proyek beserta riwayat perubahannya. |
| API / endpoint | Jalur komunikasi aplikasi; endpoint adalah alamat untuk operasi tertentu pada API. |
| CI | Pemeriksaan otomatis proyek, misalnya membuat build dan menjalankan tes. |
| Build | Proses mengolah kode menjadi bentuk aplikasi atau paket yang dapat digunakan. |
| Deploy / deployment | Memasang suatu versi aplikasi ke lingkungan tempat aplikasi dijalankan. |
| Cache | Penyimpanan sementara untuk mempercepat pengambilan data. |
| Rollback | Mengembalikan versi atau keadaan sebelumnya ketika cara ini aman dilakukan. |
| Recovery | Pemulihan setelah masalah, melalui rollback atau cara lain yang sesuai. |
| Harness | Lingkungan aplikasi dan alat yang digunakan untuk menjalankan asisten AI. |

## Tanpa garansi dan batas tanggung jawab

Seluruh isi repository ini, termasuk skill, dokumentasi, script, contoh, dan materi pendukung, disediakan **sebagaimana adanya (AS IS)** dan **tanpa garansi apa pun**, baik tersurat maupun tersirat. Tidak ada jaminan atas akurasi, kelengkapan, keamanan, kesesuaian untuk tujuan tertentu, atau hasil penggunaannya. Materi dan keluaran asisten AI dapat mengandung kesalahan, tidak cocok dengan lingkungan pengguna, atau menimbulkan dampak yang tidak diharapkan.

**Sejauh yang diizinkan oleh hukum yang berlaku, pemilik repository, pengelola, dan kontributor tidak bertanggung jawab atas klaim, biaya, kerusakan, atau kerugian langsung maupun tidak langsung** yang timbul dari penggunaan, modifikasi, penyalahgunaan, atau ketidakmampuan menggunakan materi repository ini maupun hasil penggunaannya. Ini mencakup, antara lain, kehilangan atau kerusakan data, kebocoran informasi, masalah keamanan, gangguan layanan, kegagalan deployment, kerusakan sistem, biaya layanan pihak ketiga, kehilangan pendapatan, dan kerugian bisnis, termasuk ketika kemungkinan risiko tersebut telah diberitahukan.

Pengguna menanggung risiko penggunaan dan bertanggung jawab atas keputusan serta tindakan yang dijalankan pada sistemnya, termasuk tindakan asisten AI atau alat otomatis. Pengguna perlu meninjau hasil, melakukan pengujian yang sesuai, menyiapkan cadangan data, dan menentukan izin akses sebelum memakai materi ini pada lingkungan penting. Pemilik repository, pengelola, dan kontributor tidak menjanjikan dukungan, perbaikan, pembaruan, atau keberlanjutan pemeliharaan.

Penyangkalan ini tidak menghapus hak atau tanggung jawab yang tidak dapat dikesampingkan berdasarkan hukum yang berlaku.

README ini adalah ringkasan penggunaan. Baca `SKILL.md` masing-masing untuk instruksi rinci dan batas cakupannya.
