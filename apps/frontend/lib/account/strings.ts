/**
 * The sign-in and registration form, in Indonesian for everyone: nobody's role
 * is known before they sign in. The signed-in account page is in the reader's
 * language and lives in lib/strings/shared.ts.
 *
 * Wording follows docs/writing-style.md.
 */
export const ACCOUNT = {
  title: 'Selamat datang di Pelagis',
  intro: 'Masuk untuk memasang bid pada ikan yang baru didaratkan, atau untuk menerbitkan dan mengelola lelang.',
  tabs: 'Akun',
  signIn: 'Masuk',
  register: 'Buat akun',
  loading: 'Memuat',

  name: 'Nama Anda',
  username: 'Username',
  usernameHelp: 'Huruf kecil, angka, dan garis bawah.',
  password: 'Kata sandi',
  passwordHelp: (min: number) => `Minimal ${min} karakter.`,
  showPassword: 'Tampilkan kata sandi',

  roleTitle: 'Daftar sebagai',
  roles: {
    operator: {
      label: 'Petugas pelelangan',
      blurb: 'Memotret hasil tangkapan, memastikan jenis ikannya, dan membuka lelang.',
    },
    buyer: {
      label: 'Pembeli untuk usaha',
      blurb: 'Mencari lot yang cocok untuk usaha dan memasang bid.',
    },
  },

  demo: {
    toggle: 'Pakai akun demo',
    intro: 'Akun umum untuk mencoba Pelagis, dengan kata sandi',
    warning: 'Siapa pun bisa masuk ke akun ini. Jangan isi data asli.',
    /** The default of PELAGIS_DEMO_RESET_AT; change both together. */
    resetNotice: 'Data demo dikembalikan ke awal setiap hari pukul 03.00 WIB.',
    signInAs: (name: string, role: string) => `Masuk sebagai ${name} (${role})`,
    operatorRole: 'Operator',
    operatorBlurb: 'Mengenali hasil tangkapan dan menerbitkan lot.',
    buyerRole: 'Pembeli',
    buyerBlurb: 'Melihat lelang, memasang bid, dan menulis ulasan.',
  },

  errors: {
    wrong: 'Username atau kata sandi salah. Periksa lalu coba lagi.',
    invalid: 'Ada isian yang tidak diterima. Periksa lalu coba lagi.',
    offline: 'Tidak ada koneksi. Periksa jaringan lalu coba lagi.',
    timeout: 'Pelagis terlalu lama menjawab. Coba lagi.',
    failed: 'Belum berhasil. Coba lagi.',
    taken: 'Username itu sudah dipakai. Pilih yang lain.',
    usernameRequired: 'Isi username Anda.',
    passwordRequired: 'Isi kata sandi Anda.',
    nameRequired: 'Isi nama yang akan dilihat pembeli dan penjual.',
    usernameFormat: 'Tulis 3 sampai 32 karakter: huruf kecil, angka, dan garis bawah.',
    roleRequired: 'Pilih peran Anda di Pelagis.',
  },

  won: {
    title: 'Lot yang Anda menangkan',
    intro: 'Setiap lot yang Anda menangkan dilengkapi QR Pelagis: kartu ikan untuk dicetak dan dipajang bagi pelanggan Anda.',
    loadFailed: 'Lot yang Anda menangkan tidak bisa dimuat. Muat ulang halaman untuk mencoba lagi.',
    empty: 'Belum ada lot yang Anda menangkan. Cari lot di Pasar Lelang.',
    qr: 'Buka QR Pelagis',
  },
}
