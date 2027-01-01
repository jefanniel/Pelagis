# Fish card source review

Checked against the saved source pages with AI assistance, approved by Jefanniel Nathan Marasabessy, 2 January 2027.

That covers the 50 rows below and nothing else. They are in
`apps/main_api/services/approved_cards.py`, which the demo cards and the fallback card read. Every other
claim that was put forward was dropped.

**No saved page for 8 rows:** TG3, TG5, TG8, TG12, TN1, TN5, TN12, BD4. They cite three pages: Spanish Mackerel
and Yellowfin Tuna at Sydney Fish Market, and the Marinade article. The live pages were opened on 2 January 2027
with AI assistance, and the text matches.

**KB2 was marked OK by mistake and is not used.** It was put forward for kembung as *Rastrelliger faughni*, but
its quote is from the *R. kanagurta* entry in the FAO catalogue. The kembung card is about *R. faughni* only, so
KB7, which is about *R. kanagurta*, is not used either.

A card part without a row here shows "Catatan Pelagis, belum bersumber". Gembolo has no approved row, because
the link between that market name and a species was not confirmed.

## The earlier record

`artifacts/knowledge_sources/review/` held a record that says all 56 corpus sources were reviewed on
26 September 2026. That review could not be confirmed, so nothing here relies on it. The file is kept,
unchanged, as `approval-2026-09-26-unconfirmed.json`.

Cards that the model writes when a lot is published use the corpus loaded into the database. They are not
covered by this review.

## Approved rows

