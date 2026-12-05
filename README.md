# SWE Skills

Kumpulan panduan kerja untuk asisten AI saat membantu mengembangkan dan merawat perangkat lunak.

> **PERINGATAN — NO WARRANTY:** Seluruh skill disediakan apa adanya, tanpa garansi apapun. Penggunaan dan akibatnya menjadi tanggung jawab pengguna sendiri. Batas tanggung jawab pemilik repo berlaku sejauh yang diizinkan hukum. Baca [ini](#tanpa-garansi-dan-batas-tanggung-jawab).

Setiap **skill** berisi petunjuk untuk jenis pekerjaan tertentu. Ada skill untuk memahami proyek, memperbaiki bug, membuat API, memeriksa keamanan, sampai menilai kesiapan rilis. Tujuannya membantu asisten bekerja dengan arah yang jelas dan menunjukkan bukti hasilnya.

Pilih sesuai kebutuhan. Untuk pekerjaan sederhana, satu skill bisa cukup.

## Bingung mulai dari mana?

| Kebutuhanmu | Skill yang cocok |
|---|---|
| Punya ide fitur, tetapi aturannya belum jelas | [requirements-design](requirements-design/SKILL.md) |
| Baru membuka proyek dan belum tahu cara kerjanya (need adjustment) | [architecture-discovery](architecture-discovery/SKILL.md) |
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


## Developer note

early stage skill dibuat dan dikembangkan di antigravity semenjak gemini 3.8 flash rilis. skill antislop sebagai referensi awal. tujuan awal skill untuk memandu model se-plenger "gemini 3.8 flash" supaya sedikit lebih terpakai. 
seluruh skill ini saya pakai harian di antigravity dan codex. menggunakan model 6.1sol dan 4 neon atau 4 hydrogen. 
hanya gunakan bug-investigation jika AI gagal memperbaiki suatu bugs 2 kali berturut-turut.


## Tanpa garansi dan batas tanggung jawab

Seluruh isi repository ini, termasuk skill, dokumentasi, script, contoh, dan materi pendukung, disediakan **sebagaimana adanya (AS IS)** dan **tanpa garansi apa pun**, baik tersurat maupun tersirat. Tidak ada jaminan atas akurasi, kelengkapan, keamanan, kesesuaian untuk tujuan tertentu, atau hasil penggunaannya. Materi dan keluaran asisten AI dapat mengandung kesalahan, tidak cocok dengan lingkungan pengguna, atau menimbulkan dampak yang tidak diharapkan.

**Sejauh yang diizinkan oleh hukum yang berlaku, pemilik repository, pengelola, dan kontributor tidak bertanggung jawab atas klaim, biaya, kerusakan, atau kerugian langsung maupun tidak langsung** yang timbul dari penggunaan, modifikasi, penyalahgunaan, atau ketidakmampuan menggunakan materi repository ini maupun hasil penggunaannya. Ini mencakup, antara lain, kehilangan atau kerusakan data, kebocoran informasi, masalah keamanan, gangguan layanan, kegagalan deployment, kerusakan sistem, biaya layanan pihak ketiga, kehilangan pendapatan, dan kerugian bisnis, termasuk ketika kemungkinan risiko tersebut telah diberitahukan.

Pengguna menanggung risiko penggunaan dan bertanggung jawab atas keputusan serta tindakan yang dijalankan pada sistemnya, termasuk tindakan asisten AI atau alat otomatis. Pengguna perlu meninjau hasil, melakukan pengujian yang sesuai, menyiapkan cadangan data, dan menentukan izin akses sebelum memakai materi ini pada lingkungan penting. Pemilik repository, pengelola, dan kontributor tidak menjanjikan dukungan, perbaikan, pembaruan, atau keberlanjutan pemeliharaan.

Penyangkalan ini tidak menghapus hak atau tanggung jawab yang tidak dapat dikesampingkan berdasarkan hukum yang berlaku.

README ini adalah ringkasan penggunaan. Baca `SKILL.md` masing-masing untuk instruksi rinci dan batas cakupannya.
