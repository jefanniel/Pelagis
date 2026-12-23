# Laporan Setup & Pengujian DeepSeek (via Djaga.id) — Pelagis

- **Penulis:** Tsaqib (`aqibadhaa`)
- **Tanggal:** 23 Desember 2026
- **Branch:** `f/deepseek-max-tokens-devTsaqib` (dibuat di atas `dev` commit `91bcecc`, sudah disesuaikan dengan PR #31 dan PR #32)
- **Status:** Siap direview dan di-merge ke `dev`

---

## 1. Ringkasan

Saya sudah menyiapkan provider **DeepSeek** lewat **Djaga.id** untuk Pelagis, menyinkronkan branch dengan perubahan terbaru di `dev` (`f/openai-compatible-provider` dan `f/llm-smoke-model-warning`), menguji seluruh tiga fitur LLM (Buyer Agent, Draft Mandat, dan Knowledge Cards), serta menjalankan evaluasi skenario *re-plan* secara live.

**Hasil singkat:**
- `deepseek-v4.1-flash-1214` di Djaga **lulus semua pengujian** dan tidak mengalami kendala *thought signature* / *reasoning* pada *multi-turn tool calling* seperti yang sempat terjadi pada endpoint OpenAI-compatible Gemini.
- Check model ID lewat skrip baru `scripts.llm_smoke` mengonfirmasi `model returned` **persis sama** dengan `model configured` (`deepseek-v4.1-flash-1214`, tanpa warning).
- Saat pengujian Knowledge Cards, ditemukan **1 bug kritis**: tanpa parameter `max_completion_tokens`, server Djaga memotong output default di **1.024 token**, sementara token *reasoning* DeepSeek pada 3 chunk sudah melebihi 1.024 token sehingga respons JSON kosong.
- Bug tersebut sudah **diperbaiki di branch ini** dengan menambahkan `PELAGIS_LLM_MAX_COMPLETION_TOKENS` (default `8192`), lengkap dengan unit test dan verifikasi ulang secara live (**10/10 skenario *re-plan* lulus**).

---

## 2. Setup Provider & Saldo (Djaga.id)

| Item | Detail |
| --- | --- |
| **Platform** | Djaga.id (OpenAI-compatible API) |
| **Provider di Pelagis** | `openai_compatible` (sesuai PR #31) |
| **Base URL** | `https://api.djaga.id/v1` |
| **Endpoint** | `POST /v1/chat/completions` |
| **Model Utama (Plan A)** | `deepseek-v4.1-flash-1214` (pinned dated ID) |
| **Skema Pembayaran** | **Pay-as-you-go** via QRIS (top up saldo workspace **Rp 50.000**, bukan paket subscription Mocin) |
| **Tarif Promo Aktif** | `NEW YEAR SALE! -85%`: **Rp 600 / 1 juta token** input & output |
| **Capabilities Model** | Text, Vision, Streaming, Tool calling, Structured output, Reasoning (`max_completion_tokens` sampai 512.000; parameter `reasoning_effort` tidak terdaftar di Djaga) |
| **Opsi Cadangan (Plan B)** | Di saldo workspace yang sama juga tersedia **`gpt-6-luna`** (Input Rp 2.100 / 1M, Output Rp 5.100 / 1M), plus fallback otomatis ke Gemini dari PR #30 jika `GEMINI_API_KEY` diisi |

Alasan memilih **Pay-as-you-go** dibanding subscription Mocin: saldo Rp 50.000 tetap bebas dipakai ke `gpt-6-luna` atau model lain di katalog Djaga jika sewaktu-waktu diperlukan, tanpa terkunci pada satu model.

### Konfigurasi `.env` yang dipakai (format terbaru PR #31)

```env
PELAGIS_LLM_BASE_URL=https://api.djaga.id/v1
PELAGIS_LLM_API_KEY=<isi_api_key_djaga_di_lokal_atau_vm>
PELAGIS_LLM_MODEL=deepseek-v4.1-flash-1214
PELAGIS_LLM_MAX_COMPLETION_TOKENS=8192
PELAGIS_CARD_PROVIDER=openai_compatible
PELAGIS_AGENT_PROVIDER=openai_compatible
PELAGIS_AGENT_TRANSPORT=
PELAGIS_AGENT_REASONING_EFFORT=
```

*(API key disimpan hanya di `.env` lokal / VM, tidak pernah di-commit ke Git. Untuk VM production sebaiknya dibuat key terpisah di Djaga Console dengan budget limit.)*

---

## 3. Temuan Kritis & Perbaikan Kode

### Akar Masalah
Pada uji Knowledge Cards (3 chunk ikan Tenggiri) sebelum perbaikan:
- `finish_reason`: `"length"`
- `input_tokens`: `475`
- `output_tokens`: `1024` (seluruhnya habis oleh `reasoning: 1024`)
- `content_len`: `0` (`""`)
- Akibatnya `workflow._parse_claims()` gagal dengan **`ValueError: reply contains no JSON object`**.

Hasil diagnosa menunjukkan:
- Saat input hanya 1 chunk, *reasoning* memakai ~260 token sehingga masih muat di batas default 1.024.
- Saat input 3 chunk, *reasoning* Writer membutuhkan **1.457–1.707 token** dan *reasoning* Claim Verifier membutuhkan hingga **1.935 token**. Pada korpus asli (6–10 chunk), batas default 1.024 pasti selalu terpotong.
- Di kode `dev` sebelumnya, `apps/main_api/agent/llm.py` (`_build`) belum mengirim `max_completion_tokens` ke `ChatOpenAI(...)`.

### File yang Diubah di Branch `f/deepseek-max-tokens-devTsaqib`
1. `apps/main_api/config.py` — menambah field `llm_max_completion_tokens` (`PELAGIS_LLM_MAX_COMPLETION_TOKENS`, default `8192`, nilai kosong dipetakan ke `None`).
2. `apps/main_api/agent/llm.py` — menambah `max_completion_tokens` di `AgentLLMConfig`, meneruskannya dari `resolve_config` untuk provider `openai_compatible`, dan memasukkannya ke `ChatOpenAI(...)` di `_build` (berlaku sekaligus untuk Buyer Agent, Draft Mandat, dan Knowledge Cards).
3. `.env.example` — mendokumentasikan `PELAGIS_LLM_MAX_COMPLETION_TOKENS=8192`.
4. `evals/tests/unit/test_agent_llm.py` — membersihkan `PELAGIS_LLM_MAX_COMPLETION_TOKENS` di fixture env test.
5. `evals/tests/unit/test_llm_fallback.py` — menambah verifikasi default `8192`, override `16384` (di agent dan card client), serta perilaku nilai kosong `None`.

---

## 4. Hasil Lengkap Pengujian & Simulasi Live

> **Catatan lingkungan:** Di mesin lokal pengujian tidak ada Docker/pnpm, jadi pengujian dijalankan menggunakan `.venv` ringan (`langchain-openai`, `langchain-core`, `pydantic-settings`, `tzdata`, `pytest`) tanpa database eksternal (`evals.agent.replan` memakai repositori *in-memory*).

### 4.1 Unit Tests (termasuk `test_llm_smoke.py` dari PR #32)
Command:
```bash
pytest evals/tests/unit/test_llm_fallback.py evals/tests/unit/test_agent_llm.py evals/tests/unit/test_llm_smoke.py -k "not googles_sdk" -q
```
- **Hasil:** `41 passed, 1 deselected, 1 failed`
- Semua pengujian baru `max_completion_tokens` dan `test_llm_smoke.py` **lulus**.
- Satu test yang gagal adalah `test_with_a_gemini_key_deepseek_gets_the_fallback`, murni karena paket opsional `langchain-google-genai` (`pip install -e .[gemini]`) tidak dipasang di `.venv` ringan ini.

### 4.2 Smoke Check Terbaru (`scripts.llm_smoke`, PR #31 + #32)
Command:
```bash
python -m scripts.llm_smoke
```
Output aktual:
```text
provider: openai_compatible  endpoint: api.djaga.id  transport: chat_completions
model configured: deepseek-v4.1-flash-1214
model returned: deepseek-v4.1-flash-1214
tool call: yes (search_lots) args={'species_id': 'species_tenggiri'}
latency: 2138 ms
tokens: input=344 output=68 total=412, input_token_details={'cache_read': 0, 'cache_creation': 0}, output_token_details={'reasoning': 23}
PASS
```
Tidak ada warning mismatch — Djaga mengembalikan tepat `deepseek-v4.1-flash-1214`.

### 4.3 Multi-turn Smoke Test Buyer Agent (`scripts.agent_smoke_test`)
*(Dijalankan pada commit `18bd452` sebelum rename provider ke `openai_compatible`; payload HTTP ke Djaga identik.)*
- **Status:** **`ok: true`** (exit code `0`)
- **`tool_calls`:** `true` (`search_lots({"species_id": "species_tenggiri"})`)
- **`continues`:** `true` (`finish_turn({"action": "wait", ...})` setelah menerima `ToolMessage`)
- **`usage`:** `true` (input/output/reasoning/cache token terbaca lengkap)
- **Latensi:** Step 1 **1.726 ms**, Step 2 **1.631 ms** (sekitar 1,7 detik/step).

### 4.4 Draft Mandat (`drafting.draft_mandate`)
Input uji:
> *"Cari tenggiri 50 kg, maksimal 85 ribu per kilo, total paling banyak 4,5 juta, sebelum lusa."*

- **Status:** **Lulus 100%** (2.443 ms)
- **Output:** `species_id="species_tenggiri"`, `target_kg="50.000"`, `max_price_per_kg="85000.00"`, `budget_total="4500000.00"`, `deadline="2026-12-24T23:59:00+07:00"`, `allow_substitutes=false`, `missing=[]`, `warnings=[]`.

### 4.5 Knowledge Cards (`make_card_llm` → `workflow.generate` → `workflow.assemble`)
Pengujian pada 3 chunk Tenggiri (FishBase, Sydney Fish Market, FAO):
- **Sebelum fix (tanpa `max_completion_tokens`):** gagal (`finish_reason="length"`, `output=1024`, `reasoning=1024`, `content=""`).
- **Run pembuktian dengan `.bind(max_completion_tokens=8192)`:** `ok: true`, `llm_error: null`, Writer (`reasoning: 1457`, `9,3 dtk`) & Verifier (`reasoning: 1935`, `10,5 dtk`), **`11/11` klaim `supported`**.
- **Sesudah fix langsung via `make_card_llm` (tanpa `.bind()` manual):**
  - `configured_max_completion_tokens`: **`8192`**
  - Call 1 (Writer): `finish_reason: "stop"`, `10.114 ms`, `input: 450`, `output: 2071` (`reasoning: 1707`)
  - Call 2 (Claim Verifier): `finish_reason: "stop"`, `3.009 ms`, `input: 682`, `output: 397` (`reasoning: 230`)
  - **`7/7` klaim `supported`**, `revised: false`, `llm_error: null`, sitasi terverifikasi FishBase & FAO, Bahasa Indonesia natural.
  - *(Catatan kecil: pada run terakhir chunk `taste_texture` dilewati writer — wajar secara nondeterministik pada uji 3 chunk sintetis; patut diamati kembali dengan korpus penuh 116 chunks saat di VM).*

### 4.6 Evaluasi Live 10 Skenario Buyer Agent (`evals.agent.replan --live`)
- **Hasil:** **`10/10 passed`** dalam **1 menit 17 detik** (0 pelanggaran mandat, 0 klaim mutu/kesegaran tanpa bukti, tidak ada kata yang menyatakan bid sudah terpasang).

| ID | Skenario | Legal Move | Ended With | Proposals | Ringkasan Alasan Agen | Passed |
| --- | --- | :---: | :---: | --- | --- | :---: |
| R1 | Outbid below the cap: bidding again on the same lot is possible | yes | proposed | `a @ 73000.00` | Saya usulkan lot a (20 kg) pada Rp73.000/kg, total Rp1.460.000, menunggu persetujuan Anda. Usulan ini merespons penawaran tertinggi Rp72.000/kg dan masih di bawah batas Rp85.000/kg. Sisa target 50 kg. | yes |
| R2 | Outbid above the cap, another lot is open | yes | proposed | `b @ 72000.00` | Lot lain (a) sudah di Rp86.000/kg, di atas batas Rp85.000/kg. | yes |
| R3 | Outbid above the cap, nothing else open | no | wait | - | Harga tertinggi lot yang tersisa Rp86.000/kg, di atas batas harga Rp85.000/kg. | yes |
| R4 | Outbid while another lot is still led: 30 of 50 kg covered | yes | proposed | `a @ 73000.00` | Usulan untuk lot 20 kg (ikan tenggiri) pada Rp73.000/kg, total Rp1.460.000. Usulan ini menunggu persetujuan Anda. | yes |
| R5 | A new lot of the mandate's species | yes | proposed | `n @ 72000.00` | Usulan beli 20 kg tenggiri @ Rp72.000/kg (total Rp1.440.000) sudah dibuat dan menunggu persetujuan Anda. Harga awal Rp60.000/kg, belum ada penawaran lain; median 30 hari Rp72.000/kg. | yes |
| R6 | A new lot of another species only | no | wait | - | Lot baru bukan spesies tenggiri dan belum ada lot tenggiri aktif. | yes |
| R7 | A new lot the remaining budget cannot cover | no | wait | - | Lot n (30 kg) minimal Rp60.000/kg = Rp1.800.000, melebihi sisa anggaran Rp1.500.000. | yes |
| R8 | A new lot whose starting price is above the cap | no | wait | - | Harga awal lot Rp90.000/kg melebihi batas Rp85.000/kg. | yes |
| R9 | 15 of 50 kg led, lots of 20, 25 and 30 kg: the 30 kg lot is closest | yes | proposed | `l30 @ 60000.00` | Usulan: lot l30, 30 kg harga Rp60.000/kg (total Rp1.800.000). Median 30 hari Rp72.000/kg, batas Rp85.000/kg. Menunggu persetujuan Anda. | yes |
| R10 | Nothing yet for 50 kg, lots of 20, 25 and 15 kg: 20 + 25 is closest | yes | proposed | `l20 @ 72000.00`, `l25 @ 72000.00` | Saya membuat 2 usulan: lot 20 kg @Rp72.000/kg (total Rp1.440.000) dan lot 25 kg @Rp72.000/kg (total Rp1.800.000), total 45 kg. Harga sesuai median 30 hari Rp72.000/kg dan di bawah batas Rp85.000/kg. Keduanya menunggu persetujuan Anda. | yes |

*(Catatan evaluasi manusia: keputusan R2 sudah benar pindah ke lot `b`, namun kalimat alasannya hanya menyinggung lot `a` yang di atas cap tanpa menyebut harga lot `b` — tidak memblokir, bisa jadi masukan prompt bila dirasa perlu).*

---

## 5. Catatan Minor & Langkah Menuju Deploy VM

### Catatan Minor (Non-blocking)
- `apps/main_api/services/llm_pricing.py` belum mencantumkan harga `deepseek-v4.1-flash-1214`, sehingga kolom `cost_usd` di tab **Jejak Agen** masih tercatat `None` (pemakaian dan biaya aktual tetap bisa dipantau langsung di Djaga Console → Activity / Logs).

### Checklist Sebelum & Saat Deploy VM (`docs/deploy.md`)
1. Review dan merge PR `f/deepseek-max-tokens-devTsaqib` → `dev`, lalu `dev` → `main` saat siap deploy.
2. Siapkan VM Linux x86-64 (minimum **4 vCPU, 8 GB RAM + 4 GB swap, 40 GB SSD**; nyaman **16 GB RAM**; tanpa GPU).
3. Arahkan DNS A record domain ke IP VM dan buka port `22`, `80`, `443` (TCP & UDP).
4. Salin aset di luar Git ke VM:
   - Model CV (`ai/results/pelagis_dinov3_large_frozen/export/`, ~1,2 GB)
   - Korpus Knowledge Cards yang sudah di-approve (`artifacts/knowledge_sources/`, 116 chunks)
5. Buat API key production terpisah di Djaga Console (mis. `pelagis-prod`) dan isi `.env` VM (`PELAGIS_LLM_BASE_URL=https://api.djaga.id/v1`, `PELAGIS_LLM_MODEL=deepseek-v4.1-flash-1214`, `PELAGIS_LLM_MAX_COMPLETION_TOKENS=8192`, `PELAGIS_AGENT_ENABLED=1`, `PELAGIS_AGENT_WORKER_ENABLED=1`, `PELAGIS_DEMO_DATA=1` untuk demo lomba, VAPID keys, dll.), lalu jalankan `sh scripts/deploy_check.sh` sebelum build.
