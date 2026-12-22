# Değerlendirme ve Toplu Bilgi Çıkarımı Raporu

Bu belge, 400 UYAP trafik kazası kararı üzerinde gerçekleştirilen **toplu LLM bilgi çıkarımı (`scripts/extract_batch.py`)**, **Leave-One-Out (LOO) sonuç tahmini (`outcome_eval`)** ve **retrieval deney karşılaştırması (`run_eval`)** sonuçlarını özetler.

> **Önemli metodoloji notu:**
> - Retrieval karşılaştırmasında kullanılan `data/eval/questions.jsonl` (28 senaryo) vektör (`pgvector` + Ollama `bge-m3`) ve sözcük (`pg_fts`) havuzlamasıyla otomatik oluşturulmuş **taslak (draft)** bir değerlendirme setidir; akademik raporlama öncesi alan uzmanı tarafından elle gözden geçirilip onaylanmalıdır.
> - `data/eval/` ve `data/interim/` klasörleri karar metninden türetildiği için Git'e alınmaz (`.gitignore`).

---

## 1. Toplu LLM Bilgi Çıkarımı (`qwen3:8b`)

Tüm 400 karar (`data/txt_dosyalar/karar_1.txt` – `karar_400.txt`) yerel Ollama `qwen3:8b` (`think=False`, yapılandırılmış JSON şema çıktısı) ile `scripts/extract_batch.py` üzerinden 3 aşamalı olarak (hatalı kararlarda `num_predict` artırılarak) işlendi ve `scripts/load_facts.py` ile PostgreSQL `extracted_facts` tablosuna yüklendi.

### Aşama Bazlı Çalıştırma Özeti

| Aşama | Kapsam | `num_predict` | İşlenen | Başarılı (`ok`) | Hata (`error`) | Kurtarma Oranı |
|---|---|---:|---:|---:|---:|---:|
| 1. Tur (ilk geçiş) | 400 karar | 2000 | 400 | 310 | 90 | %77,5 |
| 2. Tur (`--retry-errors`) | 90 hatalı karar | 4000 | 90 | 63 | 27 | **%70,0** |
| 3. Tur (`--retry-errors`) | 27 hatalı karar | 8000 | 27 | 14 | 13 | **%51,9** |
| **Toplam (Nihai)** | **400 karar** | — | — | **387 (%96,75)** | **13 (%3,25)** | — |

- **Veritabanına yüklenen (`extracted_facts`):** 400 karar (387 LLM çıkarımlı + 400 kural tabanlı sonuç).
- **Kalan 13 hatalı karar (`json çözülemedi`):** `karar_121`, `karar_127`, `karar_130`, `karar_173`, `karar_206`, `karar_217`, `karar_245`, `karar_280`, `karar_285`, `karar_296`, `karar_321`, `karar_359`, `karar_360`. Bu kararlarda kural tabanlı `outcome` bilgisi yine de veritabanına yüklüdür.

### Doğrulanmış Alan Doluluk Oranları (387 Başarılı Karar İçinde)

Tüm alanlar `src/trafikrag/extraction/validators.py` tarafından karar metnindeki birebir alıntıyla doğrulanır; dayanağı metinde bulunmayan değerler temizlenir.

| Alan | Dolu Karar | Oran (387 içinde) |
|---|---|---|
| En az 1 doğrulanmış kanıt alıntısı (`evidence`) | 375 | %96,9 |
| Sürekli maluliyet oranı (`disability_rate`) | 273 | %70,5 |
| Davalı kusur oranı (`defendant_fault`) | 238 | %61,5 |
| Davacı kusur oranı (`plaintiff_fault`) | 213 | %55,0 |
| Yaralanma türü (`injury_type`) | 203 | %52,5 |
| En az 1 hükmedilen kalem (`awarded_items`) | 166 | %42,9 |

**Hükmedilen kalem dağılımı (166 karar):** `surekli_isgoremezlik` (84), `manevi_tazminat` (83), `gecici_isgoremezlik` (56), `diger` (20), `tedavi_gideri` (19), `bakici_gideri` (18).

**Kural tabanlı sonuç (`outcome`) dağılımı (400 kararın tamamı):** `kismen_kabul` (139), `istinaf_reddi` (83), `belirsiz` (81), `kabul` (62), `ret` (32), `kaldirma` (2), `bozma` (1).

---

## 2. Leave-One-Out (LOO) Sonuç Tahmini (`outcome_eval`)

`scripts/build_eval_set.py` ile `data/interim/decisions.jsonl` üzerinden **214 ilk derece kararı** için LOO değerlendirme seti üretildi (`kismen_kabul: 129`, `kabul: 55`, `ret: 30`; çoğunluk sınıfı taban çizgisi: **0,6028**, dengeli doğruluk tabanı: **0,3333**).

Her sorgu için kendi kararı hariç en yakın `k=5` komşu kararın çoğunluk oyuyla sonuç tahmin edildi:

