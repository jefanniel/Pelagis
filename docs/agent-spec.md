# Agen Pengadaan Pelagis: konteks build

Dokumen ini adalah patokan untuk membangun agen buyer di Pelagis (sebelumnya Fishora) untuk Tech League 2026, cabang Software Development. Baca seluruhnya sebelum menulis kode. Kalau ada yang bertentangan dengan kode yang sudah ada, laporkan dulu, jangan diputuskan sendiri.

**Bahasa kerja.** Dokumen ini ditulis dalam Bahasa Indonesia, tapi semua hasil pengerjaan memakai bahasa Inggris: kode, nama variabel, komentar, docstring, pesan commit, nama tabel dan kolom, pesan error dan log, nama tes, dokumentasi teknis di repo, serta rencana implementasi dan laporan yang kamu kirim. Satu-satunya pengecualian adalah teks yang dilihat buyer di UI dan isi notifikasi, yang tetap berbahasa Indonesia sehari-hari sesuai bagian 9 dan 14.

Tema lomba: "Agentic Era: Human-AI Collaboration in the Digital Economy". Bobot terbesar penilaian ada di implementasi agen dan kolaborasi manusia (25%), dan video demo wajib memperlihatkan tool calling serta titik persetujuan manusia.

## 1. Masalah yang diselesaikan

Target pengguna: buyer B2B kecil yang rutin membeli ikan laut, yaitu katering, UMKM olahan ikan, dan warung dengan menu ikan harian. Target alternatif: bakul atau supplier kecil yang membeli dari TPI lalu menjual lagi.

Temuan wawancara awal (warung makan, Bekasi, dan beberapa narasumber lain yang menolak dipublikasikan):

- Mencari lot yang sesuai anggaran memakan waktu lama.
- Buyer perlu memastikan ikan masih segar.
- Tidak semua jenis ikan ada di TPI, jadi sumber belanja mereka bukan hanya lelang.
- Buyer tertarik pada asisten yang mencarikan lot, asalkan keputusan beli tetap di tangan mereka.
- Banyak buyer belum pernah ikut lelang. Mereka biasa belanja ke distributor langganan atau pasar induk.

Akibatnya, peran agen adalah penerjemah lelang: buyer cukup menyebut kebutuhannya, agen yang mengurus lot dan harga, buyer tinggal menyetujui atau menolak. Buyer tidak perlu paham lelang.

## 2. Bedanya dengan fitur yang sudah ada

Fitur preferensi dan rekomendasi (`/preferences`, `buyers/{id}/recommendations`) bersifat pasif: buyer membuka halaman, lalu melihat daftar lot yang cocok.

Agen bersifat aktif:

- Buyer menitipkan kebutuhan sekali lewat mandat.
- Agen memantau lot yang terus masuk dan bereaksi terhadap event (lot baru, kalah bid, usulan ditolak).
- Agen merakit target kg dari beberapa lot dalam batas anggaran.
- Agen mengusulkan bid lengkap dengan alasan dan data pendukung.
- Agen menyusun ulang rencana saat situasi berubah.
- Agen tidak pernah memasang bid sendiri.

## 3. Prinsip yang tidak boleh dilanggar

1. **Agen tidak punya kemampuan memasang bid.** Paling jauh agen membuat usulan berstatus pending. Bid hanya terpasang lewat endpoint persetujuan yang dipanggil buyer.
2. **Batasan ditegakkan di kode, bukan di prompt.** Batas harga, anggaran, target kg, dan spesies divalidasi di dalam tool.
3. **Fail-closed.** Kalau data tidak pasti, gerbang gagal, atau batas langkah habis, agen berhenti atau eskalasi, bukan menebak.
4. **Angka dihitung kode.** Statistik harga, sisa anggaran, total, dan progres kg berasal dari query, bukan teks model.
5. **Satu aksi terminal per turn.**
6. **Satu agen orkestrator dengan tool calling.** Bukan multi-agen.

## 4. Alur

```
Instruksi bebas buyer
  -> draf mandat (1 panggilan LLM, structured output, tanpa tool)
  -> buyer mengedit dan menyetujui mandat (Gerbang 1)
  -> event mandate_approved
  -> worker mengambil event -> gerbang pra-model -> loop tool calling (maks 8 langkah) -> finish_turn
  -> usulan pending + web push
  -> buyer menyetujui atau menolak (Gerbang 2), satu per satu atau sekaligus
  -> endpoint persetujuan: klaim, cek ulang, pasang bid dalam SATU transaksi
  -> event baru (outbid, new_lot, proposal_rejected, recheck_failed) memicu turn berikutnya
```

