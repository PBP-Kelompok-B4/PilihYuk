# API Rekomendasi Komunitas

Prefix: `/api/v1/recommendations/`. Flutter dan situs web memakai tabel rekomendasi dan suara yang sama.

| Metode | Path relatif | Keterangan |
|---|---|---|
| `GET` | `/` | Daftar publik. `q` mencari nama produk asal atau pengganti, `urutan` menerima `terbaru` atau `skor`, dan `page` memilih halaman. |
| `GET` | `/<id>/` | Detail publik. |
| `GET` | `/products/` | Pemilih produk. Gunakan `q` dan `page` untuk pencarian. Dengan `source_product=<id>`, hasilnya kandidat pengganti sekategori. |
| `POST` | `/` | Buat usulan dengan `source_product`, `replacement_product` (ID integer), dan `reason`. Balasan `201`. |
| `PATCH` | `/<id>/` | Pemilik menyunting `reason`. |
| `DELETE` | `/<id>/` | Pemilik menarik rekomendasi. Balasan `204`. |
| `PUT` | `/<id>/vote/` | Atur suara pengguna dengan `value`: `1` setuju, `0` netral, `-1` tidak setuju. Mengirim nilai yang sama tidak menggandakan suara. |
| `DELETE` | `/<id>/vote/` | Tarik suara pengguna. |

Daftar memakai `{results, page, num_pages}`. Detail dan perubahan selain penghapusan rekomendasi mengembalikan objek rekomendasi dengan produk asal dan pengganti, alasan, jumlah masing-masing suara, skor bersih (setuju dikurangi tidak setuju), dan status pengguna (`is_owner`, `can_vote`, `viewer_vote`). `viewer_vote: null` berarti belum memilih, berbeda dari `0` (netral).

Produk harus aktif, berbeda, dan sekategori. Satu pasangan searah hanya dapat diusulkan sekali. Pengguna tidak dapat memilih rekomendasinya sendiri. Semua permintaan tulis butuh sesi Django dan token CSRF; di Flutter gunakan `sendJson` dari `lib/api.dart`.

Jalankan `python manage.py test recommendations` untuk menguji endpoint dan alur web modul ini.

Untuk mencoba Flutter Web dengan backend lokal, jalankan Django di port `8001` dengan `PRODUCTION=False`, `SECRET_KEY` lokal, dan `FRONTEND_ORIGINS=http://localhost:8080`. Jalankan migrasi sebelum menjalankan server. Dari repo mobile, jalankan `flutter run -d chrome --web-hostname localhost --web-port 8080 --dart-define=API_BASE_URL=http://localhost:8001`. Pakai hostname `localhost` untuk kedua origin supaya browser dapat mengirim cookie sesi saat menguji operasi tulis.
