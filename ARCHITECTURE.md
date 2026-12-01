# Architecture

API skor fraud untuk pengajuan pembukaan rekening (dataset Bank Account Fraud). Model LightGBM dilatih di notebook, diekspor ke `.joblib`, lalu dilayani oleh FastAPI di dalam Docker pada VPS. Cara pakai API, menjalankan lokal, dan setup deploy ada di [README.md](README.md).

## Komponen

| Komponen | Lokasi | Peran |
|---|---|---|
| Notebook training | `notebook.ipynb` | EDA, training LightGBM, pilih threshold, ekspor bundle |
| Model bundle | `models/lgbm_fraud.joblib` | `model`, `features` (29), `categories`, `threshold` |
| Loader & inferensi | `app/model.py` | Load bundle sekali saat start, `predict()` → skor + keputusan |
| Skema | `app/schemas.py` | Validasi input (`Application`) dan bentuk respons (`Health`, `Prediction`) |
| API | `app/main.py` | `GET /health`, `GET /`, `POST /predict` (header `x-api-key`) |
| Spesifikasi OpenAPI | `openapi.json`, `scripts/export_openapi.py` | Untuk import ke Postman |
| Container | `Dockerfile` | python:3.12-slim + libgomp1, user non-root, HEALTHCHECK |
| CI/CD | `.github/workflows/deploy.yml` | test → build & push ke GHCR → deploy SSH ke VPS |

## Gambaran sistem

```mermaid
flowchart LR
    Client[Client / Swagger / Postman] -->|HTTPS| Proxy[Reverse proxy<br/>fraudguard.yudista.tech]
    Proxy -->|127.0.0.1:8029 → :8000| API
    subgraph C[Container fraud-api]
        API[FastAPI app/main.py] --> M[app/model.py]
        M --> B[(lgbm_fraud.joblib)]
    end
    ENV[/.env di VPS<br/>API_KEY/] -.->|--env-file| C
```

## Sequence: `POST /predict`

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant P as Reverse proxy
    participant A as FastAPI (main.py)
    participant S as Pydantic (schemas.py)
    participant M as model.py
    participant L as LightGBM

    C->>P: POST /predict + x-api-key + JSON (29 fitur)
    P->>A: forward ke 127.0.0.1:8029
    A->>A: require_api_key()
    alt API_KEY env tidak diset
        A-->>C: 500 API key belum dikonfigurasi
    else key kosong / salah
        A-->>C: 401 x-api-key tidak valid
    end
    A->>S: validasi body (tipe, enum, flag 0/1, tanpa NaN/inf)
    alt body tidak valid
        S-->>A: RequestValidationError
        A-->>C: 422 detail (tanpa field input)
    end
    A->>M: predict(body.model_dump())
    M->>M: DataFrame urut bundle.features,<br/>cast 5 kolom kategori
    M->>L: predict_proba(X)
    L-->>M: fraud_score
    M->>M: is_fraud = score >= threshold
    M-->>A: {model_name, model_version, fraud_score, is_fraud, threshold}
    A-->>C: 200 JSON
```

## Sequence: health check

```mermaid
sequenceDiagram
    participant C as Client / Docker HEALTHCHECK / CI
    participant A as FastAPI
    C->>A: GET /health (atau GET / , HEAD)
    A-->>C: 200 {status: "ok", model_name, model_version}
```

Tidak butuh `x-api-key`. `model_version` = 12 karakter pertama sha256 file joblib, jadi berubah otomatis setiap model diganti.

## Sequence: deploy

```mermaid
sequenceDiagram
    autonumber
    participant D as Developer
    participant G as GitHub Actions
    participant R as GHCR
    participant V as VPS

    D->>G: push ke main
    G->>G: job test: pytest
    G->>R: job build: docker build & push (:sha, :latest)
    G->>V: job deploy: SSH
    V->>V: cek /home/ubuntu/baf-fraud-detection/.env
    V->>R: docker pull image:sha
    V->>V: docker rm -f fraud-api<br/>docker run -p 127.0.0.1:8029:8000 --env-file .env
    loop maks 30x, jeda 2 detik
        V->>V: curl localhost:8029/health
    end
    V-->>G: deploy OK / log container + gagal
```

## Keputusan desain

- **Model dimuat sekali saat import** (`app/model.py`), bukan per request: inferensi satu baris cukup cepat tanpa cache tambahan.
- **Satu threshold global** (`bundle["threshold"]` ≈ 0.056). `threshold_by_age` ada di bundle tapi tidak dipakai.
- **Semua 29 fitur wajib**; nilai `-1` diizinkan karena itu penanda "data tidak ada" di dataset BAF.
- **API key statis** dari env, dibandingkan dengan `secrets.compare_digest`. Tidak disimpan di image maupun repo.
- **Container hanya bind ke 127.0.0.1**; akses publik lewat reverse proxy (TLS) di VPS yang sama.
- **`servers` hanya di `openapi.json` hasil ekspor**, bukan di app, supaya Swagger lokal tidak memanggil production.
