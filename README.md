# Trafik Kazası RAG

Trafik kazası tazminat davaları için RAG tabanlı emsal karar analizi ve tazminat hesaplama sistemi (ders projesi).

> Bu uygulama hukuki danışmanlık değildir. Sadece tahmin yürütüp bilgi vermek amacıyla oluşturulmuştur.

## Mimari ilkeleri
- Bağımlılık yönü: `api -> services -> ports <- adapters`; `domain` hiçbir şeye bağımlı değil.
- Değişebilecek her bileşen (`embedder`, `vector_store`, `reranker`, `llm`, `chunker`) `ports/` altında bir arayüz, `adapters/` altında bir uygulamadır.
- Bileşenler `configs/*.yaml` ile seçilir (`src/trafikrag/bootstrap.py`). Yeni adaptör = yeni dosya + `build(cfg)` + config'de `type`.
- Rakamlar LLM'den değil `calculation/` modülünden gelir.

## Tek terminalle hızlı başlatma
Backend (FastAPI), Frontend (Vite), `.env` kontrolü, PostgreSQL (`docker compose`) ve Alembic migration adımlarını tek komutla başlatmak için:

```bash
python scripts/dev.py      # veya: make dev
```

İsteğe bağlı parametreler:
- `--no-db`: Docker/PostgreSQL ve migration adımlarını atlar (yalnızca hesaplama modu).
- `--open`: Hazır olunca tarayıcıyı otomatik açar (`http://localhost:5173`).
- `Ctrl+C` her iki sunucuyu da temiz biçimde kapatır.

## Hızlı başlangıç (adım adım)
```bash
cp .env.example .env
make install
make db
make migrate    # alembic upgrade head
make run        # http://localhost:8000/api/health
make test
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
make run                          # API: http://127.0.0.1:8000/api/analyze
cd frontend && npm ci && cd ..
make web                          # arayüz: http://127.0.0.1:5173
```

- `extracted_facts` tablosu `decisions`'a bağlıdır (FK); `make facts` indekslemeden sonra çalıştırılır. Toplu çıkarım
  (`scripts/extract_batch.py`) ilerledikçe `make facts` tekrar çalıştırılabilir.
- Veritabanı veya Ollama yoksa `/api/analyze` yalnızca hesapla ve bir uyarıyla döner.
- Kaynaklı özet yerel modelle 1-2 dakika sürer; istekte `"include_summary": false` ile kapatılabilir.

## Klasörler
`configs/` deney ve varsayılan ayarlar · `prompts/` sürümlü prompt'lar · `data/` (Git'e girmez) · `src/trafikrag/` kod · `frontend/` saf HTML/CSS/JS + Bootstrap · `docs/` mimari raporu · `tests/`
