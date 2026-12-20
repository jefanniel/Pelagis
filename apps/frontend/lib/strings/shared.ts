/**
 * Strings for components that buyers and operators (or the landing page) both
 * render. Buyers read Indonesian, operators English, so every entry exists in
 * both and a component picks one with its `lang` prop, English by default.
 *
 * Buyer-only pages keep their strings in lib/buyer/strings.ts. Wording follows
 * docs/writing-style.md. Functions take numbers already formatted.
 */

export type Lang = 'en' | 'id'

const EN = {
  lot: {
    matched: 'Matched for you',
    live: 'Live',
    ended: 'Ended',
    batch: (index: number, size: number) => `Lot ${index} of ${size}`,
  },
  bids: {
    empty: 'No bids on this lot yet.',
    highest: 'Highest',
    you: 'You',
    bidder: (n: string) => `Bidder ${n}`,
  },
  match: {
    heading: 'Why this matches you',
    intro: 'Compared with the buying profile you saved: your location, business type, uses, qualities, price and volume.',
    met: (met: number, total: number) => `${met} of ${total} criteria met`,
    metPrefix: 'Met: ',
    notMetPrefix: 'Not met: ',
  },
  species: {
    verified: 'Verified',
    photoOf: (name: string) => `Photo of ${name}`,
    illustrationFor: (name: string) => `Illustration for ${name}`,
  },
  card: {
    verified: 'Verified knowledge',
    sample: 'Sample card',
    reference: 'Pelagis reference notes',
    unavailable: 'Knowledge not yet available',
    taste: 'Taste',
    texture: 'Texture',
    suitableFor: 'Suitable for',
    substitutes: 'Substitutes',
    buyers: 'Potential buyers',
    protein: 'Protein per 100 g',
    noProtein: 'No sourced data yet',
    noEvidence: 'No verified evidence yet',
    sameGenus: ' (another species in the same genus)',
    physicalTraits: 'Physical traits',
    commercialUses: 'Commercial uses',
    limitations: 'Limitations',
    sources: 'Sources',
    moreSources: (n: number) => `${n} more ${n === 1 ? 'source' : 'sources'}`,
  },
  taxonomy: {
    reviewRequired:
      'The scientific name needs expert review. This identification is not yet locked to a single species.',
    ambiguous: 'This label is used for more than one species. Expert confirmation is still required.',
    mixed: 'Taxonomy is locked at genus level. The exact species has not been determined.',
    mixedTuna: 'Taxonomy is locked at the genus Thunnus spp. until expert verification.',
  },
  reviews: {
    title: 'Reviews & ratings',
    count: (n: number) => `${n} ${n === 1 ? 'review' : 'reviews'}`,
    intro: 'From other buyers who have used this fish. Not verified knowledge.',
    empty: 'No reviews for this fish yet.',
    substitute: 'Works as a substitute',
    rated: (value: string) => `Rated ${value} out of 5`,
  },
  qr: {
    title: 'Pelagis QR',
    print: 'Print card',
    copy: 'Copy URL',
    copied: 'Copied',
    url: 'URL',
    scan: 'Scan to explore Pelagis',
    codeFor: (name: string) => `QR code for ${name}`,
    cardTitle: 'Fish Knowledge Card',
    taste: 'Taste',
    texture: 'Texture',
    protein: 'Protein / 100 g',
    photoCredit: (source: string) => `Photo: ${source}`,
  },
  shell: {
    nav: 'Primary',
    navPhone: 'Primary, phone',
    signIn: 'Sign in',
    signOut: 'Sign out',
    signOutFailed: 'Could not sign out. Check your connection and try again.',
    toDark: 'Switch to dark theme',
    toLight: 'Switch to light theme',
    close: 'Close',
    roles: { operator: 'Operator', buyer: 'Buyer' } as Record<string, string>,
  },
  account: {
    title: 'Account',
    name: 'Name',
    role: 'Role',
    username: 'Username',
    roles: { operator: 'Fisher / landing-site operator', buyer: 'Business buyer' } as Record<string, string>,
  },
  prediction: {
    high: 'High',
    medium: 'Medium',
    low: 'Needs checking',
    choose: 'Choose the species',
    notListed: 'Species not listed',
    confirm: 'Confirm',
    chooseAll: 'Choose from all species',
  },
  notFound: {
    title: 'Page not found',
    body: 'This page does not exist, or the lot is no longer available. Go back to your lots.',
    action: 'Open my lots',
  },
}

export type SharedStrings = typeof EN