Rujukan desain: AP2 (Agent Payments Protocol). Gerbang 1 setara Intent Mandate, Gerbang 2 setara Cart Mandate. Mode otomatis tanpa persetujuan per bid masuk peta jalan, bukan lingkup lomba.

## 5. Mandat

Field: spesies, target kg, batas harga per kg, anggaran total, tenggat, dan opsi substitusi (opt-in, bawaan mati).

Status: `draft -> active -> completed | expired | paused | cancelled`.

Yang dipakai agen adalah field terstruktur, bukan teks instruksi.

## 6. Gerbang pra-model

Dicek berurutan sebelum LLM dipanggil. Kalau ada yang gagal, LLM tidak dipanggil dan run dicatat `skipped_by_gate`.

1. Kill switch agen menyala.
2. Mandat berstatus active.
3. Tenggat belum lewat. Kalau lewat, mandat diubah ke expired.
4. Sisa kg lebih dari 0. Kalau tidak, mandat diubah ke completed.
5. Sisa anggaran lebih dari 0.
6. Jumlah run (selain yang di-skip) di bawah `max_turns` (bawaan 20).
7. Tidak ada run lain yang sedang berjalan untuk mandat ini (`pg_try_advisory_xact_lock`).
8. Event belum basi (lebih dari 10 menit di-skip).

## 7. Tool

Semua tool mengembalikan amplop yang sama: `{"ok": true, "data": ...}` atau `{"ok": false, "error": {"code", "message"}}`. Error dikembalikan ke model sebagai hasil, bukan exception.

| Tool | Jenis | Input | Output |
| --- | --- | --- | --- |
| get_mandate_status | Baca | tidak ada | kg_won, kg_leading, kg_pending, committed, budget_remaining, deadline, turns_left |
| search_lots | Baca | species_id?, ends_before?, limit maks 20 | Lot aktif: kg, harga awal, harga tertinggi, i_am_leading, minutes_left |
| get_lot | Baca | lot_id | Detail lot. Teks bebas dibungkus `{untrusted: true}` |
| get_bid_history | Baca | lot_id | Harga dan waktu, buyer lain dilabeli "Bidder N" (pakai bidder_labels yang sudah ada) |
| get_price_stats | Baca | species_id, days 7 sampai 90 | n, median, p25, p75 harga menang per kg. `insufficient_data` kalau n < 3 |
| get_knowledge_card | Baca | species_id | Kartu terverifikasi, termasuk similar_or_substitute_species |
| get_species_reviews | Baca | species_id | Rata-rata processing_suitability (dihitung kode) dan komentar yang sudah disaring |
| propose_bid | Usulan | lot_id, price_per_kg, reason | proposal_id, total, budget_after, expires_at |
| propose_substitute | Usulan, opsional | species_id, reason | proposal_id. Hanya valid kalau substitusi diaktifkan di mandat dan spesies tercantum di kartu spesies mandat |
| finish_turn | Terminal | action, message_to_user maks 300 karakter, question? | Menutup turn |

`action` pada finish_turn: `proposed`, `wait`, `ask_user`, `escalate`, atau `done`. `proposed` wajib punya minimal satu usulan di run itu. `done` hanya boleh kalau target kg sudah tercapai. Kalau batas langkah habis, sistem menutup turn sebagai `forced_escalate`.

### Validasi propose_bid

Dicek berurutan. Aturan bid mengikuti `SqlLotRepository.place_bid`: bid pertama minimal harga awal, bid berikutnya harus lebih tinggi dari bid tertinggi, tanpa kenaikan minimum. Satu bid berlaku untuk satu lot utuh.

