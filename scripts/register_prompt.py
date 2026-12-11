"""Daftarkan prompt `fraud-score-explainer` ke server MLflow di MLFLOW_TRACKING_URI.

Setiap kali dijalankan membuat versi baru, jadi cukup sekali per server (atau saat template diubah).
"""
import mlflow

TEMPLATE = """Kamu adalah asisten analis anti-fraud di bank. Jelaskan hasil model deteksi penipuan pembukaan rekening berikut untuk analis, dalam Bahasa Indonesia, maksimal 5 kalimat.

Hasil model:
- Skor penipuan: {{fraud_score}}
- Ambang keputusan: {{threshold}}
- Ditandai sebagai fraud: {{is_fraud}}

Data pengajuan (JSON):
{{application}}

Aturan:
- Sebut keputusan model dan seberapa jauh skor dari ambang.
- Sebut paling banyak 3 isian pengajuan yang terlihat tidak wajar, dan tandai sebagai dugaan, bukan penyebab pasti (model tidak memberi alasan per fitur).
- Nilai -1 berarti data tidak tersedia, bukan angka negatif.
- Jangan memberi keputusan akhir; analis yang memutuskan."""

if __name__ == "__main__":
    p = mlflow.genai.register_prompt(
        name="fraud-score-explainer",
        template=TEMPLATE,
        commit_message="Penjelasan skor /predict untuk analis",
        tags={"project": "baf-fraud-detection", "language": "id"},
    )
    print(f"terdaftar: {p.uri}")