const ID: SharedStrings = {
  lot: {
    matched: 'Cocok untuk Anda',
    live: 'Berlangsung',
    ended: 'Selesai',
    batch: (index, size) => `Lot ${index} dari ${size}`,
  },
  bids: {
    empty: 'Belum ada bid di lot ini.',
    highest: 'Tertinggi',
    you: 'Anda',
    bidder: (n) => `Penawar ${n}`,
  },
  match: {
    heading: 'Kenapa lot ini cocok',
    intro: 'Dibandingkan dengan profil belanja Anda: lokasi, jenis usaha, pengolahan, rasa dan tekstur, harga, dan jumlah.',
    met: (met, total) => `${met} dari ${total} kriteria terpenuhi`,
    metPrefix: 'Terpenuhi: ',
    notMetPrefix: 'Belum terpenuhi: ',
  },
  species: {
    verified: 'Terverifikasi',
    photoOf: (name) => `Foto ${name}`,
    illustrationFor: (name) => `Ilustrasi untuk ${name}`,
  },
  card: {
    verified: 'Informasi terverifikasi',
    sample: 'Kartu contoh',
    reference: 'Catatan referensi Pelagis',
    unavailable: 'Informasi belum tersedia',
    taste: 'Rasa',
    texture: 'Tekstur',
    suitableFor: 'Cocok untuk',
    substitutes: 'Ikan pengganti',
    buyers: 'Calon pembeli',
    protein: 'Protein per 100 g',
    noProtein: 'Belum ada data bersumber',
    noEvidence: 'Belum ada bukti terverifikasi',
    sameGenus: ' (spesies lain dari genus yang sama)',
    physicalTraits: 'Ciri fisik',
    commercialUses: 'Kegunaan untuk usaha',
    limitations: 'Keterbatasan',
    sources: 'Sumber',
    moreSources: (n) => `${n} sumber lain`,
  },
  taxonomy: {
    reviewRequired: 'Nama ilmiahnya masih perlu diperiksa ahli. Spesies ikan ini belum pasti.',
    ambiguous: 'Nama ini dipakai untuk lebih dari satu spesies. Ahli masih perlu memastikannya.',
    mixed: 'Ikan ini baru dikenali sampai tingkat genus. Spesies tepatnya belum ditentukan.',
    mixedTuna: 'Ikan ini baru dikenali sebagai genus Thunnus spp. Ahli masih perlu memastikan spesiesnya.',
  },
  reviews: {
    title: 'Ulasan dan rating',
    count: (n) => `${n} ulasan`,
    intro: 'Dari pembeli lain yang pernah memakai ikan ini. Isinya belum diverifikasi.',
    empty: 'Belum ada ulasan untuk ikan ini.',
    substitute: 'Bisa jadi ikan pengganti',
    rated: (value) => `Rating ${value} dari 5`,
  },
  qr: {
    title: 'QR Pelagis',
    print: 'Cetak kartu',
    copy: 'Salin tautan',
    copied: 'Tersalin',
    url: 'Tautan',
    scan: 'Pindai untuk melihat di Pelagis',
    codeFor: (name) => `Kode QR untuk ${name}`,
    cardTitle: 'Kartu Ikan',
    taste: 'Rasa',
    texture: 'Tekstur',
    protein: 'Protein / 100 g',
    photoCredit: (source) => `Foto: ${source}`,
  },
  shell: {
    nav: 'Menu utama',
    navPhone: 'Menu utama, ponsel',
    signIn: 'Masuk',
    signOut: 'Keluar',
    signOutFailed: 'Belum berhasil keluar. Periksa koneksi lalu coba lagi.',
    toDark: 'Ganti ke tema gelap',
    toLight: 'Ganti ke tema terang',
    close: 'Tutup',
    roles: { operator: 'Operator', buyer: 'Pembeli' },
  },
  account: {
    title: 'Akun',
    name: 'Nama',
    role: 'Peran',
    username: 'Username',
    roles: { operator: 'Nelayan atau petugas pelelangan', buyer: 'Pembeli untuk usaha' },
  },
  prediction: {
    high: 'Tinggi',
    medium: 'Sedang',
    low: 'Perlu dicek',
    choose: 'Pilih jenis ikan',
    notListed: 'Jenis ikan tidak ada di daftar',
    confirm: 'Pastikan jenis ikan',
    chooseAll: 'Pilih dari semua jenis ikan',
  },
  notFound: {
    title: 'Halaman tidak ditemukan',
    body: 'Alamat ini salah, atau lotnya sudah tidak ada. Pilih lot lain di Marketplace.',
    action: 'Buka Marketplace',
  },
}

export const SHARED: Record<Lang, SharedStrings> = { en: EN, id: ID }
