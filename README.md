# Adaptive Math Tutor với Context Management qua DeepAgents (LangChain)

> **Luận văn Thạc sĩ** | NUST MISIS | 09.04.03 AI & ML  
> Framework: LangChain DeepAgents Harness + OpenRouter (free models)

---

## Cấu trúc project

```
math_tutor_deepagents/
│
├── app.py                      # Streamlit UI chính (mở rộng)
├── tutor.py                    # TutorSession + create_math_tutor() — MỞRỘNG
├── subagents.py                # 4 SubAgents: Diagnostic, Solver, Generator, Evaluator
├── sample_questions.py         # 7 câu hỏi mẫu + probe questions
├── skills/SKILL.md             # DeepAgents Skill — kiến thức sư phạm Toán
│
├── student_model.py            # [MỚI] StudentModel class — cấu trúc trạng thái học sinh
├── evaluation.py               # [MỚI] SessionLogger + ContextMonitor + EvaluationProbe
├── metrics.py                  # [MỚI] 4 metrics: Retention, RepeatErr, TokenEff, Coherence
├── report.py                   # [MỚI] Export CSV/JSON/Markdown báo cáo
├── synthetic_sessions.py       # [MỚI] Tạo dữ liệu synthetic cho thực nghiệm
│
├── pages/
│   └── eval_dashboard.py       # [MỚI] Streamlit multipage — dashboard so sánh strategies
│
├── data/
│   ├── sessions.jsonl          # [TỰ TẠO] Log từng turn (schema bên dưới)
│   └── reports/                # [TỰ TẠO] CSV/JSON/MD exports
│
├── requirements.txt
└── .env.example
```

---

## Cài đặt

### Bước 1 — Lấy API key OpenRouter (MIỄN PHÍ)
1. Vào https://openrouter.ai/keys
2. Đăng ký qua Google
3. Tạo API key mới

### Bước 2 — Cài đặt

```bash
cd math_tutor_deepagents

# Yêu cầu Python 3.11+
python3.11 -m venv venv311
source venv311/bin/activate   # Windows: venv311\Scripts\activate

pip install -r requirements.txt

cp .env.example .env
# Mở .env, thêm: OPENROUTER_API_KEY=your_key
```

### Bước 3 — Chạy

```bash
# Ứng dụng chính
streamlit run app.py

# Dashboard evaluation (mở tự động trong sidebar của Streamlit)
# hoặc truy cập: http://localhost:8501/eval_dashboard
```

---

## Chạy thực nghiệm

### Tạo dữ liệu synthetic (không cần user thật)

```bash
# Tạo 27 sessions (3 strategies × 3 student types × 3 sessions)
python synthetic_sessions.py

# Tùy chỉnh
python synthetic_sessions.py --n-sessions 5 --n-turns 15 --strategy C
```

### Xem kết quả

```bash
# In bảng so sánh ra terminal
python report.py table

# Export tất cả
python report.py all
```

---

## 3 Chiến lược Context Management (Đóng góp luận văn)

| Chiến lược | Cấu hình DeepAgents | Ưu điểm | Hạn chế |
|-----------|---------------------|---------|---------|
| A — Built-in | Mặc định | Đơn giản, không cần cấu hình | Mất thông tin đầu session |
| B — MemoryMiddleware | + AGENTS.md | Nhớ qua các phiên | Không có cấu trúc |
| C — Student Model ★ | + AGENTS.md + student_model.md | Lưu thông tin có cấu trúc | Phức tạp hơn |

---

## 4 Metrics đo lường

| Metric | Mô tả | Mong đợi |
|--------|-------|---------|
| Context Retention Score ↑ | Agent nhớ thông tin đầu session tốt đến đâu? | C > B > A |
| Error Repeat Rate ↓ | Học sinh có lặp lại lỗi cũ không? | C < B < A |
| Token Efficiency | Tokens dùng trên mỗi unit thông tin hữu ích | C ≈ B < A |
| Response Coherence ↑ | Độ nhất quán phản hồi qua các turn | C > B > A |

---

## Schema sessions.jsonl

Mỗi dòng là một JSON object:

```json
{
  "session_id": "C_20241215_143022_abc123",
  "strategy": "C",
  "turn_n": 3,
  "student_name": "Nguyễn Văn An",
  "topic": "Анализ - Производная",
  "model_name": "meta-llama/llama-3.3-70b-instruct:free",
  "latency_ms": 3241.5,
  "tokens_in_estimate": 145,
  "tokens_out_estimate": 312,
  "context_size_before": 5,
  "has_error": true,
  "error_type": "формула",
  "error_severity": "high",
  "error_topic": "Анализ - Производная",
  "is_probe_turn": false,
  "probe_score": -1.0,
  "student_model_snapshot": {
    "total_errors": 2,
    "error_repeat_rate": 0.0,
    "resolution_rate": 0.5,
    "avg_mastery": 0.4
  }
}
```

---

## Models miễn phí trên OpenRouter

| Model | Điểm mạnh | Dùng cho |
|-------|-----------|---------|
| `meta-llama/llama-3.3-70b-instruct:free` | Mạnh nhất, tool calling tốt | Thực nghiệm chính |
| `google/gemma-4-31b-it:free` | Ổn định | Fallback |
| `openai/gpt-oss-120b:free` | Context lớn | Session dài |
| `google/gemma-3-27b-it:free` | Nhẹ, nhanh | Test nhanh |
