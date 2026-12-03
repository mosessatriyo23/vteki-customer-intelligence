# Paket handoff data sintetis untuk James

Scope disetujui pengguna: menyiapkan paket terverifikasi, bukan mengimpor ke produksi.

1. Inspeksi fixture K-12 dan jalur CLI profile/segmentation/persistence yang tersedia. Jangan mengubah fixture atau ground truth.
2. Pilih paket terkecil yang aman: utamakan fixture existing beserta manifest/checksum dan instruksi teruji, tanpa membuat loader produksi baru.
3. Jalankan validasi offline dan bangun output di direktori sementara; catat jumlah aktual dan batas identity/approval. Tidak menyatakan pemetaan APPROVED tanpa otorisasi.
4. Dokumentasikan langkah James berdasarkan signature aktual dan hasil yang sudah diuji; pisahkan persistensi/deployment yang belum dijalankan.
5. Review independen, tes relevan dan quality gate, PR hanya setelah bukti diperiksa.

Risiko: snapshot development bukan serving approval; fixture sumber tidak sama dengan ground truth pelanggan; CLI offline tidak membuktikan persistensi PostgreSQL atau integrasi UI. Tidak ada kredensial/ID pelanggan nyata dalam laporan.
