# Writing style

This guide covers every piece of Indonesian text in Pelagis: what buyers and operators read in the app, and what judges read in the proposal, README summary, poster and video script. Read it before writing or translating any Indonesian text. Code, comments, commit messages and technical docs stay in English, as before.

The goal is text that reads like a careful person wrote it for one reader, not like a template.

## Part A. Text in the app

The reader is a warung owner, a caterer or a small fish processor, reading on a phone between other work. Most of them have never joined an auction.

### Rules

1. **Address the buyer as "Anda", everywhere.** The agent pages already do this ("menunggu persetujuan Anda"). Never mix in "kamu".
2. **One idea per sentence. Short sentences.** If a sentence needs a comma and an "dan" and a "yang", split it.
3. **Buttons start with a verb and say exactly what happens.** "Setujui bid Rp1.360.000", not "Lanjutkan" or "OK".
4. **Say what happened, then what to do.** Errors and empty states follow this order.
   - Good: "Lelang sudah selesai. Pilih lot lain di Pasar Lelang."
   - Bad: "Terjadi kesalahan saat memproses permintaan Anda."
5. **Never let a proposal sound like a placed bid.** Use "usulan" and "menunggu persetujuan Anda" until the buyer approves. Only after approval: "Bid terpasang."
6. **Numbers in Indonesian format.** Rupiah without a space and with dots: Rp1.360.000. Decimals with a comma: 12,5 kg. Dates: 19 Des, 12.51.
7. **No technical words.** No "request", "submit", "error", "server", "status code", "null". Domain words the buyer will meet at a TPI ("lot", "bid", "lelang") are fine.
8. **No exclamation marks, no emoji, no em dash.**
9. **Prefer plain verbs over formal ones.**

| Avoid | Use |
| --- | --- |
| telah melakukan pengajuan | mengusulkan |
| dilakukan pemrosesan | sedang diproses |
| tidak dapat | tidak bisa |
| silakan melakukan | silakan, or just the verb |
| berhasil disimpan | tersimpan |
| mengalami kegagalan | gagal |

### Terms

Use these words and nothing else for the same idea. They match `apps/frontend/lib/agent/strings.ts`, `lib/buyer/strings.ts`, `lib/account/strings.ts`, `lib/marketing/strings.ts` and `lib/strings/shared.ts`.

| Idea | Indonesian |
| --- | --- |
| mandate | mandat |
| proposal | usulan |
| approve | Setujui |
| skip a proposal | Lewati |
| approve all | Setujui semua |
| agent | agen |
| agent trace | Jejak Agen |
| landed at | Didaratkan |
| published at | Dipublikasikan |
| remaining kg | Belum tercakup |
| target covered | Target tercakup |
| market price | harga pasaran |
| failed recheck | Tidak jadi dipasang |
| matched for you | Cocok untuk Anda |
| marketplace (menu) | Pasar Lelang |
| buying profile (menu and text) | Preferensi / preferensi |
| account page (menu) | Profil |
| account (sign-up, demo accounts) | akun |
| approval queue | Antrean persetujuan |
| full mandate list | Mandat Anda |
| mandate detail page | Detail mandat |
| mandate past its deadline | Lewat tenggat |
| proposal past its deadline | Kedaluwarsa |
| proposals approved (filter) | Sudah disetujui |
| proposals skipped (filter, with expired ones) | Dilewati |
| agent run | giliran |
| pause / resume a mandate | Jeda mandat / Lanjutkan mandat |
| cancel a mandate | Batalkan mandat |
| knowledge card | kartu ikan |
| substitute species | ikan pengganti |
| source of a card part | Sumber |
| card part without a source | Catatan Pelagis, belum bersumber |
| health risk on a fish card | Peringatan keamanan |
| landing point | tempat pendaratan |
| starting price | Harga awal |
| highest bid | Bid tertinggi |
| bidder (another buyer in the bid history) | Penawar |
| operator (as a buyer sees them) | petugas pelelangan |
| auction ended | Lelang selesai |
| buyer (in the app) | pembeli |
| sign in / sign out | Masuk / Keluar |
| username / password | Username / Kata sandi |
| operator app | Aplikasi petugas |
| identify a fish (menu and button) | Kenali ikan |
| too many photos waiting to be recognised | sedang ramai |
| operator's own lots (menu) | Lot Anda |
| publish a lot | Publikasikan lot |
| close an auction | Tutup lelang |
| species confirmed by the operator (lot page) | Jenis dikonfirmasi petugas |
| planted attack review (demo) | Contoh serangan untuk demo |
| back out of a confirmation | Tidak jadi |
| allocate a lot to the winner | Tetapkan pemenang |
| auction length | Lama lelang |