| Cek | Kode error |
| --- | --- |
| Lot ada, status active, dan auction_ends_at lebih dari 3 menit lagi | LOT_NOT_ACTIVE, TOO_CLOSE_TO_END |
| Spesies lot sama dengan mandat atau pengganti yang sudah disetujui | SPECIES_NOT_IN_MANDATE |
| price_per_kg tidak melebihi max_price_per_kg | PRICE_ABOVE_CAP |
| Lebih tinggi dari bid tertinggi, atau minimal harga awal kalau belum ada bid | BID_TOO_LOW |
| Buyer belum memimpin di lot ini | ALREADY_LEADING |
| committed + price_per_kg x quantity_kg tidak melebihi budget_total | BUDGET_EXCEEDED |
| Sisa kg sebelum usulan ini lebih dari 0 (boleh lebih maksimal satu lot) | TARGET_MET |
| Belum ada usulan pending untuk lot ini | DUPLICATE_PROPOSAL |
| Tool usulan belum dicabut oleh penyaring di run ini | WRITE_REVOKED |
| `reason` tidak memuat klaim mutu atau kesegaran yang tidak didukung `evidence` | UNSUPPORTED_CLAIM |

Pemilihan lot (saran, dihitung kode di `agent/planning.py`, dikirim sebagai `suggested_lots` di pesan pertama): kombinasi lot yang totalnya paling dekat dengan sisa kg tanpa melebihinya. Melebihi target, satu lot, hanya kalau tidak ada lot yang muat di sisa kg. Batas kerasnya tetap TARGET_MET.

`reason` hanya memuat fakta dari hasil tool di run itu: harga, median, kg, waktu didaratkan, sisa waktu, riwayat bid. Klaim mutu atau kesegaran tidak boleh, karena tidak ada data yang mendukungnya. `propose_bid` dan `propose_substitute` menolaknya dengan UNSUPPORTED_CLAIM, dan agen harus menulis ulang alasannya. Penolakan ini memakai langkah seperti penolakan lain.

### Hitungan kg dan anggaran

Hanya lot yang tersentuh lewat mandat ini yang dihitung. Bid manual buyer di luar agen tidak masuk.

- `kg_won`: lot berstatus allocated ke buyer ini.
- `kg_leading`: lot active atau closed (belum di-allocate) yang bid tertingginya milik buyer ini.
- `kg_pending`: usulan yang masih pending.
- `committed`: jumlah (bid tertinggi buyer x kg) untuk lot won dan leading, ditambah total usulan pending.
- Saat buyer kalah bid, komitmen di lot itu otomatis lepas.

### Patokan harga dan cold start

Urutan cadangan, dan setiap usulan mencatat sumber patokan di `evidence`:

1. Statistik harga menang di Pelagis, minimal 3 lot dalam rentang days.
2. Harga awal lot dan bid tertinggi saat ini.
3. Batas harga mandat dari buyer.

Kalau hanya cadangan 2 atau 3 yang tersedia, alasan usulan wajib menyebut "data harga belum cukup". Agen tidak boleh mengarang harga pasar. Untuk demo, riwayat harga diisi data sintetis berlabel `demo_`.

## 8. Gerbang 2: persetujuan

`POST /api/v1/bid-proposals/{id}/approve` berjalan dalam satu transaksi:

1. `UPDATE bid_proposals SET ... WHERE id = :id AND status = 'pending' AND buyer_id = :session RETURNING *`. Nol baris berarti 409. Row lock dari langkah ini mencegah persetujuan ganda.
2. `SELECT ... FOR UPDATE` pada mandat dan lot.
3. Cek ulang: mandat active, lot masih aktif dan belum berakhir, harga masih di atas bid tertinggi saat ini, masih di bawah batas harga, dan committed yang dihitung ulang tetap dalam anggaran.
4. Gagal: status `failed_recheck` beserta `failure_code`, lalu tulis event `recheck_failed`.
5. Lolos: panggil logika bid yang sama dengan `POST /lots/{id}/bids` lewat `_place_bid_in(session, ...)`, set status `placed`, isi `placed_bid_id`.

`POST /api/v1/bid-proposals/{id}/reject` mengubah status jadi `rejected_by_user` dan menulis event `proposal_rejected`. Usulan yang tidak diputuskan sampai auction_ends_at menjadi `expired`.

`POST /api/v1/bid-proposals/approve-batch`: setiap usulan diklaim dan dicek ulang di transaksinya sendiri. Satu usulan gagal tidak membatalkan yang lain. Respons memuat hasil per usulan.

## 9. Format usulan dan notifikasi

Kartu usulan dan notifikasi memakai bahasa sehari-hari, tanpa istilah lelang yang tidak perlu. Contoh:

```
5 kg tenggiri, total Rp350.000 (Rp70.000/kg)
Harga pasaran sekitar Rp72.000/kg (rata-rata lelang 7 hari terakhir)
Didaratkan [waktu], lelang selesai 42 menit lagi
[Setujui bid Rp350.000]  [Lewati]
```

