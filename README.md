# Kasus A: Deteksi Penipuan Pembukaan Rekening Bank

Model ini memberi skor peluang penipuan untuk setiap pengajuan buka rekening. Datanya Bank Account Fraud (BAF) varian Base, bulan 0-3: 547.975 pengajuan, sekitar 1% di antaranya penipuan.

- **API (production):** https://fraudguard.yudista.tech/docs
- **MLflow (production):** https://fraudguard-mlflow.yudista.tech/
- **Arsitektur & sequence diagram:** [ARCHITECTURE.md](ARCHITECTURE.md)

## Hasil di data validasi (bulan 3, 150.936 pengajuan)

| Model | TPR@FPR5% | ROC-AUC |
|---|---|---|
| Logistic Regression (pembanding) | 0.519 | 0.894 |
| LightGBM | 0.577 | 0.914 |

Kalau nasabah jujur yang ikut tertandai dibatasi 5%, LightGBM menangkap 57,7% penipu (interval kepercayaan 95% dengan bootstrap: 55,0% sampai 60,3%).

## Metode

Saya memakai LightGBM. Datanya tabel yang mencampur kolom angka dan kategori, dan LightGBM bisa membaca kolom kategori langsung serta cepat dilatih di ratusan ribu baris. Kelas yang tidak seimbang tidak saya resampling, karena TPR@FPR5% hanya melihat urutan skor. Nilai -1 (data tidak ada) saya biarkan, karena tree model bisa memisahkannya sendiri.

Saya mencoba 12 kombinasi hyperparameter dengan early stopping, dan terpilih `num_leaves=15` dan `min_child_samples=500`. Model final dilatih ulang di bulan 0-2 dengan iterasi terbaik dikali 1,5, karena datanya 1,5 kali lebih banyak.

## Cara membagi data

Data latih adalah bulan 0-2, data validasi bulan 3. Di produksi, model menilai pengajuan yang datang setelah data latihnya, dan BAF sengaja memuat pergeseran distribusi antar bulan. Split acak akan membuat skor terlihat lebih bagus dari kenyataan. Hyperparameter dipilih di dalam bulan 0-2 saja (latih di bulan 0-1, nilai di bulan 2), jadi bulan 3 tidak dipakai untuk latih atau tuning.

## Catatan

Ambang skor perlu dikalibrasi ulang tiap bulan, karena ambang dari bulan 2 membuat FPR di bulan 3 naik jadi 8,7%. Dengan satu ambang, nasabah jujur berumur 50 tahun ke atas tertandai 12,0%, sedangkan yang lebih muda 3,3%. Ambang per kelompok umur membuat keduanya 4,9%, dengan harga TPR turun ke 53,0%. Rinciannya ada di notebook bagian 10-12.

## Cara menjalankan

Python 3.12, jalankan dari folder root repo. Data diunduh otomatis lewat `kagglehub` kalau `data/Base.csv` belum ada. Model tersimpan di `models/lgbm_fraud.joblib` dan `models/lgbm_fraud.txt`.

```bash
pip install -r requirements.txt
jupyter nbconvert --to notebook --execute notebook.ipynb
```

### Experiment tracking (MLflow)

Bagian 13 notebook mencatat parameter, metrik (TPR@FPR5%, AUC, CI bootstrap, ambang, FPR per umur), tabel tuning, kurva ROC, dan bundle model ke MLflow, lalu mendaftarkan model LightGBM sebagai `fraud-lgbm` di Model Registry. Defaultnya tersimpan lokal di `mlflow.db` (tidak di-commit); set `MLFLOW_TRACKING_URI` untuk memakai server lain.

```bash
mlflow ui --backend-store-uri sqlite:///mlflow.db   # buka http://127.0.0.1:5000
```

Tracing API: kalau `MLFLOW_TRACKING_URI` diset (mis. `http://127.0.0.1:5000`), setiap `/predict` tercatat sebagai trace `fraud_predict` (input pengajuan + skor) di experiment `MLFLOW_EXPERIMENT_NAME` (default `baf-fraud-detection`, sama dengan run training dari notebook). Tanpa env itu, tracing mati. Kalau server MLflow belum hidup saat API start, API tetap jalan dan tracing aktif begitu server bisa dijangkau.

## API

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| `GET`/`HEAD` | `/health`, `/` | - | Status layanan + versi model |
| `POST` | `/predict` | header `x-api-key` | Skor satu pengajuan |

`POST /predict` menerima satu pengajuan berisi 29 fitur, semuanya wajib. Kirim `-1` untuk data yang tidak ada. Kolom kategori hanya menerima nilai yang dikenal model, dan flag biner hanya 0/1. Contoh body lengkap ada di [`pengajuan.json`](pengajuan.json) dan di Swagger (`/docs`, klik Authorize lalu Try it out). Skema OpenAPI ada di [`openapi.json`](openapi.json) dan bisa di-import ke Postman (server production dan lokal sudah terisi).

Respons `200`:

```json
{
  "model_name": "fraud-lgbm",
  "model_version": "987ca8b198b2",
  "fraud_score": 0.00047,
  "is_fraud": false,
  "threshold": 0.05603
}
```

`is_fraud` bernilai `true` jika `fraud_score >= threshold`. `model_version` adalah 12 karakter pertama sha256 file model.

| Status | Arti |
|---|---|
| `401` | `x-api-key` tidak ada atau salah |
| `422` | Body tidak valid (field hilang, tipe salah, kategori tidak dikenal, NaN) |
| `500` | `API_KEY` belum diset di server |

