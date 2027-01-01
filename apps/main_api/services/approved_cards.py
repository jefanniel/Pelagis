"""Card claims that a person approved, each with the source that supports it.

The demo cards state these instead of the uncited reference notes
(reference_cards.py). docs/card-review.md records the review: who approved which
rows and how they were checked.

A claim names the species or the country when its source covers only that.
"""

from dataclasses import dataclass

REVIEWED_AT = "2027-01-02T00:00:00+07:00"

# id -> (title, publisher, source type, url)
SOURCES: dict[str, tuple[str, str, str, str]] = {
    "fishbase_scomberomorus_commerson": ("Scomberomorus commerson", "FishBase", "species_summary", "https://www.fishbase.se/summary/Scomberomorus-commerson.html"),
    "sfm_spanish_mackerel": ("Spanish Mackerel", "Sydney Fish Market", "seafood_market_guide", "https://www.sydneyfishmarket.com.au/species/spanish-mackerel/"),
    "sfm_yellowfin_tuna": ("Yellowfin Tuna", "Sydney Fish Market", "seafood_market_guide", "https://www.sydneyfishmarket.com.au/species/yellowfin-tuna/"),
    "noaa_pacific_yellowfin": ("Pacific Yellowfin Tuna", "NOAA Fisheries", "government_species_profile", "https://www.fisheries.noaa.gov/species/pacific-yellowfin-tuna"),
    "fishbase_thunnus_albacares": ("Thunnus albacares", "FishBase", "species_summary", "https://www.fishbase.se/summary/Thunnus-albacares.html"),
    "fishbase_thunnus_alalunga": ("Thunnus alalunga", "FishBase", "species_summary", "https://www.fishbase.se/summary/Thunnus-alalunga.html"),
    "fao_scombrids_1983": ("Scombrids of the World", "FAO", "species_catalogue", "https://www.vliz.be/imisdocs/publications/307984.pdf"),
    "fishbase_rastrelliger_faughni": ("Rastrelliger faughni", "FishBase", "species_summary", "https://www.fishbase.se/summary/Rastrelliger-faughni.html"),
    "fao_en_milkfish": ("Chanos chanos (Milkfish)", "FAO", "species_fact_sheet", "https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_milkfish.htm"),
    "fishbase_chanos_chanos": ("Chanos chanos", "FishBase", "species_summary", "https://www.fishbase.se/summary/Chanos-chanos.html"),
    "marinade_4962": ("Karakteristik Proses Pengolahan Bandeng Presto di Kabupaten Pati", "Marinade", "journal_article", "https://doi.org/10.31629/marinade.v5i02.4962"),
    "fishbase_johnius_trachycephalus": ("Johnius trachycephalus", "FishBase", "species_summary", "https://www.fishbase.se/summary/Johnius-trachycephalus.html"),
    "manfish_2_3_489": ("Studi Potensi Ikan Gulamah Sebagai Bahan Baku Surimi", "Manfish Journal", "journal_article", "https://doi.org/10.31573/manfish.v2i3.489"),
    "coj_5_1_1": ("Business Analysis of Gulamah Salted Fish in Perlis, Langkat", "Coastal and Ocean Journal", "journal_article", "https://doi.org/10.29244/coj.5.1.1-8"),
    "jps_8_2_936": ("Isolasi Gelatin dari Tulang Ikan Gulamah", "Journal of Pharmaceutical and Sciences", "journal_article", "https://doi.org/10.36490/journal-jps.com.v8i2.936"),
    "fishbase_upeneus_moluccensis": ("Upeneus moluccensis", "FishBase", "species_summary", "https://www.fishbase.se/summary/Upeneus-moluccensis.html"),
    "fishbase_oreochromis_mossambicus": ("Oreochromis mossambicus", "FishBase", "species_summary", "https://www.fishbase.se/summary/Oreochromis-mossambicus.html"),
    "fishbase_eleutheronema_tetradactylum": ("Eleutheronema tetradactylum", "FishBase", "species_summary", "https://www.fishbase.se/summary/Eleutheronema-tetradactylum.html"),
    "wa_fact_sheet_blue_threadfin": ("Fact Sheet: Blue Threadfin", "Government of Western Australia", "fact_sheet", "https://marinewaters.fish.wa.gov.au/resource/fact-sheet-blue-threadfin/?pdf_export=1"),
    "fao_threadfins_2004": ("Threadfins of the World", "FAO", "species_catalogue", "https://www.fao.org/4/y5398e/y5398e03.pdf"),
    "fishbase_oreochromis_niloticus": ("Oreochromis niloticus", "FishBase", "species_summary", "https://www.fishbase.se/summary/Oreochromis-niloticus.html"),
    "fao_en_niletilapia": ("Oreochromis niloticus (Nile tilapia)", "FAO", "species_fact_sheet", "https://www.fao.org/fishery/docs/CDrom/aquaculture/I1129m/file/en/en_niletilapia.htm"),
}