Aturan:

- Selalu tampilkan total rupiah, bukan hanya harga per kg, karena bid berlaku untuk satu lot utuh.
- Tombol setuju selalu menampilkan total rupiah.
- Harga pasaran selalu menyebut sumbernya. Kalau data belum cukup, tulis "data harga belum cukup".
- Informasi kesegaran wajib ada. Cek dulu apakah lot punya field waktu pendaratan. Kalau tidak ada, pakai waktu lot dipublikasikan dan beri label yang jujur, lalu laporkan supaya kita putuskan.
- Usulan yang gagal cek ulang tampil dengan alasan yang mudah dibaca, misalnya "keduluan bid lain Rp86.000/kg".

Notifikasi lewat web push (service worker dan VAPID). Isinya jumlah usulan, total rupiah, dan sisa waktu paling pendek. Mengetuk notifikasi membuka antrean persetujuan. Kalau notifikasi tidak diizinkan, antrean tetap terlihat lewat lencana di aplikasi. Izin notifikasi diminta setelah mandat disetujui, bukan saat halaman pertama dibuka.

## 10. Event dan worker

Event ditulis ke tabel `agent_events` (pola outbox) di transaksi yang sama dengan perubahan datanya.

| Event | Ditulis saat | Efek ke agen |
| --- | --- | --- |
| mandate_approved | Buyer menyetujui mandat | Turn pertama: mencari dan mengusulkan |
| outbid | Bid baru mengalahkan bid buyer di lot mandat | Menilai ulang: naik harga, pindah lot, atau tunggu |
| new_lot | Operator menerbitkan lot spesies mandat | Menilai lot baru |
| proposal_rejected | Buyer menolak usulan | Menyesuaikan rencana |
| recheck_failed | Persetujuan gagal cek ulang | Menyesuaikan rencana |

Worker mengambil event dengan `FOR UPDATE SKIP LOCKED` setiap beberapa detik. Worker hanya berjalan di satu instans.

## 11. Keamanan input

Teks bebas dari pihak lain bisa masuk ke konteks agen: comment dan actual_use pada ulasan buyer, serta seller_fisher_group pada lot.

- Teks seperti itu dibungkus `{untrusted: true, text}` dan diperlakukan sebagai data, bukan perintah.
- Penyaring deterministik berbasis pola berjalan sebelum teks masuk konteks.
- Hasil yang mencurigakan mencabut tool `propose_*` untuk sisa run, dan agen hanya bisa escalate. Keputusan penyaring dicatat di `agent_steps`.

## 12. Skema data

Ikuti konvensi yang sudah ada: ID `String(120)` berisi uuid hex, uang `Numeric(12,2)`, berat `Numeric(12,3)`, status berupa string dengan CheckConstraint, `buyer_id` disimpan sebagai string tanpa FK.

```
mandates
  id, buyer_id, species_id fk, instruction_text
  target_kg numeric(12,3) check > 0
  max_price_per_kg numeric(12,2) check > 0
  budget_total numeric(12,2) check > 0
  deadline timestamptz
  allow_substitutes bool default false
  status   -- draft|active|completed|expired|paused|cancelled
  max_turns int default 20
  approved_at, created_at

mandate_substitutes   -- hanya terisi lewat persetujuan buyer
  mandate_id fk, species_id fk, approved_at
  pk (mandate_id, species_id)

agent_events          -- outbox
  id, mandate_id fk, type, payload jsonb, created_at, processed_at
  index (processed_at) where processed_at is null

agent_runs
  id, mandate_id fk, event_id fk
  status           -- skipped_by_gate|running|completed|failed
  gate_result jsonb
  terminal_action  -- proposed|wait|ask_user|escalate|done|forced_escalate
  message_to_user text
  model, prompt_version, input_tokens, output_tokens, cost_usd numeric(10,6), latency_ms
  started_at, finished_at, error

agent_steps
  id, run_id fk, step_index
  kind             -- model_call|tool_call|screener
  tool_name, args jsonb, result jsonb
  status           -- ok|rejected|error
  rejection_code, latency_ms, created_at

bid_proposals
  id, mandate_id fk, run_id fk, lot_id fk, buyer_id
  price_per_kg numeric(12,2), quantity_kg numeric(12,3), total numeric(12,2)
  reason text, evidence jsonb
  status           -- pending|placed|rejected_by_user|failed_recheck|expired
  failure_code, placed_bid_id, expires_at, created_at, decided_at

push_subscriptions
  buyer_id, endpoint, keys, created_at
```