### Tenggiri

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| TG1 | Safety warning | Racun mirip ciguatoxin pernah ditemukan pada daging S. commerson dari pantai timur Queensland, Australia. | [FishBase: Scomberomorus commerson](https://www.fishbase.se/summary/Scomberomorus-commerson.html) |
| TG2 | Physical traits | Sirip punggung S. commerson memiliki 15 sampai 18 duri. | [FishBase: Scomberomorus commerson](https://www.fishbase.se/summary/Scomberomorus-commerson.html) |
| TG3 | Taste | Rasa S. commerson kuat dan khas ikan. Kandungan minyaknya sedang sampai sangat tinggi. | [Sydney Fish Market: Spanish Mackerel](https://www.sydneyfishmarket.com.au/species/spanish-mackerel/) |
| TG5 | Texture | Daging S. commerson padat dan agak kering. Durinya sedikit dan mudah dilepas. | [Sydney Fish Market: Spanish Mackerel](https://www.sydneyfishmarket.com.au/species/spanish-mackerel/) |
| TG8 | Texture | Kulitnya tipis dan bisa dimakan. | [Sydney Fish Market: Spanish Mackerel](https://www.sydneyfishmarket.com.au/species/spanish-mackerel/) |
| TG10 | Processing | S. commerson terutama dijual segar. Ikan ini juga dikeringkan dan diasinkan, dibekukan, diasap, dikalengkan, atau dibuat menjadi bakso ikan. | [FishBase: Scomberomorus commerson](https://www.fishbase.se/summary/Scomberomorus-commerson.html) |
| TG12 | Substitutes | Menurut Sydney Fish Market, pengganti S. commerson adalah mackerel lain, bonito, marlin, ikan pedang, dan tuna. | [Sydney Fish Market: Spanish Mackerel](https://www.sydneyfishmarket.com.au/species/spanish-mackerel/) |

### Tuna

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| TN1 | Safety warning | Pilih ikan kelas sashimi jika disajikan mentah atau setengah matang. | [Sydney Fish Market: Yellowfin Tuna](https://www.sydneyfishmarket.com.au/species/yellowfin-tuna/) |
| TN2 | Physical traits | Tuna sirip kuning (Thunnus albacares) berbentuk seperti torpedo. Punggungnya biru tua metalik, perutnya kuning sampai perak. Sirip punggung, sirip dubur, dan sirip kecilnya kuning cerah. | [NOAA Fisheries: Pacific Yellowfin Tuna](https://www.fisheries.noaa.gov/species/pacific-yellowfin-tuna) |
| TN4 | Taste | Tuna sirip kuning terasa ringan dan seperti daging. | [NOAA Fisheries: Pacific Yellowfin Tuna](https://www.fisheries.noaa.gov/species/pacific-yellowfin-tuna) |
| TN6 | Texture | Daging tuna sirip kuning padat dan lembap, dengan serpihan besar. | [NOAA Fisheries: Pacific Yellowfin Tuna](https://www.fisheries.noaa.gov/species/pacific-yellowfin-tuna) |
| TN5 | Texture | Setelah dimasak, dagingnya cokelat krem dan durinya sangat sedikit. | [Sydney Fish Market: Yellowfin Tuna](https://www.sydneyfishmarket.com.au/species/yellowfin-tuna/) |
| TN7 | Processing | Tuna sirip kuning dijual segar, beku, kalengan, atau diasap. Nilainya tinggi untuk sashimi. | [FishBase: Thunnus albacares](https://www.fishbase.se/summary/Thunnus-albacares.html) |
| TN9 | Processing | Albacore (Thunnus alalunga) dijual segar, diasap, dibekukan, atau dikalengkan. | [FishBase: Thunnus alalunga](https://www.fishbase.se/summary/Thunnus-alalunga.html) |
| TN11 | Substitutes | Di Jepang, tuna mata besar (Thunnus obesus) diolah menjadi sashimi sebagai pengganti tuna sirip biru. | [FAO: Scombrids of the World](https://www.vliz.be/imisdocs/publications/307984.pdf) |
| TN12 | Substitutes | Menurut Sydney Fish Market, pengganti tuna sirip kuning adalah salmon Atlantik, marlin, mackerel, ikan pedang, tuna lain, dan yellowtail kingfish. | [Sydney Fish Market: Yellowfin Tuna](https://www.sydneyfishmarket.com.au/species/yellowfin-tuna/) |

### Kembung

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| KB1 | Physical traits | Ada bercak hitam di belakang pangkal sirip dada. Perutnya perak kekuningan. | [FishBase: Rastrelliger faughni](https://www.fishbase.se/summary/Rastrelliger-faughni.html) |
| KB3 | Physical traits | Ada 2 sampai 6 bercak besar di pangkal sirip punggung pertama. | [FishBase: Rastrelliger faughni](https://www.fishbase.se/summary/Rastrelliger-faughni.html) |

### Bandeng

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| BD2 | Physical traits | Badannya memanjang dan agak pipih. Mulutnya kecil dan tidak bergigi. Punggungnya hijau zaitun, sisinya perak, dan sirip ekornya bercabang dalam. Panjang standarnya tercatat sampai 180 cm dan beratnya sampai 14 kg. | [FishBase: Chanos chanos](https://www.fishbase.se/summary/Chanos-chanos.html) |
| BD1 | Texture | Banyak duri. | [FAO: Chanos chanos (Milkfish)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_milkfish.htm) |
| BD4 | Processing | Bandeng presto adalah produk yang dikenal dari Kabupaten Pati, Jawa Tengah. | [Marinade: Karakteristik Proses Pengolahan Bandeng Presto di Kabupaten Pati](https://doi.org/10.31629/marinade.v5i02.4962) |
| BD5 | Processing | Bandeng budidaya berukuran 200 sampai 400 g sebagian besar dijual segar atau didinginkan, utuh atau tanpa duri. Ada juga yang dibekukan atau diasap. | [FAO: Chanos chanos (Milkfish)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_milkfish.htm) |
| BD6 | Processing | Olahan lainnya adalah bandeng kering, dimarinasi, difermentasi dengan beras, dan dikalengkan atau dibotolkan. Di Filipina, bagian perut dan punggungnya dijual beku. | [FAO: Chanos chanos (Milkfish)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_milkfish.htm) |
| BD7 | Commercial uses | Sangat komersial sebagai ikan tangkapan, dan juga dibudidayakan. | [FishBase: Chanos chanos](https://www.fishbase.se/summary/Chanos-chanos.html) |
| BD8 | Commercial uses | Produsen bandeng biasanya menjual lewat koperasi, pialang, penyalur, pengepul, atau pedagang grosir. Produk ikan umumnya dijual lewat pasar lelang. | [FAO: Chanos chanos (Milkfish)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_milkfish.htm) |
| BD9 | Commercial uses | Bandeng diekspor dalam bentuk beku, kering, kalengan, asap, atau dimarinasi. | [FAO: Chanos chanos (Milkfish)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_milkfish.htm) |

### Gulamah

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| GL1 | Physical traits | Johnius trachycephalus berukuran kecil, dengan panjang standar sampai 13 cm. Ikan ini tersebar di Thailand, Sumatra, dan Borneo. | [FishBase: Johnius trachycephalus](https://www.fishbase.se/summary/Johnius-trachycephalus.html) |
| GL2 | Physical traits | Hidup di perairan pantai dangkal, muara, dan sungai. | [FishBase: Johnius trachycephalus](https://www.fishbase.se/summary/Johnius-trachycephalus.html) |
| GL4 | Texture | Dagingnya relatif tebal. | [Manfish Journal: Studi Potensi Ikan Gulamah Sebagai Bahan Baku Surimi](https://doi.org/10.31573/manfish.v2i3.489) |
| GL6 | Processing | Diolah menjadi ikan asin, misalnya di Kabupaten Langkat, Sumatera Utara. | [Coastal and Ocean Journal: Business Analysis of Gulamah Salted Fish in Perlis, Langkat](https://doi.org/10.29244/coj.5.1.1-8) |
| GL7 | Commercial uses | Baru tahap penelitian: dagingnya sebagai bahan baku surimi dan olahan daging ikan. | [Manfish Journal: Studi Potensi Ikan Gulamah Sebagai Bahan Baku Surimi](https://doi.org/10.31573/manfish.v2i3.489) |
| GL8 | Commercial uses | Baru tahap penelitian: gelatin dari tulangnya untuk permen jeli. | [Journal of Pharmaceutical and Sciences: Isolasi Gelatin dari Tulang Ikan Gulamah](https://doi.org/10.36490/journal-jps.com.v8i2.936) |

### Kuniran

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| KN1 | Physical traits | Upeneus moluccensis memiliki satu garis kuning atau emas dari mata sampai pangkal atas sirip ekor. Sungutnya putih dan sirip ekornya bergaris merah. | [FishBase: Upeneus moluccensis](https://www.fishbase.se/summary/Upeneus-moluccensis.html) |
| KN2 | Physical traits | Panjang totalnya umumnya 18 cm, paling panjang 22,5 cm. Ikan ini hidup berkelompok di perairan pesisir berdasar lumpur. | [FishBase: Upeneus moluccensis](https://www.fishbase.se/summary/Upeneus-moluccensis.html) |
| KN5 | Commercial uses | Ikan konsumsi komersial yang dijual segar di pasar. | [FishBase: Upeneus moluccensis](https://www.fishbase.se/summary/Upeneus-moluccensis.html) |
| KN6 | Commercial uses | Telurnya juga bernilai. | [FishBase: Upeneus moluccensis](https://www.fishbase.se/summary/Upeneus-moluccensis.html) |

### Mujair

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| MJ2 | Texture | Filet tanpa duri kecil. | [FishBase: Oreochromis mossambicus](https://www.fishbase.se/summary/Oreochromis-mossambicus.html) |

### Senangin

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| SN1 | Physical traits | Eleutheronema tetradactylum memiliki empat filamen dada yang terpisah. Ikan ini hidup di laut, air payau, dan air tawar di Indo-Pasifik. | [FishBase: Eleutheronema tetradactylum](https://www.fishbase.se/summary/Eleutheronema-tetradactylum.html) |
| SN2 | Physical traits | Panjang umumnya sekitar 50 cm. | [FishBase: Eleutheronema tetradactylum](https://www.fishbase.se/summary/Eleutheronema-tetradactylum.html) |
| SN3 | Taste | Dinilai sangat enak dimakan, menurut pemerintah Australia Barat. | [Government of Western Australia: Fact Sheet: Blue Threadfin](https://marinewaters.fish.wa.gov.au/resource/fact-sheet-blue-threadfin/?pdf_export=1) |
| SN6 | Processing | Dijual segar, beku, dikeringkan, atau diasinkan. | [FishBase: Eleutheronema tetradactylum](https://www.fishbase.se/summary/Eleutheronema-tetradactylum.html) |
| SN7 | Commercial uses | Sangat komersial. | [FishBase: Eleutheronema tetradactylum](https://www.fishbase.se/summary/Eleutheronema-tetradactylum.html) |
| SN8 | Commercial uses | Salah satu ikan tangkapan terpenting di Kuwait, India, Thailand, Vietnam, Malaysia, Singapura, dan Indonesia. Di perairan Australia, ikan ini juga penting untuk memancing olahraga. | [FAO: Threadfins of the World](https://www.fao.org/4/y5398e/y5398e03.pdf) |

### Nila

| Row | Card part | Text | Source |
| --- | --- | --- | --- |
| NL1 | Physical traits | Badannya besar dan tinggi, dengan kepala yang relatif kecil. | [FishBase: Oreochromis niloticus](https://www.fishbase.se/summary/Oreochromis-niloticus.html) |
| NL2 | Physical traits | Sirip ekornya bergaris tegak teratur sejak kecil sampai dewasa. | [FishBase: Oreochromis niloticus](https://www.fishbase.se/summary/Oreochromis-niloticus.html) |
| NL3 | Taste | Filetnya terasa enak dan ringan. | [FAO: Oreochromis niloticus (Nile tilapia)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm) |
| NL4 | Processing | Filet tanpa kulit, dengan hasil sekitar 33 persen dari berat ikan. | [FAO: Oreochromis niloticus (Nile tilapia)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm) |
| NL6 | Processing | Filet dijual segar atau beku, dengan atau tanpa kulit, dibekukan satuan, diasap, atau berkelas sashimi. | [FAO: Oreochromis niloticus (Nile tilapia)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm) |
| NL7 | Processing | Ikan utuh atau yang sudah dibuang isi perutnya juga dijual. | [FAO: Oreochromis niloticus (Nile tilapia)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm) |
| NL8 | Commercial uses | Semua jenis tilapia, termasuk nila, adalah kelompok ikan budidaya terpenting kedua setelah ikan mas dan yang paling luas dibudidayakan. | [FAO: Oreochromis niloticus (Nile tilapia)](https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm) |