| Konfigürasyon | Doğruluk (`accuracy`) | Dengeli Doğruluk (`balanced_acc`) | Recall (`kabul`) | Recall (`kismen_kabul`) | Recall (`ret`) |
|---|---:|---:|---:|---:|---:|
| Çoğunluk Taban Çizgisi (`kismen_kabul`) | 0,6028 | 0,3333 | 0,0000 | 1,0000 | 0,0000 |
| **BM25** (bellek içi, bölüm bazlı) | 0,6168 | **0,4482** | 0,3818 | 0,8295 | **0,1333** |
| **`b_section_chunks`** (Ollama `bge-m3`, vektör) | 0,5981 | 0,4243 | **0,4000** | 0,8062 | 0,0667 |
| **`c_hybrid`** (Ollama `bge-m3` + `pg_fts`, RRF) | **0,6355** | 0,3947 | 0,1818 | **0,9690** | 0,0333 |
| **`e_boost`** (reranker yok, hibrit + boost) | **0,6355** | 0,3947 | 0,1818 | **0,9690** | 0,0333 |

### Bulgular
- **`c_hybrid` (RRF)** ham doğrulukta (`0,6355`) çoğunluk tabanını (`0,6028`) geçmektedir.
- Ancak veri setindeki sınıf dengesizliği (`kismen_kabul` %60,3, `ret` %14,0) nedeniyle komşu oylaması çoğunluk sınıfına kaymakta, azınlık sınıfı (`ret`) recall'u düşük kalmaktadır.
- Bu sonuç, uygulamanın mimari ilkesini destekler: **sistem kesin kazanma/kaybetme tahmini üretmemeli**, bunun yerine benzer ilk derece kararlarındaki gözlenen dağılımı ve Wilson %95 güven aralığını şeffaf biçimde göstermelidir.
- `e_boost` sonucunun `c_hybrid` ile aynı çıkmasının nedeni, `outcome_loo.jsonl` sorularında `case_type` alanı bulunmaması ve havuzun tamamının ilk derece kararlarından oluşmasıdır.

---

## 3. Retrieval Deney Karşılaştırması (`run_eval`, `k=8`)

PostgreSQL veritabanı (`400` karar, `3.883` bölüm bazlı parça, Ollama `bge-m3` 1024-boyut gömme + `pg_fts` tam metin indeksi) üzerinde **28 gerçekçi trafik kazası senaryosu** (`data/eval/questions.jsonl`, taslak) ile `k=8` ölçümü yapıldı.

| Deney / Mod | `Hit@8` | `MRR@8` | `NDCG@8` | Ort. Gecikme (ms) | p95 Gecikme (ms) |
|---|---:|---:|---:|---:|---:|
| **`c_hybrid`** (Ollama `bge-m3` + `pg_fts`, RRF, `top_k=30 → 8`) | 1,0000 | 0,7810 | **0,7762** | 2177,0 | 2200,2 |
| **`e_boost`** (reranker yok, hibrit RRF + konu/mahkeme boost) | 1,0000 | 0,7512 | 0,7418 | 2175,0 | 2198,0 |
| **`lexical_pg_fts_only`** (yalnızca PostgreSQL FTS) | 1,0000 | 1,0000* | 0,7124 | **42,2** | **59,4** |
| **`b_section_chunks`** (Ollama `bge-m3`, yalnızca vektör, `top_k=8`) | 1,0000 | 1,0000* | 0,7071 | 2127,5 | 2143,4 |

*\*Not: Taslak soru seti vektör ilk-2 ve sözcük ilk-2 adaylarının birleşimiyle havuzlandığı için tekil vektör ve tekil FTS modellerinin `MRR@8` değeri yapay olarak `1,0` görünmektedir. Asıl ayırt edici metrik, her iki sinyalden gelen ilgili kararları birlikte üst sıralara taşıma başarısını ölçen **`NDCG@8`** değeridir.*

### Çalıştırılamayan Deneyler ve Gerekçeleri
- **`a_naive` (`fixed_size`, 400 token):** Canlı PostgreSQL `chunks` tablosu `by_section` (3.883 parça) ile indekslenmiştir; `a_naive` için tüm 400 kararın ayrı sabit boyutlu parçalarla yeniden gömülmesi gerektiğinden mevcut indeksi bozmamak adına bu koşuma dahil edilmedi.
- **`d_rerank` ve tam `e_boost` (`bge_reranker`):** Yerel çalışma ortamında `FlagEmbedding` ve `torch` paketleri kurulu olmadığından (`configs/mvp.yaml` notuyla uyumlu) cross-encoder reranker adımı çalıştırılamadı.

### Bulgular ve Öneriler
1. **Hibrit RRF (`c_hybrid`) en dengeli sonuçları veriyor:** `NDCG@8` değerini tekil vektör (`0,7071`) ve tekil FTS (`0,7124`) üzerine **`0,7762`** (+0,069) seviyesine taşıyor.
2. **Gecikmenin kaynağı gömme modeli:** `pg_fts` tek başına `42 ms` sürerken vektör/hibrit sorgular `~2,15 sn` sürüyor; gecikmenin ~%98'i yerel Ollama `bge-m3` sorgu gömme çağrısından kaynaklanıyor.
3. **Sonraki adımlar:**
   - `data/eval/questions.jsonl` içindeki 28 senaryo ve `relevant_decision_ids` listesi elle doğrulanmalı.
   - `FlagEmbedding`/`torch` kurulu bir ortamda `d_rerank` ve tam `e_boost` ölçülüp bu tabloya eklenmeli.
   - `scripts/extract_batch.py --retry-errors` ile kalan 13 karar istenirse farklı bir modelle (ör. Claude API) yeniden işlenip `scripts/load_facts.py` tekrar çalıştırılabilir.