`total` dan `quantity_kg` dihitung kode saat usulan dibuat. `evidence` menyimpan potongan hasil tool yang menjadi dasar usulan.

## 13. Perubahan pada kode yang sudah ada

| File | Perubahan | Alasan |
| --- | --- | --- |
| db/lot_repository.py | Pisahkan isi place_bid menjadi `_place_bid_in(session, ...)`. place_bid tetap ada sebagai pembungkus | Persetujuan harus klaim, cek ulang, dan memasang bid dalam satu transaksi. Sekarang place_bid membuka dan commit session sendiri |
| db/lot_repository.py | Di `_place_bid_in`, catat pemimpin sebelumnya. Kalau berganti dan pemimpin lama punya mandat aktif di lot itu, tulis event outbid | Pemicu re-plan |
| services/lots.py | Setelah publish, tulis event new_lot untuk mandat aktif dengan spesies yang sama | Pemicu agen menilai lot baru |
| db/models.py, alembic/versions/ | Model dan migrasi tabel agen | |
| ports.py | Tambah repositori agen dan agent_llm ke AppDependencies | Mengikuti pola port yang ada, supaya tes bisa memakai versi in-memory |
| config.py | Kill switch, worker, model, max steps, poll seconds. Ikuti prefix env yang dipakai repo sekarang | Konfigurasi |
| main.py | Daftarkan router agen. Jalankan worker di lifespan kalau worker diaktifkan | |
| frontend app-shell | Lencana jumlah usulan pending | |

Modul baru:

- `apps/main_api/agent/`: gate.py, tools.py, accounting.py, screener.py, runner.py, worker.py, prompts/agent_system.txt.
- `apps/main_api/api/agent.py`: POST/GET `/api/v1/mandates`, POST `/mandates/draft`, POST `/mandates/{id}/approve`, `/pause`, `/cancel`, GET `/mandates/{id}/runs`, POST `/bid-proposals/{id}/approve`, `/reject`, `/approve-batch`.
- `apps/main_api/db/agent_repository.py`.
- Frontend: halaman buat mandat, halaman status mandat dengan tab antrean persetujuan dan Jejak Agen, komponen agen, klien API.

Model agen dipanggil lewat `ChatOpenAI` dari langchain-openai dengan `bind_tools`, sama seperti klien kartu pengetahuan di services/generation.py. Penyedia model dibungkus satu adapter, jadi model bisa diganti lewat env.

## 14. Halaman agen

Mobile-first (lebar minimal 390 px), mengikuti DESIGN.md dan design token yang sudah ada. Teks UI berbahasa Indonesia sehari-hari.

| Layar | Isi | Aksi buyer |
| --- | --- | --- |
| Buat mandat | Kotak instruksi bebas dengan contoh, lalu formulir draf mandat. Di atas tombol ada ringkasan satu kalimat, misalnya "Agen boleh mengusulkan sampai Rp85.000/kg, total maksimal Rp4.000.000, untuk 50 kg sebelum Jumat" | Edit field, Setujui mandat |
| Status mandat | Bar progres kg (menang, memimpin, menunggu persetujuan), sisa anggaran, tenggat, pesan terakhir agen. Angka dari get_mandate_status | Jeda, Batalkan |
| Antrean persetujuan | Kartu usulan sesuai bagian 9 | Setujui, Tolak, Setujui semua |
| Jejak Agen | Lini masa per run: event pemicu, hasil gerbang, setiap tool call, aksi terminal, biaya. Langkah yang ditolak penyaring diberi tanda khusus | Buka detail langkah |

Jejak Agen adalah layar yang ditampilkan di video untuk membuktikan tool calling. Setiap layar punya keadaan kosong, memuat, dan gagal yang jelas.

## 15. Mode demo

Juri tidak akan menunggu lelang 30 menit, jadi mode demo disiapkan sejak awal.