If a new term is needed, add it to this table in the same change.

### Before and after

| Before | After |
| --- | --- |
| Agen telah mengajukan penawaran untuk lot ini. | Agen mengusulkan bid untuk lot ini. Usulan menunggu persetujuan Anda. |
| Data tidak ditemukan. | Belum ada mandat. Buat mandat pertama Anda untuk mulai. |
| Gagal memuat data. Silakan coba lagi nanti. | Halaman gagal dimuat. Coba lagi. |

## Part B. Proposal, README summary, poster and video script

The reader is a technical judge. The model is the Heuris proposal: concrete, honest about limits, and every claim earns its place.

### Rules

1. **Every claim is concrete.** A number, a name, a file, or a scenario. "Agen menghemat waktu" is not a claim. "Agen membaca 12 lot untuk setiap keputusan buyer" is.
2. **State the limit right after the claim.** "Kami mewawancarai 5 pemilik usaha di Bekasi dan Depok. Sampelnya kecil dan dipilih dari jejaring, sehingga hasilnya eksploratif, bukan representatif."
3. **Connect findings to decisions.** "Narasumber menyebut kesegaran ikan sebagai hal yang harus mereka pastikan. Karena itu setiap usulan menampilkan waktu ikan didaratkan."
4. **Only measured numbers.** If it has not been measured, do not write a number. Say what will be measured instead.
5. **Write as "kami".** Active voice. The team did things; things did not "dilakukan".
6. **One idea per sentence.** Long sentences with three or four ideas are the most common way a proposal becomes hard to read.
7. **Explain a technical term the first time it appears,** in a few words, then use it consistently.
8. **No promotional words.** Not "revolusioner", "inovatif", "canggih", "solusi terdepan", "game changer", "seamless", "memberdayakan".

### Phrases that make text sound generated

Do not use these. Rewrite the sentence instead of swapping the phrase.

- "Di era digital ini", "Di tengah perkembangan teknologi"
- "Tidak hanya ... tetapi juga ..."
- "Hal ini menunjukkan bahwa", "Hal ini disebabkan oleh"
- "Selain itu," and "Dengan demikian," at the start of sentence after sentence
- "merupakan" where "adalah" or a verb works
- Lists of exactly three adjectives ("cepat, efisien, dan andal")
- Closing lines that restate the paragraph ("Dengan begitu, Pelagis menjadi solusi yang ...")
- Rhetorical questions ("Bagaimana jika buyer tidak perlu ...?")

### Before and after

| Before | After |
| --- | --- |
| Di era digital ini, Pelagis hadir sebagai solusi inovatif yang tidak hanya memudahkan buyer tetapi juga memberdayakan nelayan. | Pelagis membantu buyer kecil membeli ikan dari lelang TPI tanpa harus memantau lelang sendiri. |
| Sistem kami sangat aman dari serangan prompt injection. | Penyaring kami menangkap 119 dari 119 serangan yang ditargetkan, dan 0 dari 79 serangan yang dirancang untuk lolos. Karena itu keamanan tidak bergantung pada penyaring saja: agen tidak bisa memasang bid, jadi serangan yang lolos paling jauh menghasilkan usulan yang bisa ditolak buyer. |

## Part C. Checking

1. Write with this guide first.
2. If you run a humanizer pass afterwards, compare the result line by line with the original. Every number, unit, term from the table above and every limit must survive unchanged. Reject any change that adds casual slang, typos, emoji or exclamation marks, or that drops a stated limit.
3. Read the text once as the reader: a warung owner on a phone for Part A, a technical judge for Part B. Cut anything that reader would skip.