Menjalankan lokal:

```bash
echo "API_KEY=$(python -c 'import secrets;print(secrets.token_urlsafe(32))')" > .env
uvicorn app.main:app --port 8000 --env-file .env
curl -X POST localhost:8000/predict -H "x-api-key: <kunci>" -H "Content-Type: application/json" -d @pengajuan.json
python -m pytest                    # test
python -m scripts.export_openapi    # perbarui openapi.json setelah mengubah API
```

## Deploy (Docker + GitHub Actions)

Setiap push ke `main`, [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) menjalankan tiga job: test, build image ke `ghcr.io/<owner>/<repo>` (tag sha dan `latest`), lalu SSH ke VPS untuk menjalankan container `fraud-api` di `127.0.0.1:8029`. Port itu hanya untuk reverse proxy di VPS yang sama, dan bisa diubah lewat repo variable `APP_PORT`.

| Kebutuhan | Nilai |
|---|---|
| VPS | Docker terpasang, reverse proxy (TLS) ke `127.0.0.1:8029` |
| Secrets repo | `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY` (private key), opsional `VPS_PORT` |
| File di VPS | `/home/ubuntu/baf-fraud-detection/.env` berisi `API_KEY=...` |
| Secret repo `MLFLOW_BASIC_AUTH` | Login MLflow di Traefik, isi output `htpasswd -nB <user>` (format `user:hash`). Wajib: deploy berhenti kalau kosong |
| Secrets repo `MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD` | Login MLflow (password asli, bukan hash) untuk mengambil model saat build |
| Variable repo `MLFLOW_HOST` | Subdomain MLflow, mis. `fraudguard-mlflow.yudista.tech`. Wajib |
| Variables repo (opsional) | `APP_PORT` (default 8029), `MLFLOW_PORT` (default 5000) |

Workflow yang sama juga menjalankan server MLflow (container `mlflow`, image `ghcr.io/mlflow/mlflow:v3.18.1`) di `127.0.0.1:5000`. Datanya (sqlite + artifact) ada di docker volume `mlflow-data`, jadi tidak hilang saat redeploy. API dan MLflow ada di network `fraud-net`, dan API otomatis mengirim trace ke `http://mlflow:5000`.

Membuka MLflow lewat subdomain:
1. Arahkan DNS subdomain ke VPS, lalu reverse proxy (TLS) subdomain itu ke `127.0.0.1:5000`.
2. Kalau pakai nginx, set `client_max_body_size 50m;` untuk subdomain ini (upload model ~1,3 MB ditolak oleh default 1 MB).
3. Login sudah dipasang workflow lewat secret `MLFLOW_BASIC_AUTH` (basic auth Traefik). MLflow tidak punya password bawaan, dan trace berisi data pengajuan.
4. Isi repo variable `MLFLOW_HOST` dengan subdomainnya, lalu deploy ulang. Tanpa ini MLflow menolak request dari subdomain (403).

Mengisi ulang data MLflow di server (sekali, dari laptop):

```bash
export MLFLOW_TRACKING_URI=https://fraudguard-mlflow.yudista.tech
export MLFLOW_TRACKING_USERNAME=... MLFLOW_TRACKING_PASSWORD=...   # login basic auth reverse proxy
jupyter nbconvert --to notebook --execute notebook.ipynb   # run training + model fraud-lgbm (kernel harus .venv)
python scripts/register_prompt.py                          # prompt fraud-score-explainer
```

Catatan: menjalankan notebook juga menulis ulang `models/lgbm_fraud.joblib`. Kalau file itu berubah dan tidak ingin di-commit, kembalikan dengan `git checkout models/`.

Jalankan container lokal:

```bash
docker build -t fraud-api . && docker run -p 8000:8000 --env-file .env fraud-api
```

**Model API diambil dari registry.** Sebelum build image, job `build` menjalankan `scripts/fetch_model.py`: bundle model versi beralias `champion` di registry `fraud-lgbm` diunduh ke `models/lgbm_fraud.joblib`, lalu hash-nya dicek terhadap tag `model_sha`. Tag itu sama dengan `model_version` di respons `/predict`, jadi setiap respons bisa dicocokkan ke versi registry. Notebook bagian 13 otomatis memindahkan alias `champion` ke versi yang baru dicatat. Kalau MLflow tidak bisa dijangkau, build gagal (tidak diam-diam memakai model di repo).

Ganti model tanpa ubah kode: di UI MLflow (Models → `fraud-lgbm`) pindahkan alias `champion` ke versi lain, lalu jalankan ulang workflow Deploy.

Rollback: jalankan ulang workflow (Actions → Deploy → Re-run) dari commit sebelumnya, atau di VPS `docker run` image `ghcr.io/<owner>/<repo>:<sha-lama>` dengan perintah yang sama seperti di workflow.

## Struktur repo

```
app/            FastAPI: main.py (routes, auth), schemas.py (validasi), model.py (inferensi)
models/         lgbm_fraud.joblib (bundle model + fitur + threshold), lgbm_fraud.txt
scripts/        export_openapi.py, register_prompt.py (prompt MLflow), fetch_model.py (model champion dari registry)
tests/          pytest untuk model dan API
notebook.ipynb  EDA, training, evaluasi
openapi.json    spesifikasi untuk Postman
```

## Lisensi

[MIT](LICENSE). Dataset BAF punya lisensinya sendiri dari Feedzai dan tidak disertakan di repo.