@dataclass(frozen=True)
class ApprovedClaim:
    row: str  # the row id in docs/card-review.md
    field: str  # a KnowledgeCard field
    text: str
    source_id: str


_PHYSICAL, _TASTE, _TEXTURE, _PROCESSING, _USES, _SUBSTITUTES, _SAFETY = (
    "physical_characteristics", "taste", "texture", "processing_methods", "commercial_uses",
    "similar_or_substitute_species", "safety_warnings")

# Gembolo has none: no source ties the market name to one species.
APPROVED: dict[str, tuple[ApprovedClaim, ...]] = {label: tuple(ApprovedClaim(*row) for row in rows) for label, rows in {
    "tenggiri": [
        ("TG1", _SAFETY, "Racun mirip ciguatoxin pernah ditemukan pada daging S. commerson dari pantai timur Queensland, Australia.", "fishbase_scomberomorus_commerson"),
        ("TG2", _PHYSICAL, "Sirip punggung S. commerson memiliki 15 sampai 18 duri.", "fishbase_scomberomorus_commerson"),
        ("TG3", _TASTE, "Rasa S. commerson kuat dan khas ikan. Kandungan minyaknya sedang sampai sangat tinggi.", "sfm_spanish_mackerel"),
        ("TG5", _TEXTURE, "Daging S. commerson padat dan agak kering. Durinya sedikit dan mudah dilepas.", "sfm_spanish_mackerel"),
        ("TG8", _TEXTURE, "Kulitnya tipis dan bisa dimakan.", "sfm_spanish_mackerel"),
        ("TG10", _PROCESSING, "S. commerson terutama dijual segar. Ikan ini juga dikeringkan dan diasinkan, dibekukan, diasap, dikalengkan, atau dibuat menjadi bakso ikan.", "fishbase_scomberomorus_commerson"),
        ("TG12", _SUBSTITUTES, "Menurut Sydney Fish Market, pengganti S. commerson adalah mackerel lain, bonito, marlin, ikan pedang, dan tuna.", "sfm_spanish_mackerel"),
    ],
    "tuna": [
        ("TN1", _SAFETY, "Pilih ikan kelas sashimi jika disajikan mentah atau setengah matang.", "sfm_yellowfin_tuna"),
        ("TN2", _PHYSICAL, "Tuna sirip kuning (Thunnus albacares) berbentuk seperti torpedo. Punggungnya biru tua metalik, perutnya kuning sampai perak. Sirip punggung, sirip dubur, dan sirip kecilnya kuning cerah.", "noaa_pacific_yellowfin"),
        ("TN4", _TASTE, "Tuna sirip kuning terasa ringan dan seperti daging.", "noaa_pacific_yellowfin"),
        ("TN6", _TEXTURE, "Daging tuna sirip kuning padat dan lembap, dengan serpihan besar.", "noaa_pacific_yellowfin"),
        ("TN5", _TEXTURE, "Setelah dimasak, dagingnya cokelat krem dan durinya sangat sedikit.", "sfm_yellowfin_tuna"),
        ("TN7", _PROCESSING, "Tuna sirip kuning dijual segar, beku, kalengan, atau diasap. Nilainya tinggi untuk sashimi.", "fishbase_thunnus_albacares"),
        ("TN9", _PROCESSING, "Albacore (Thunnus alalunga) dijual segar, diasap, dibekukan, atau dikalengkan.", "fishbase_thunnus_alalunga"),
        ("TN11", _SUBSTITUTES, "Di Jepang, tuna mata besar (Thunnus obesus) diolah menjadi sashimi sebagai pengganti tuna sirip biru.", "fao_scombrids_1983"),
        ("TN12", _SUBSTITUTES, "Menurut Sydney Fish Market, pengganti tuna sirip kuning adalah salmon Atlantik, marlin, mackerel, ikan pedang, tuna lain, dan yellowtail kingfish.", "sfm_yellowfin_tuna"),
    ],
    "kembung": [
        ("KB1", _PHYSICAL, "Ada bercak hitam di belakang pangkal sirip dada. Perutnya perak kekuningan.", "fishbase_rastrelliger_faughni"),
        ("KB3", _PHYSICAL, "Ada 2 sampai 6 bercak besar di pangkal sirip punggung pertama.", "fishbase_rastrelliger_faughni"),
    ],
    "bandeng": [
        ("BD2", _PHYSICAL, "Badannya memanjang dan agak pipih. Mulutnya kecil dan tidak bergigi. Punggungnya hijau zaitun, sisinya perak, dan sirip ekornya bercabang dalam. Panjang standarnya tercatat sampai 180 cm dan beratnya sampai 14 kg.", "fishbase_chanos_chanos"),
        ("BD1", _TEXTURE, "Banyak duri.", "fao_en_milkfish"),
        ("BD4", _PROCESSING, "Bandeng presto adalah produk yang dikenal dari Kabupaten Pati, Jawa Tengah.", "marinade_4962"),
        ("BD5", _PROCESSING, "Bandeng budidaya berukuran 200 sampai 400 g sebagian besar dijual segar atau didinginkan, utuh atau tanpa duri. Ada juga yang dibekukan atau diasap.", "fao_en_milkfish"),
        ("BD6", _PROCESSING, "Olahan lainnya adalah bandeng kering, dimarinasi, difermentasi dengan beras, dan dikalengkan atau dibotolkan. Di Filipina, bagian perut dan punggungnya dijual beku.", "fao_en_milkfish"),
        ("BD7", _USES, "Sangat komersial sebagai ikan tangkapan, dan juga dibudidayakan.", "fishbase_chanos_chanos"),
        ("BD8", _USES, "Produsen bandeng biasanya menjual lewat koperasi, pialang, penyalur, pengepul, atau pedagang grosir. Produk ikan umumnya dijual lewat pasar lelang.", "fao_en_milkfish"),
        ("BD9", _USES, "Bandeng diekspor dalam bentuk beku, kering, kalengan, asap, atau dimarinasi.", "fao_en_milkfish"),
    ],
    "gulamah": [
        ("GL1", _PHYSICAL, "Johnius trachycephalus berukuran kecil, dengan panjang standar sampai 13 cm. Ikan ini tersebar di Thailand, Sumatra, dan Borneo.", "fishbase_johnius_trachycephalus"),
        ("GL2", _PHYSICAL, "Hidup di perairan pantai dangkal, muara, dan sungai.", "fishbase_johnius_trachycephalus"),
        ("GL4", _TEXTURE, "Dagingnya relatif tebal.", "manfish_2_3_489"),
        ("GL6", _PROCESSING, "Diolah menjadi ikan asin, misalnya di Kabupaten Langkat, Sumatera Utara.", "coj_5_1_1"),
        ("GL7", _USES, "Baru tahap penelitian: dagingnya sebagai bahan baku surimi dan olahan daging ikan.", "manfish_2_3_489"),
        ("GL8", _USES, "Baru tahap penelitian: gelatin dari tulangnya untuk permen jeli.", "jps_8_2_936"),
    ],
    "kuniran": [
        ("KN1", _PHYSICAL, "Upeneus moluccensis memiliki satu garis kuning atau emas dari mata sampai pangkal atas sirip ekor. Sungutnya putih dan sirip ekornya bergaris merah.", "fishbase_upeneus_moluccensis"),
        ("KN2", _PHYSICAL, "Panjang totalnya umumnya 18 cm, paling panjang 22,5 cm. Ikan ini hidup berkelompok di perairan pesisir berdasar lumpur.", "fishbase_upeneus_moluccensis"),
        ("KN5", _USES, "Ikan konsumsi komersial yang dijual segar di pasar.", "fishbase_upeneus_moluccensis"),
        ("KN6", _USES, "Telurnya juga bernilai.", "fishbase_upeneus_moluccensis"),
    ],
    "mujair": [
        ("MJ2", _TEXTURE, "Filet tanpa duri kecil.", "fishbase_oreochromis_mossambicus"),
    ],
    "senangin": [
        ("SN1", _PHYSICAL, "Eleutheronema tetradactylum memiliki empat filamen dada yang terpisah. Ikan ini hidup di laut, air payau, dan air tawar di Indo-Pasifik.", "fishbase_eleutheronema_tetradactylum"),
        ("SN2", _PHYSICAL, "Panjang umumnya sekitar 50 cm.", "fishbase_eleutheronema_tetradactylum"),
        ("SN3", _TASTE, "Dinilai sangat enak dimakan, menurut pemerintah Australia Barat.", "wa_fact_sheet_blue_threadfin"),
        ("SN6", _PROCESSING, "Dijual segar, beku, dikeringkan, atau diasinkan.", "fishbase_eleutheronema_tetradactylum"),
        ("SN7", _USES, "Sangat komersial.", "fishbase_eleutheronema_tetradactylum"),
        ("SN8", _USES, "Salah satu ikan tangkapan terpenting di Kuwait, India, Thailand, Vietnam, Malaysia, Singapura, dan Indonesia. Di perairan Australia, ikan ini juga penting untuk memancing olahraga.", "fao_threadfins_2004"),
    ],
    "nila": [
        ("NL1", _PHYSICAL, "Badannya besar dan tinggi, dengan kepala yang relatif kecil.", "fishbase_oreochromis_niloticus"),
        ("NL2", _PHYSICAL, "Sirip ekornya bergaris tegak teratur sejak kecil sampai dewasa.", "fishbase_oreochromis_niloticus"),
        ("NL3", _TASTE, "Filetnya terasa enak dan ringan.", "fao_en_niletilapia"),
        ("NL4", _PROCESSING, "Filet tanpa kulit, dengan hasil sekitar 33 persen dari berat ikan.", "fao_en_niletilapia"),
        ("NL6", _PROCESSING, "Filet dijual segar atau beku, dengan atau tanpa kulit, dibekukan satuan, diasap, atau berkelas sashimi.", "fao_en_niletilapia"),
        ("NL7", _PROCESSING, "Ikan utuh atau yang sudah dibuang isi perutnya juga dijual.", "fao_en_niletilapia"),
        ("NL8", _USES, "Semua jenis tilapia, termasuk nila, adalah kelompok ikan budidaya terpenting kedua setelah ikan mas dan yang paling luas dibudidayakan.", "fao_en_niletilapia"),
    ],
}.items()}


def source_metadata(source_id: str) -> dict:
    """The source in the shape of generation.SourceMetadata."""
    title, publisher, source_type, url = SOURCES[source_id]
    return {"source_id": source_id, "title": title, "source_type": source_type, "url": url, "publisher": publisher,
            "reviewed_at": REVIEWED_AT, "verification_status": "verified"}