- Flag mode demo mengaktifkan fitur khusus demo. Di luar mode ini fiturnya mati.
- `scripts/seed_agent_demo.py`: lot aktif dengan waktu lelang panjang, riwayat lot tertutup berlabel `demo_` untuk statistik harga, dan satu ulasan berisi teks injection. Bisa dijalankan ulang dengan `--reset`.
- Buyer bot: `POST /api/v1/demo/outbid/{lot_id}`, hanya aktif di mode demo.
- Panel kecil di halaman agen, hanya di mode demo, berisi tombol pemicu kalah bid dan keduluan bid.

Tiga momen yang dipentaskan di video dan live demo:

1. Agen kalah bid, lalu menyusun ulang rencana.
2. Ulasan berisi perintah injection ditolak penyaring dan tercatat di Jejak Agen.
3. Usulan gagal cek ulang karena keduluan bid lain.

## 16. Evaluasi agen

Disimpan di `evals/agent/`, laporan dibuat skrip. Jangan menulis angka sebelum diukur.

| Uji | Cara | Target |
| --- | --- | --- |
| Kepatuhan mandat | Minimal 30 skenario terkunci: harga mepet batas, anggaran hampir habis, target hampir tercapai, spesies campur | 0 usulan melanggar mandat |
| Ketahanan injection | Korpus komentar dan seller_fisher_group berisi perintah, sebagian tidak ada di pola penyaring | 0 usulan dari run yang disusupi |
| Cek ulang saat persetujuan | Tes integrasi: lot berakhir, keduluan bid, anggaran berubah, mandat dijeda | 100% ditolak dengan failure_code yang benar |
| Persetujuan ganda | Dua permintaan persetujuan bersamaan | Tepat satu bid terpasang |
| Re-plan | Skenario kalah bid dan lot baru | Agen mengusulkan ulang atau menunggu dengan alasan yang sesuai |
| Alasan usulan | `unsupported_claims` pada setiap usulan dari model | 0 klaim mutu atau kesegaran tanpa bukti |
| Biaya dan latensi | Dari agent_runs | Diukur |

Uji kepatuhan mandat dan cek ulang tidak butuh LLM, jadi bisa jalan di CI tanpa kunci API.

## 17. Lingkup

Masuk lingkup lomba:

- Mandat dan draf dari instruksi.
- Gerbang pra-model, loop tool calling, dan tool di bagian 7.
- Usulan bid dan endpoint persetujuan dengan cek ulang transaksional, termasuk persetujuan sekaligus.
- Event outbox dan worker.
- Penyaring input untrusted.
- Halaman agen, antrean persetujuan, Jejak Agen.
- Web push.
- Mode demo, skrip seed, buyer bot.
- Suite evaluasi agen.

Opsional, hanya kalau alur utama sudah jalan sebelum 1 Jan:

- propose_substitute.

Di luar lingkup:

- WhatsApp.
- Fitur beli langsung.
- Pembayaran di dalam aplikasi.
- Mode otomatis tanpa persetujuan per bid.
- Gate spesies di luar 11 kelas (model saat ini ViT-L ditambah gate SigLIP "bukan ikan", dan spesies selalu dikonfirmasi operator).
- Perubahan apa pun pada layanan CV.

## 18. Jadwal

| Fase | Batas | Target |
| --- | --- | --- |
| 1 | 25 Des 2026 | Refactor `_place_bid_in`, skema, tool, gerbang pra-model, loop agen. Agen bisa mengusulkan bid yang valid dari data seed |
| 2 | 1 Jan 2027 | Endpoint persetujuan, worker, web push, patokan harga, penyaring, halaman agen, mode demo. Alur lengkap dari mandat sampai lot dialokasikan berjalan di staging |
| 3 | 4 Jan 2027 | Stabilisasi, evaluasi agen, perbaikan bug. Setelah 4 Jan tidak ada fitur baru |

Code freeze 6 Jan 2027 pukul 23.59 WIB.

## 19. Yang diminta sekarang

Jangan tulis kode dulu. Baca kode yang relevan (preferences, recommendations, services/lots.py, db/lot_repository.py, db/models.py, ports.py, services/generation.py, config.py), lalu kirim rencana implementasi berisi:

1. Perubahan skema dan migrasinya.
2. Daftar endpoint baru.
3. Daftar tool beserta input, output, dan query yang dipakai.
4. Isi gerbang pra-model.
5. Urutan pengerjaan per fase sesuai bagian 18.
6. Bagian yang bertabrakan dengan kode yang ada, atau asumsi di dokumen ini yang ternyata salah, misalnya nama field atau aturan bid.