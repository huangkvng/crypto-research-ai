# Crypto Research AI (Daily)

Muc tieu: Tao bao cao thi truong crypto hang ngay (tieng Viet) theo cau truc phan tich, dua tren nguon tin tieng Anh va du lieu thi truong.

## Tinh nang
- Thu thap tin tuc 24h gan nhat tu RSS/API.
- Tong hop luan diem + bang chung.
- Xuat 2 output: bao cao phan tich va checklist ra quyet dinh.
- Khong bat chuoc giong van ca nhan, chi dung cau truc phan tich.

## Cau truc thu muc
- `config/settings.yaml` thong so chay (timezone, lookback, output).
- `config/sources.yaml` danh sach nguon (RSS/API).
- `prompts/` style guide + template bao cao/checklist.
- `scripts/` ingestion, research, generate, run_daily.
- `data/` luu raw/cleaned/report.

## Bat dau nhanh
1. Cai thu vien
   - `python -m venv .venv`
   - `source .venv/bin/activate`
   - `pip install -r requirements.txt`
2. Cap nhat nguon trong `config/sources.yaml` (dien API key neu can).
3. Dat bien moi truong:
   - Tao file `.env` va dien `COINGECKO_API_KEY=...` (script tu dong doc `.env`)
4. (Tuy chon) Them CryptoPanic khi co link docs + API key.
5. Chay bao cao ngay hom nay (chay tu thu muc `crypto_research_ai`)
   - `python scripts/run_daily.py`

## LLM (tuy chon nhung khuyen dung)
Mac dinh `llm.provider = stub` se sinh bao cao co tinh co ban. De bao cao chi tiet hon, hay cau hinh LLM:
- Dung endpoint HTTP local (LM Studio/llama.cpp/khac): dat `llm.provider = http` va cap nhat `llm.http.url` cho phu hop.
- Neu endpoint la chat completions, dat `llm.http.mode = chat`; neu la completions, dat `llm.http.mode = completion`.
- Neu dung Ollama thi doi `llm.provider = ollama` va `llm.model` theo model co san.
- Luu y (LM Studio): vao tab Local Server de xem "Model ID" dang dung, sau do dat chinh xac vao `llm.model`.

## Luu y
- Day khong phai loi khuyen dau tu.
- Moi claim quan trong nen co nguon di kem.
- Neu du lieu thieu, he thong se ghi ro "chua du du lieu".
