/**
 * Every string on the landing page, in Indonesian. Wording follows
 * docs/writing-style.md: no promotional words, and only figures the app can
 * back up.
 */
export const LANDING = {
  description: 'Pelagis mengenali jenis ikan hasil tangkapan dan mempertemukannya dengan pembeli lewat lelang.',

  nav: {
    label: 'Menu utama',
    labelPhone: 'Menu utama, ponsel',
    openMenu: 'Buka menu',
    closeMenu: 'Tutup menu',
    gap: 'Masalahnya',
    flow: 'Alurnya',
    buyers: 'Pembeli',
    operators: 'Petugas pelelangan',
    identification: 'Pengenalan ikan',
    cards: 'Kartu ikan',
    marketplace: 'Marketplace',
    profile: 'Profil belanja',
    operatorApp: 'Aplikasi petugas',
    signIn: 'Masuk',
  },

  signInOrRegister: 'Masuk atau daftar',
  openMarketplace: 'Buka Marketplace',

  hero: {
    title: 'Temukan nilai di balik hasil laut',
    body: 'Pelagis mengenali jenis ikan, menjelaskan kegunaannya, dan mencarikan pembeli yang membutuhkannya.',
    seeFlow: 'Lihat alurnya',
  },

  gap: {
    title: 'Kapal mendaratkan banyak jenis ikan. Pembeli hanya memesan beberapa.',
    figures: [
      { value: '100 km', caption: 'jangkauan lot dari lokasi pembeli' },
      { value: '11', caption: 'spesies yang bisa dikenali' },
      { value: '1 foto', caption: 'untuk mengenali jenis ikan' },
    ],
  },

  flow: {
    label: 'Cara kerja Pelagis',
    eyebrow: 'ALURNYA',
    title: 'Delapan langkah dari kapal ke pembeli.',
    steps: [
      { verb: 'Tangkap', line: 'Kapal mendarat. Hasil tangkapan dikelompokkan menurut jenis dan ukuran.' },
      { verb: 'Kenali', line: 'Dari satu foto, model menebak jenis ikan dan menunjukkan tingkat keyakinannya.' },
      { verb: 'Pastikan', line: 'Petugas memastikan atau memperbaiki tebakan itu. Tanpa langkah ini, lot tidak terbit.' },
      { verb: 'Jelaskan', line: 'Kartu ikan disusun dari sumber yang tercantum di kartunya.' },
      { verb: 'Terbitkan', line: 'Jumlah, ukuran, harga awal, dan tempat pendaratan menjadi lot yang dilelang.' },
      { verb: 'Cocokkan', line: 'Pembeli melihat lot yang cocok dengan kebutuhan, harga, dan jaraknya.' },
      { verb: 'Pasang bid', line: 'Pembeli memasang bid per kilogram sampai lelang selesai.' },
      { verb: 'QR Pelagis', line: 'Pemenang mencetak kartu berisi informasi ikan untuk pelanggannya.' },
    ],
  },

  identify: {
    title: 'Model mengusulkan. Orang yang memutuskan.',
    body: 'Lot baru terbit setelah petugas memastikan jenis ikannya di tempat pendaratan.',
    confirmed: (name: string) => `Dipastikan sebagai ${name}.`,
  },

  match: {
    eyebrow: 'KENAPA COCOK',
    title: 'Kebutuhan Anda, lot yang tersedia, lalu alasannya.',
  },

  knowledge: {
    title: 'Yang bisa dibaca pelanggan dari kode QR.',
    tasteTitle: 'Rasa dan tekstur',
    taste: 'Gurih dan tidak terlalu berminyak. Padat, dengan serat halus.',
    cookingTitle: 'Olahan',
    cooking: 'Loin segar, dibakar, dikukus.',
    usesTitle: 'Kegunaan untuk usaha',
    uses: 'Fillet. Steak. Restoran.',
    substitutesTitle: 'Ikan pengganti',
    substitutes: 'Kembung. Tuna.',
    sourcesTitle: 'Sumber',
    sources: '1 sumber terverifikasi',
  },

  close: {
    title: 'Setiap tangkapan sudah punya nilai. Pelagis membuatnya mudah dibaca.',
  },

  footer: {
    about: 'Pengenalan jenis ikan, kartu ikan bersumber, dan lelang untuk hasil tangkapan yang baru didaratkan.',
    product: 'Produk',
    page: 'Halaman ini',
  },
}
