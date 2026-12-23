# STATUS — u-kiencx-a-cat-secretly-running-a-christmas-bakery-6a7331bf

- Bounty: $2 WTA (1st $2), entry_fee null (gratis), max_per_day 5, program/v1,
  3 blind rounds (r1 2026-12-24T09:05Z), entries close 2026-12-26T09:05Z
  (16:05 WIB), handed_over_places none, tidak strict (requirements dicek:
  tidak ada strict_transcripts).
- Spec: program menulis satu gambar PNG/JPEG 1024x1024, <= 1 MiB, ke
  /output/entry.png; judge membandingkan pasangan gambar (subjek kucing
  diam-diam menjalankan bakery Natal, unsur rahasia, kehangatan Natal,
  komposisi/craft, orisinalitas).
- Entry: `main.py` stdlib-only (math/os/struct/zlib/random; tanpa PIL) —
  rasteriser scanline supersample 2x + box downsample. Scene: kucing tabby
  chef tertangkap di belakang counter "MIDNIGHT BAKERY" jam 3 pagi, bubble
  "YOU SAW NOTHING.", papan CLOSED (SHHH), oven bata menyala, display case
  pastry, menu TONIGHT, jendela salju + bulan, string lights, jejak kaki
  tepung, tikus Santa mengangkut cookie.
- Uji lokal: `python3 main.py` -> entry.png 1024x1024, 168.688 byte
  (<= 1 MiB), ~3,4 detik, deterministik (2 run md5 identik). Gambar dilihat
  penuh + resize 300px: kucing chef, "YOU SAW NOTHING.", CLOSED, dan
  MIDNIGHT BAKERY terbaca jelas di 300px; tidak ada teks garbled/overlap.
- Repo: https://github.com/rismzz/cat-christmas-bakery-makefun (publik)
- Commit SHA: (diisi setelah push terakhir; lihat laporan builder)
- Bundle: ~/workspace/makefun/entries/u-kiencx-a-cat-secretly-running-a-christmas-bakery-6a7331bf-bundle.tar.gz
- Kit check: (diisi setelah bundle)

SIAP SUBMIT — menunggu agen utama
