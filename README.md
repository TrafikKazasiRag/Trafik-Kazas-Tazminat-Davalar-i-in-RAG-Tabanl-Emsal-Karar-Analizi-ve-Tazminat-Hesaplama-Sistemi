# Trafik Kazası RAG

Trafik kazası tazminat davaları için RAG tabanlı emsal karar analizi ve tazminat hesaplama sistemi (ders projesi).

> Bu uygulama hukuki danışmanlık değildir. Sadece tahmin yürütüp bilgi vermek amacıyla oluşturulmuştur.

## Teknolojiler
- **API:** FastAPI + Uvicorn (Python ≥ 3.11). Etkileşimli doküman: `http://127.0.0.1:8000/docs`
- **Veritabanı:** PostgreSQL 16 + pgvector (`docker compose`), SQLAlchemy ve Alembic
- **Emsal araması:** bge-m3 gömme (vektör) ve PostgreSQL tam metin araması, RRF ile birleştirilir
- **Dil modeli:** yerel Ollama (qwen3:8b); yalnızca kaynaklı özet için, tutar üretmez
- **Ön yüz:** Saf HTML/CSS/JS + Bootstrap 5 (aydınlık/karanlık tema, FastAPI üzerinden sunulur)
- **Hesap motoru:** `Decimal` ile deterministik hesap (TRH-2010/TRFH-2020, ZMSS Genel Şartları, Yargıtay yöntemi, harç, AAÜT)

## Mimari ilkeleri
- Bağımlılık yönü: `api -> services -> ports <- adapters`; `domain` hiçbir şeye bağımlı değil.
- Değişebilecek her bileşen (`embedder`, `vector_store`, `reranker`, `llm`, `chunker`) `ports/` altında bir arayüz, `adapters/` altında bir uygulamadır.
- Bileşenler `configs/*.yaml` ile seçilir (`src/trafikrag/bootstrap.py`). Yeni adaptör = yeni dosya + `build(cfg)` + config'de `type`.
- Rakamlar LLM'den değil `calculation/` modülünden gelir.

## Tek terminalle hızlı başlatma
Backend (FastAPI), saf HTML/CSS/JS + Bootstrap ön yüzü, `.env` kontrolü, PostgreSQL (`docker compose`) ve Alembic migration adımlarını tek komutla başlatmak için:

```bash
python scripts/dev.py      # veya: make dev
```

İsteğe bağlı parametreler:
- `--no-db`: Docker/PostgreSQL ve migration adımlarını atlar (yalnızca hesaplama modu).
- `--open`: Hazır olunca tarayıcıyı otomatik açar (`http://127.0.0.1:8000`).
- `Ctrl+C` sunucuyu temiz biçimde kapatır.

## Hızlı başlangıç (adım adım)
```bash
cp .env.example .env
make install
make db
make migrate    # alembic upgrade head
make run        # http://localhost:8000/api/health
make test       # birim + entegrasyon; yalnızca birim testleri: pytest tests/unit
```

> **Veritabanı notu:** `DATABASE_URL` tanımlıyken `python scripts/index_corpus.py` yalnızca `chunks` tablosuna değil `decisions` tablosuna da yazar. Bu yüzden indeksleme öncesinde `make migrate` (`alembic upgrade head`) çalıştırılmalıdır. Yalnızca `decisions` tablosunu doldurmak için `--decisions-only` kullanılabilir.

## MVP'yi yerelde çalıştırma
Hesap motoru, Postgres üzerinde hibrit emsal araması (pgvector + tam metin), karar bilgileri, ilk derece sonuç
dağılımı ve isteğe bağlı kaynaklı özet birlikte çalışır. Gömme ve özet yerel Ollama ile yapılır (`configs/mvp.yaml`).

```bash
ollama pull bge-m3                # gömme modeli (1024 boyut); özet için qwen3:8b
make db migrate                   # 5432 doluysa .env'de DB_PORT=5433 ve DATABASE_URL'de :5433
make index                        # 400 karar -> decisions + chunks (bge-m3 ile gömme)
make facts                        # extracted_facts: sonuç (kural tabanlı) + varsa extract_batch çıktısı
make run                          # Arayüz: http://127.0.0.1:8000 · API: http://127.0.0.1:8000/api/analyze
```

- `extracted_facts` tablosu `decisions`'a bağlıdır (FK); `make facts` indekslemeden sonra çalıştırılır.
- Kusur, maluliyet ve hükmedilen kalemler 400 kararın 387'sinden yerel dil modeliyle çıkarıldı (`scripts/extract_batch.py`,
  ölçümler: `docs/eval_results.md`). Çıktı Git'te yoktur ve değerler elle kontrol edilmedi. Çıkarım yoksa emsal kartı sonuç,
  ilgili kesit ve tam metinle gösterilir. Sonuç bilgisi kural tabanlıdır; 81 kararda belirlenememiştir (`belirsiz`).
- Veritabanı, `DATABASE_URL` veya Ollama yoksa `/api/analyze` yalnızca hesapla ve bir uyarıyla döner.
- Kaynaklı özet yerel modelle yaklaşık 1,5-3,5 dakika sürer; istekte `"include_summary": false` ile kapatılabilir.

## API uçları
| Uç | Açıklama |
|---|---|
| `POST /api/analyze` | Tazminat hesabı, benzer kararlar, ilk derece sonuç dağılımı ve isteğe bağlı kaynaklı özet |
| `POST /api/analyze/stream` | Aynı analiz, ilerleme olaylarıyla (NDJSON) |
| `GET /api/decisions` | Karar künyeleri; `court_level`, `limit`, `offset` |
| `GET /api/decisions/{id}` | Kararın bölümleri (olay, gerekçe, hüküm) ve karardan çıkarılan bilgiler |
| `GET /api/health` | Sağlık kontrolü |

## Veri
- `data/txt_dosyalar/`: UYAP Emsal'den alınmış 400 karar metni (`karar_N.txt`); `data/dislanan/`: konu dışı kalan kararlar.
  Toplama script'i depo kökündeki `indir.py` (Playwright).
- `data/raw/`, `data/interim/` ve `data/eval/` Git'e girmez (ara çıktılar ve karar metninden türetilen değerlendirme soruları).

## Testler ve CI
- `pytest tests/unit`: veritabanı, Ollama veya `.env` gerekmez.
- `tests/integration`: çalışan PostgreSQL ve `DATABASE_URL` ister; tanımlı değilse atlanır.
- `make eval EXP=c_hybrid QUESTIONS=yol.jsonl`: bir deney ayarını soru setiyle ölçer. Soru seti Git'te yoktur; biçimi
  `src/trafikrag/evaluation/run_eval.py` başında yazar.
- GitHub Actions (`.github/workflows/ci.yml`) her PR'da birim testlerini ve ön yüz doğrulamasını çalıştırır.

## Klasörler
`configs/` deney ve varsayılan ayarlar · `prompts/` sürümlü prompt'lar · `data/` karar metinleri ve (Git dışı) ara çıktılar · `src/trafikrag/` kod · `frontend/` saf HTML/CSS/JS + Bootstrap 5 ön yüz · `scripts/` indeksleme, yükleme ve geliştirme araçları · `docs/` veri hattı doğrulama ve değerlendirme sonuçları · `tests/` birim ve entegrasyon testleri
