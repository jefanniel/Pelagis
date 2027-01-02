/** Closed set, mirroring the exception handlers in apps/main_api/main.py. */
export type ApiErrorKind =
  | 'offline'
  | 'timeout'
  | 'image_invalid'
  | 'image_too_large'
  | 'not_found'
  | 'not_verified'
  | 'forbidden'
  | 'lot_not_allocated'
  | 'unsupported_species'
  | 'cv_label_unsupported'
  | 'cv_unavailable'
  | 'cv_busy'
  | 'photo_not_fish'
  | 'photo_unknown_species'
  | 'generation_unavailable'
  | 'generation_invalid'
  | 'outbid'
  | 'server'

// Kept separate from the server's `detail`, which can carry internal hostnames.
const MESSAGES: Record<ApiErrorKind, string> = {
  offline: 'Tidak ada koneksi. Yang sudah Anda isi tetap tersimpan.',
  timeout: 'Waktu tunggu habis. Coba lagi.',
  image_invalid: 'Format foto ini tidak didukung. Pakai JPG atau PNG.',
  image_too_large: 'Ukuran foto terlalu besar. Paling besar 10 MB.',
  not_found: 'Data ini tidak ada.',
  not_verified: 'Jenis ikan belum dipastikan. Pastikan dulu sebelum melanjutkan.',
  forbidden: 'Akun Anda tidak punya akses untuk ini.',
  lot_not_allocated: 'Lot ini belum punya pemenang.',
  unsupported_species: 'Jenis ikan ini belum didukung.',
  cv_label_unsupported: 'Jenis ikan yang dikenali belum didukung. Pilih jenis ikan sendiri.',
  cv_unavailable: 'Pengenalan ikan sedang terganggu. Coba lagi atau pilih jenis ikan sendiri.',
  cv_busy: 'Pengenalan ikan sedang ramai. Coba lagi sebentar.',
  photo_not_fish: 'Foto ini tidak terlihat seperti ikan. Foto ulang ikan utuh dengan latar polos dan cahaya cukup.',
  photo_unknown_species: 'Ikan ini tidak cocok dengan 11 jenis ikan yang didukung. Foto ulang, atau pilih sendiri kalau jenisnya ada di daftar.',
  generation_unavailable: 'Kartu ikan belum bisa dibuat sekarang.',
  generation_invalid: 'Kartu ikan tidak lolos pemeriksaan.',
  outbid: 'Bid harus lebih tinggi dari bid tertinggi sekarang.',
  server: 'Belum berhasil. Coba lagi.',
}

/** The user-facing copy for a kind, for callers that build an error locally. */
export function messageFor(kind: ApiErrorKind): string {
  return MESSAGES[kind]
}

/** Only these get a Retry button. */
const RETRYABLE: ReadonlySet<ApiErrorKind> = new Set([
  'offline', 'timeout', 'cv_unavailable', 'cv_busy', 'generation_unavailable', 'server',
])

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status: number
  readonly retryable: boolean
  readonly userMessage: string
  /** Generation failures only. For diagnosis, never for display. */
  readonly retrievedChunkIds?: string[]
  readonly currentHighestPerKg?: string

  constructor(
    kind: ApiErrorKind,
    status: number,
    retrievedChunkIds?: string[],
    currentHighestPerKg?: string
  ) {
    super(`ApiError(${kind}) status=${status}`)
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
    this.retryable = RETRYABLE.has(kind)
    this.userMessage = MESSAGES[kind]
    this.retrievedChunkIds = retrievedChunkIds
    this.currentHighestPerKg = currentHighestPerKg
  }
}

export function kindFromResponse(
  status: number,
  detail: string,
  currentHighestPerKg?: string
): ApiErrorKind {
  switch (status) {
    case 400: return 'image_invalid'
    case 413: return 'image_too_large'
    case 404: return 'not_found'
    case 409: return currentHighestPerKg ? 'outbid' : 'not_verified'
    case 422:
      // The CV gates refused the photo; the detail text says which gate.
      if (detail.includes('photo rejected: not a fish')) return 'photo_not_fish'
      if (detail.includes('photo rejected: unknown species')) return 'photo_unknown_species'
      return 'unsupported_species'
    case 503: return detail.includes('identification is busy') ? 'cv_busy' : 'cv_unavailable'
    case 502:
      // Three 502s share the status; detail text is the only discriminator.
      if (detail.includes('tidak lolos pemeriksaan')) return 'generation_invalid'
      if (detail.includes('unsupported species label')) return 'cv_label_unsupported'
      return 'generation_unavailable'
    default: return 'server'
  }
}
