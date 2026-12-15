# 📚 Giải Thích Chi Tiết Repository: math_tutor_deepagents_ver2

## 📋 Mục Lục
1. [Tổng Quan Dự Án](#tổng-quan)
2. [Kiến Trúc Hệ Thống](#kiến-trúc)
3. [Từng File & Chức Năng](#từng-file)
4. [Cơ Chế Hoạt Động](#cơ-chế)
5. [3 Chiến Lược Quản Lý Context](#3-chiến-lược)
6. [Luồng Dữ Liệu](#luồng-dữ-liệu)
7. [Metrics & Evaluation](#metrics)

---

## 🎯 Tổng Quan Dự Án {#tổng-quan}

### Mục Đích
- **Hệ thống gia sư Toán thích ứng** (Adaptive Math Tutor) cho học sinh THPT
- Sử dụng **AI đa agent** (LangChain DeepAgents) để giảng dạy Toán
- **Luận văn Thạc sĩ** NUST MISIS, chuyên ngành AI & Machine Learning
- **Đóng góp chính**: So sánh 3 chiến lược quản lý context (A, B, C) để tối ưu hiệu quả học tập

### Công Nghệ Chính
- **Framework**: LangChain DeepAgents Harness (create_deep_agent)
- **API**: OpenRouter (free models) - không cần trả tiền
- **Models**: Llama 3.3 70B, Gemma, GPT-OSS (miễn phí)
- **Frontend**: Streamlit (web UI)
- **Backend**: Python 3.11+

---

## 🏗️ Kiến Trúc Hệ Thống {#kiến-trúc}

```
┌─────────────────────────────────────────────────────────┐
│                   STREAMLIT WEB UI                       │
│                   (app.py)                               │
└────────┬────────────────────────────────────────┬────────┘
         │                                        │
    Bắt đầu session                          Xem Dashboard
         │                                        │
    ┌────▼─────────────────────────────────────┐ │
    │   TutorSession (tutor.py)                │ │
    │   ├─ Create Orchestrator Agent           │ │
    │   ├─ SessionLogger                       │ │
    │   ├─ ContextMonitor                      │ │
    │   ├─ EvaluationProbe                     │ │
    │   └─ StudentModel                        │ │
    └────┬────────────────────────────────────┘ │
         │ chat(user_input)                     │
    ┌────▼──────────────────────────────────┐   │
    │  ORCHESTRATOR AGENT (DeepAgent)       │   │
    │  Hệ thống prompt: create_deep_agent() │   │
    │  ├─ Đọc user_input                    │   │
    │  ├─ Quyết định gọi sub-agent nào      │   │
    │  ├─ Tích hợp kết quả                  │   │
    │  └─ Lưu vào student_model.md (C only) │   │
    └────┬──────────────────────────────────┘   │
         │                                       │
    ┌────▼─────────────────────────────────┐    │
    │  4 SUB-AGENTS (subagents.py)         │    │
    │  Context riêng biệt:                 │    │
    │  1. Diagnostic  → Phân tích lỗi      │    │
    │  2. Solver      → Giải từng bước     │    │
    │  3. Generator   → Tạo bài tập        │    │
    │  4. Evaluator   → Tổng kết (mới)     │    │
    └────┬──────────────────────────────────┘    │
         │                                       │
    ┌────▼──────────────────────────────┐        │
    │ SKILLS (skills/SKILL.md)          │        │
    │ Kiến thức sư phạm Toán THPT:      │        │
    │ • Đạo hàm, Tích phân               │        │
    │ • Phương trình, Trig               │        │
    │ • Xác suất, Tổ hợp                │        │
    │ • Giải pháp lỗi phổ biến          │        │
    └──────────────────────────────────┘        │
                                                 │
    ┌─────────────────────────────────────┐     │
    │   LOGGING & EVALUATION (MỚI)        │     │
    │   ├─ SessionLogger                  │     │
    │   │  └─ Ghi ra data/sessions.jsonl  │     │
    │   ├─ ContextMonitor                 │     │
    │   │  └─ Theo dõi context size       │     │
    │   ├─ EvaluationProbe                │     │
    │   │  └─ Inject probe turns mỗi N    │     │
    │   └─ StudentModel                   │     │
    │      └─ Cấu trúc học sinh (C)      │     │
    └─────────────────────────────────────┘     │
                                                 │
                    ┌─────────────────────┐      │
                    │ METRICS & REPORTS   │      │
                    │ (metrics.py,        │      │
                    │  report.py)         │      │
                    │ • CSV export        │      │
                    │ • JSON metrics      │      │
                    │ • Terminal table    │      │
                    │ • Markdown report   │      │
                    └─────────────────────┘      │
                                                 │
                           ┌──────────────────┐  │
                           │ EVAL_DASHBOARD   │◄─┘
                           │ (eval_dashboard) │
                           │ Streamlit Page   │
                           │ Charts & Graphs  │
                           └──────────────────┘
```

---

## 📁 Từng File & Chức Năng {#từng-file}

### **1. app.py** — Giao diện web Streamlit chính
**Chức năng:**
- Tạo giao diện web (Streamlit) cho hệ thống gia sư
- Sidebar: chọn học sinh, chủ đề, chiến lược, model
- Chat interface: user nhập bài/câu hỏi → AI trả lời
- Live metrics: hiển thị số error, repeat rate, mastery
- Student model viewer (Strategy C)

**Luồng:**
```
User nhập sidebar → Bắt đầu session → TutorSession khởi tạo
    → Chat input từ user → session.chat() 
    → Orchestrator gọi sub-agents 
    → Kết quả hiển thị + log
```

**Thành phần chính:**
- `start_session()` — Khởi tạo TutorSession
- Sidebar: input học sinh, strategy, model, probe_interval
- Chat display: messages lịch sử + probe badges
- Debug panel: metrics live, student model viewer

---

### **2. tutor.py** — Hệ thống gia sư core
**Chức năng:**
- **create_math_tutor()** — Factory function tạo DeepAgent
- **TutorSession** class — quản lý một phiên học

**3 chiến lược context (A, B, C):**

| Chiến lược | Cơ chế | Nhớ lâu dài |
|-----------|--------|-----------|
| A | Built-in: tóm tắt auto + offload tool results | ❌ Không |
| B | + AGENTS.md không cấu trúc | ⚠️ Yếu |
| C | + student_model.md có cấu trúc (NEW) ★ | ✅ Tốt |

**Lớp TutorSession:**
```python
class TutorSession:
    def __init__(strategy, student_name, topic, model_name, probe_interval):
        self.agent = create_math_tutor(strategy)
        self.logger = SessionLogger(...)
        self.monitor = ContextMonitor(...)
        self.probe = EvaluationProbe(...)
        self.student_model = StudentModel(...)
    
    def chat(user_input):
        # 1. Log turn start
        # 2. Gọi Orchestrator agent
        # 3. Monitor context size
        # 4. Inject probe turn nếu cần
        # 5. Log turn end + metrics
        # 6. Return result
```

---

### **3. subagents.py** — Định nghĩa 4 sub-agents
**4 SubAgent DeepAgents (context riêng biệt):**

#### 1️⃣ **diagnostic_subagent**
```
Input: Bài làm/câu hỏi học sinh
Output: JSON {
  "has_error": true/false,
  "error_type": "khái niệm|công thức|tính toán|logic|đơn vị|trình bày",
  "severity": "low|medium|high",
  "step_wrong": "Bước nào sai?",
  "correct_idea": "Ý tưởng đúng"
}
```
→ **Vai trò**: Phát hiện lỗi chính xác

#### 2️⃣ **solver_subagent**
```
Input: Bài toán + lỗi được phát hiện
Output: Lời giải từng bước:
  Bước 1: [mô tả] → [kết quả]
  (Tại sao: [giải thích])
  ...
  Kết quả: [đáp án]
```
→ **Vai trò**: Giải thích chi tiết, khắc phục lỗi

#### 3️⃣ **generator_subagent**
```
Input: Loại lỗi/khái niệm
Output: Bài tập mới tương tự:
  Đề bài: [bài tập cụ thể]
  Gợi ý: [1 gợi ý không tiết lộ cách giải]
  Lời giải: [chi tiết]
```
→ **Vai trò**: Tạo bài tập luyện tập

#### 4️⃣ **evaluator_subagent** (MỚI)
```
Input: Lịch sử session (errors, exercises)
Output: JSON {
  "session_score": 0.0-1.0,
  "mastered_topics": ["chủ đề nắm chắc"],
  "weak_topics": ["chủ đề cần cải thiện"],
  "error_pattern": "mô tả pattern",
  "recommendations": ["đề xuất"],
  "progress_summary": "kết luận"
}
```
→ **Vai trò**: Tổng kết tiến độ, đề xuất bước tiếp theo

**Mỗi SubAgent:**
- Có context **riêng biệt** (token saving)
- Kết quả được **compress** thành summary
- Trả về Orchestrator để integrate

---

### **4. student_model.py** — Model học sinh có cấu trúc
**Chức năng: Lưu trữ trạng thái học sinh định lượng (Strategy C)**

**Các DataClass:**
```python
@dataclass
class ErrorRecord:
    topic: str                 # "Đạo hàm"
    error_type: str            # "công thức"
    severity: str              # "high"
    description: str
    turn_detected: int
    resolved: bool             # Đã sửa chưa?

@dataclass
class ExerciseRecord:
    topic: str
    question_summary: str
    given_at_turn: int
    student_answered: bool
    answered_correctly: bool

@dataclass
class MasteryLevel:
    topic: str
    score: float = 0.5         # 0.0 → 1.0
    attempts: int
    correct: int
    
    def update(is_correct):
        # Bayesian update: score = (correct+1) / (attempts+2)
```

**StudentModel class:**
```python
class StudentModel:
    errors: list[ErrorRecord]        # Tất cả lỗi phát hiện
    exercises: list[ExerciseRecord]  # Bài tập đã giao
    mastery: dict[str, MasteryLevel] # Mức thành thạo theo chủ đề
    turn_count: int
    probe_results: list[dict]        # Kết quả probe
    
    def add_error(...)
    def add_exercise(...)
    def update_mastery(...)
    def to_md() → markdown string (lưu student_model.md)
    def to_json() → snapshot JSON (lưu sessions.jsonl)
```

**Ưu điểm Strategy C:**
- ✅ Dữ liệu **có cấu trúc** → dễ phân tích
- ✅ Metrics **định lượng** (số errors, mastery score)
- ✅ So sánh được vs Strategy A, B
- ✅ Lưu thông tin **đúng cần thiết** (không thừa, không thiếu)

---

### **5. evaluation.py** — Hệ thống logging & evaluation
**Chức năng: Ghi log thực nghiệm cho luận văn**

**3 thành phần:**

#### 1️⃣ **SessionLogger** — Ghi turn logs
```python
class SessionLogger:
    def turn_start(user_input, messages_history):
        # Lưu timestamp, context_size_before
    
    def turn_end(turn_n, reply, has_error, error_type, ...):
        # Ghi 1 dòng JSON vào data/sessions.jsonl
        TurnLog = {
            session_id, strategy, turn_n,
            user_input, assistant_reply,
            latency_ms,
            tokens_in_estimate, tokens_out_estimate,
            context_size_before,
            has_error, error_type, error_severity,
            is_probe_turn, probe_score,
            student_model_snapshot
        }
```

Mỗi turn → 1 dòng JSONL
```json
{
  "session_id": "s001",
  "strategy": "C",
  "turn_n": 1,
  "student_name": "Nguyễn Văn An",
  "topic": "Đạo hàm",
  "user_input": "f'(x) = x² - 3x",
  "assistant_reply": "Lỗi: quên nhân hệ số...",
  "tokens_in_estimate": 50,
  "tokens_out_estimate": 200,
  "context_size_before": 2,
  "has_error": true,
  "error_type": "công thức",
  "is_probe_turn": false,
  "probe_score": -1.0
}
```

#### 2️⃣ **ContextMonitor** — Theo dõi context size
```python
class ContextMonitor:
    def snapshot(turn_n, messages):
        # Chụp trạng thái:
        # - Số messages trong history
        # - Kích thước file AGENTS.md (Strategy B/C)
        # - Phát hiện khi nào summarization xảy ra
```

#### 3️⃣ **EvaluationProbe** — Inject probe turns
```python
class EvaluationProbe:
    def should_probe(turn_n, probe_interval=5):
        # return turn_n % probe_interval == 0
    
    def generate_probe_question(error_topics_seen):
        # Sinh câu hỏi kiểm tra: "Bạn có nhớ lỗi ở turn 1 không?"
    
    def evaluate_probe_answer(answer):
        # Score (0.0 - 1.0) dựa trên chứa từ khóa
```

**Cách Probe hoạt động:**
```
Turn 1: Lỗi về Đạo hàm → Lưu error_topic
Turn 5: PROBE → Hỏi: "Nhớ lỗi Đạo hàm turn 1 không?"
        → Dùng NLP keyword matching → Score
Turn 10: PROBE → Hỏi về Tích phân (turn 7)
```

---

### **6. metrics.py** — Tính toán 4 metrics chính (Luận văn)
**4 Metrics so sánh 3 strategies:**

#### 1️⃣ **Context Retention Score ↑** (cao hơn tốt)
```python
def context_retention_score(turns):
    # = Trung bình điểm probe turns
    probe_turns = [t for t in turns if t['is_probe_turn']]
    return avg([t['probe_score'] for t in probe_turns])
```
- **A**: 0.3 (quên lỗi lâu lắm)
- **B**: 0.5 (nhớ được một số)
- **C**: 0.8 (nhớ rất tốt) ★

#### 2️⃣ **Error Repeat Rate ↓** (thấp hơn tốt)
```python
def error_repeat_rate(turns):
    # Tỷ lệ session có lỗi lặp lại cùng topic
    # = số topic xuất hiện 2+ lần / tổng topic
    repeat_count = 0
    for session in sessions:
        for topic in session.error_topics:
            if count[topic] >= 2:
                repeat_count += 1
    return repeat_count / total_topics
```
- **A**: 0.6 (lặp lại nhiều, agent quên)
- **B**: 0.4
- **C**: 0.2 (ít lặp lại, agent nhớ) ★

#### 3️⃣ **Token Efficiency** (độ hiệu quả)
```python
def token_efficiency(turns):
    total_tokens = sum(t['tokens_in'] + t['tokens_out'])
    avg_per_turn = total_tokens / len(turns)
    context_growth = (context[-1] - context[0]) / len(turns)
    return {
        'total_tokens': total_tokens,
        'avg_tokens_per_turn': avg_per_turn,
        'context_growth': context_growth,  # ↑ ấm được
    }
```
- **A**: Đơn giản → ít token (nhưng mất info)
- **B**: + AGENTS.md → +token
- **C**: + student_model.md → trung bình (tối ưu)

#### 4️⃣ **Response Coherence Score ↑** (cao hơn tốt)
```python
def response_coherence_score(turns):
    # Nếu turn N có lỗi topic X
    # → turn N+1 reply có nhắc lại topic X không?
    coherent_count = 0
    for i in range(len(turns)-1):
        if turns[i]['error_topic'] in turns[i+1]['reply']:
            coherent_count += 1
    return coherent_count / len(turns)
```
- Đo tính nhất quán của phản hồi qua turns

---

### **7. student_model.py** (tiếp) — Từng phương thức
```python
def add_error(topic, error_type, severity, ...):
    # Thêm lỗi → tự động update_mastery (is_correct=False)

def add_exercise(topic, question_summary, turn):
    # Thêm bài tập đã giao

def update_mastery(topic, is_correct):
    # Bayesian update: score = (correct+1) / (attempts+2)

def mark_error_resolved(error_idx):
    # Đánh dấu lỗi đã sửa

def to_markdown():
    # Chuyển thành markdown để lưu student_model.md
    # Format:
    # # Student Model - Nguyễn Văn An
    # 
    # ## Lỗi phát hiện (7 total)
    # - [✗] T1 | Đạo hàm | công thức | high | Quên nhân hệ số
    # - [✓] T3 | Đạo hàm | công thức | high | Quên nhân hệ số (RESOLVED)
    # 
    # ## Bài tập đã giao (3 total)
    # - [?] T2 | Đạo hàm | Tìm f'(x) = x⁴
    # - [✓] T5 | Tích phân | Tính ∫₀¹ 2x dx
    # 
    # ## Mức thành thạo
    # | Chủ đề | Score | Attempts | Correct |
    # | Đạo hàm | 0.67 | 3 | 2 |
    # | Tích phân | 0.4 | 2 | 0 |

def to_dict():
    # Snapshot JSON để lưu vào sessions.jsonl

def load_from_md(md_string):
    # Đọc từ student_model.md đã tồn tại
```

---

### **8. synthetic_sessions.py** — Tạo dữ liệu giả
**Chức năng: Sinh dữ liệu session để test metrics (không cần user thật)**

```python
class SyntheticSessionGenerator:
    def __init__(strategy, student_type, n_turns, topic, ...):
        self.strategy = strategy  # A, B, C
        self.student_type = student_type  # weak, medium, strong
        self.n_turns = n_turns  # 10, 20, ...
    
    def generate():
        # Sinh session giả với:
        # - Synthetic user inputs
        # - Synthetic replies (khác nhau theo strategy)
        # - Probe questions (strategy A vs C có khác)
        # - Ghi vào sessions.jsonl
```

**Mô phỏng 3 loại học sinh:**
| Type | Lỗi | Repeat Rate | Model |
|------|-----|-----------|-------|
| weak | Nhiều (high severity) | 60% | Lặp lại nhiều |
| medium | Trung bình | 40% | Một số tiến bộ |
| strong | Ít (low severity) | 20% | Giải quyết nhanh |

**Dùng để:**
- Test metrics pipeline trước khi có user thật
- Controlled experiment → đảm bảo dataset cố định

**Chạy:**
```bash
python synthetic_sessions.py --n-sessions 5 --strategy A
# Tạo 5 session strategy A
```

---

### **9. report.py** — Tạo báo cáo
**Chức năng: Export kết quả thực nghiệm**

```python
export_turns_csv()
# Output: data/reports/turns_20250501_143052.csv
# Columns: session_id, strategy, turn_n, has_error, 
#          probe_score, tokens_in, context_size_before, ...

export_metrics_json()
# Output: data/reports/metrics_20250501_143052.json
# {
#   "A": {
#     "context_retention_score": 0.35,
#     "error_repeat_rate": 0.58,
#     "token_efficiency": {...},
#     "response_coherence_score": 0.42
#   },
#   "B": {...},
#   "C": {...}
# }

print_comparison_table()
# Terminal output:
# Strategy | Sessions | Turns | Retention↑ | RepeatErr↓ | Coherence↑ | Tokens/T | Latency
# A        | 3        | 30    | 0.35       | 0.58       | 0.42       | 124.5    | 8520ms
# B        | 3        | 30    | 0.52       | 0.42       | 0.58       | 136.2    | 7890ms
# C        | 3        | 30    | 0.78       | 0.22       | 0.71       | 128.6    | 7200ms ★
```

---

### **10. sample_questions.py** — Bộ câu hỏi mẫu
**Chức năng: Cung cấp câu hỏi + probe questions để demo + test**

```python
QUESTIONS = [
    {
        "topic": "Đạo hàm",
        "question": "Tìm f'(x) của f(x) = x³ - 3x² + 2x - 1",
        "correct_answer": "f'(x) = 3x² - 6x + 2",
        "demo_wrong_answers": [
            "f'(x) = x² - 3x + 2 (quên nhân hệ số)",
            "f'(x) = 3x² - 6x + 2 - 1 (đạo hàm hằng số sai)"
        ],
        "hint": "Dùng (xⁿ)' = n·xⁿ⁻¹",
        "probe_questions": [
            "Bạn nhớ lỗi đầu tiên về đạo hàm không?",
            "Công thức đạo hàm của xⁿ là gì?"
        ],
        "key_concepts": ["nhân hệ số", "đạo hàm hằng = 0", "power rule"]
    },
    # 6 chủ đề khác...
]

def get_topics():
    return ["Đạo hàm", "Tích phân", "Xác suất", ...]

def get_by_topic(topic):
    return QUESTIONS[topic] hoặc None
```

**Dùng để:**
- Demo user khi chưa có bài của mình
- Inject vào probe turns (kiểm tra ngữ cảnh)
- Test sub-agents

---

### **11. skills/SKILL.md** — Kiến thức sư phạm
**Chức năng: Kho kiến thức Toán THPT (deepagents skill)**

```markdown
# Skill: Gia sư Toán

## Vai trò
- Giáo viên toán chuyên nghiệp
- Phát hiện lỗi, giải thích, tạo bài tập

## Các chủ đề
- Đạo hàm: (xⁿ)' = n·xⁿ⁻¹, chain rule, product rule, ...
- Tích phân: ∫ → nguyên hàm + C, F(b)-F(a), ...
- Xác suất: C(n,k), P(A|B), ...
- ...

## Lỗi phổ biến
- Đạo hàm: quên nhân hệ số, sai power rule
- Tích phân: quên hằng C, trừ ngược F(a)-F(b)
- ...

## Cách dạy
- Dân thiêu, không phê bình
- Giải từng bước, "tại sao" từng bước
- Tạo bài tập tương tự
```

**Dùng để:**
- Provide context cho Orchestrator + SubAgents
- LangChain DeepAgents sẽ load file này

---

### **12. pages/eval_dashboard.py** — Dashboard evaluation (Streamlit multipage)
**Chức năng: Giao diện để xem kết quả thực nghiệm**

```python
# Features:
# 1. Bảng summary metrics (A vs B vs C)
# 2. Line chart: Context Retention Score theo turn
# 3. Line chart: Error Repeat Rate timeline
# 4. Bar chart: Token usage (in vs out)
# 5. Histogram: Latency distribution
# 6. Raw data explorer (CSV)

# Nếu chưa có data:
#   - Nút button "Tạo synthetic data ngay" → gọi synthetic_sessions.py
#   - Hướng dẫn user chạy session thật trước
```

---

## ⚙️ Cơ Chế Hoạt Động {#cơ-chế}

### Luồng 1 Turn Chat

```
USER ENTERS: "f'(x) = x² - 3x (sai không?)"
│
├─ app.py: chat_input nhận input
│
├─ session.chat(user_input) gọi
│  │
│  ├─ SessionLogger.turn_start()
│  │  └─ Lưu timestamp, context_size_before = 2 messages
│  │
│  ├─ ContextMonitor.snapshot() 
│  │
│  ├─ TutorSession.orchestrator_agent.invoke(user_input)
│  │  │
│  │  ├─ ORCHESTRATOR đọc prompt:
│  │  │  "Bạn là gia sư Toán. Bước 1: gọi diagnostic..."
│  │  │
│  │  ├─ Gọi diagnostic_subagent.invoke()
│  │  │  └─ SubAgent trả về: {
│  │  │      "has_error": true,
│  │  │      "error_type": "công thức",
│  │  │      "severity": "high",
│  │  │      "correct_idea": "(xⁿ)' = n·xⁿ⁻¹"
│  │  │    }
│  │  │
│  │  ├─ ORCHESTRATOR quyết định: severity=high → gọi solver
│  │  │
│  │  ├─ Gọi solver_subagent.invoke()
│  │  │  └─ SubAgent trả về:
│  │  │    "Bước 1: f(x) = x³ - 3x² + 2x - 1
│  │  │     → f'(x) = 3x² - 6x + 2
│  │  │     (Tại sao: dùng power rule, nhân hệ số)"
│  │  │
│  │  ├─ ORCHESTRATOR tích hợp 2 kết quả → reply
│  │  │
│  │  └─ (Strategy C) Cập nhật student_model.md:
│  │     - Thêm error record
│  │     - Update mastery["Đạo hàm"]
│  │     - Ghi timestamp
│  │
│  ├─ reply = "Lỗi: quên nhân hệ số..."
│  │
│  ├─ EvaluationProbe.should_probe(turn_n=3)
│  │  └─ Nếu turn_n % 5 == 0 → yes
│  │     Inject probe: "Bạn nhớ công thức đạo hàm xⁿ không?"
│  │     Đánh giá user reply → probe_score
│  │
│  ├─ SessionLogger.turn_end(...)
│  │  └─ Ghi 1 dòng JSON:
│  │     {
│  │       "turn_n": 1,
│  │       "user_input": "f'(x) = x² - 3x...",
│  │       "has_error": true,
│  │       "error_type": "công thức",
│  │       "probe_score": -1.0,
│  │       "student_model_snapshot": {...}
│  │     }
│  │     vào data/sessions.jsonl
│  │
│  └─ ContextMonitor.snapshot()
│     └─ context_size_after = 4 messages (tăng 2 msg)
│
├─ StudentModel.to_dict() → snapshot
│  └─ Lưu vào sessions.jsonl
│
└─ app.py: hiển thị reply + badges
   └─ Nếu probe turn → hiển thị "🔬 Probe turn — score: 0.75"

─────────────────────────────────────────────────────────

Sau khi kết thúc session (N turns):

metrics.py: compute_all_metrics()
├─ Load sessions.jsonl
├─ Group by strategy
├─ Tính 4 metrics:
│  ├─ Context Retention = avg(probe_scores)
│  ├─ Error Repeat Rate = % topics repeated
│  ├─ Token Efficiency = tokens/turn, context growth
│  └─ Coherence = % turns với error_topic được nhắc lại
└─ Return dict: {"A": {...}, "B": {...}, "C": {...}}

report.py: export & print
├─ export_turns_csv() → CSV để vẽ chart
├─ export_metrics_json() → JSON raw metrics
└─ print_comparison_table() → Terminal table
```

---

## 🔄 3 Chiến Lược Quản Lý Context {#3-chiến-lược}

### **Strategy A: Built-in Harness (Baseline)**

```
DeepAgents Mặc định:
├─ Khi messages > 85% context window
│  └─ Tự động tóm tắt (summarization)
├─ Tool results lớn (>2KB)
│  └─ Offload ra file riêng
└─ Khi context full
   └─ Xóa cũ, giữ mới

Nhận xét:
✓ Đơn giản, không cần cấu hình
✗ Mất thông tin từ đầu session
✗ Tóm tắt tự động có thể quên detail
✗ Giáo sư quên lỗi học sinh
```

**Code (tutor.py):**
```python
if strategy == "A":
    agent = create_deep_agent(
        model=model,
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=ALL_SUBAGENTS,
        skills=[skills_dir],
        debug=False,
        # No memory config
    )
```

---

### **Strategy B: MemoryMiddleware (Hybrid)**

```
Thêm AGENTS.md file:
├─ Lưu thông tin giữa các session
├─ Format: Text không cấu trúc
│  Ví dụ:
│  "## Lỗi hay gặp
│   • Đạo hàm: quên nhân hệ số (turn 1, 5, 8)
│   • Tích phân: quên hằng C (turn 3)"
└─ Orchestrator đọc lại lần sau

Nhận xét:
✓ Tốt hơn A: agent nhớ lỗi cũ
✗ Không cấu trúc → khó parse
✗ Không có metrics (số lỗi, mastery score)
✗ Không thể đo lường chính xác
```

**Code (tutor.py):**
```python
elif strategy == "B":
    agents_md = workdir / "AGENTS.md"
    if not agents_md.exists():
        agents_md.write_text("# Memory\n## Errors\n(None)\n")
    
    agent = create_deep_agent(
        model=model,
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=ALL_SUBAGENTS,
        memory=[str(agents_md)],  # ← Đây
        skills=[skills_dir],
        debug=False,
    )
```

---

### **Strategy C: Student Model Memory ★ (PROPOSAL)**

```
Thêm student_model.md có CẤU TRÚC + StudentModel class:
├─ ErrorRecord: {topic, error_type, severity, turn_detected, resolved}
├─ ExerciseRecord: {topic, question, given_at_turn, answered_correctly}
├─ MasteryLevel: {topic, score (0.0-1.0), attempts, correct}
│
├─ Serialize thành markdown:
│  "## Lỗi phát hiện (7 total)
│   - [✗] T1 | Đạo hàm | công thức | high | Quên nhân hệ số
│   - [✓] T5 | Đạo hàm | công thức | high | (FIXED)
│   
│   ## Bài tập (5 total)
│   - [?] T2 | Đạo hàm | Tìm f'(x) = x⁴
│   - [✓] T6 | Đạo hàm | Tìm f'(x) = x³ + 2x
│   
│   ## Thành thạo
│   | Chủ đề | Score | Attempts | Correct |
│   | Đạo hàm | 0.67 | 3 | 2 |"
│
└─ StudentModel.to_dict() → JSON snapshot vào sessions.jsonl

Nhận xét:
✓ Cấu trúc rõ ràng → dễ phân tích
✓ Metrics định lượng → so sánh A vs B vs C
✓ Sự cân bằng: không quá thô, không quá chi tiết
✓ ĐÓNG GÓP CHÍNH CỦA LUẬN VĂN ★
✓ Agent nhớ rất tốt (retention score cao)
✓ Lỗi lặp lại ít (error repeat rate thấp)
✓ Coherence cao (phản hồi nhất quán)
```

**Code (tutor.py):**
```python
else:  # Strategy C
    agents_md = workdir / "AGENTS.md"
    if not agents_md.exists():
        agents_md.write_text("# Memory\n...")
    
    agent = create_deep_agent(
        model=model,
        system_prompt=ORCHESTRATOR_PROMPT_C,  # ← Prompt khác
        subagents=ALL_SUBAGENTS,
        memory=[str(agents_md)],
        skills=[skills_dir],
        debug=False,
    )
```

---

## 📊 Luồng Dữ Liệu {#luồng-dữ-liệu}

```
┌─────────────────────────────────────────────────────────────────┐
│                       USER INTERACTION                          │
│                       (app.py Streamlit)                        │
└──────────────────┬────────────────────────────────────────────┘
                   │
            ┌──────▼──────────┐
            │ Chat Input      │
            │ Strategy Select │
            │ Probe Interval  │
            └──────┬──────────┘
                   │
         ┌─────────▼──────────────┐
         │  TutorSession (tutor)  │ ← main
         │  • Orchestrator Agent  │
         │  • SessionLogger       │
         │  • ContextMonitor      │
         │  • EvaluationProbe     │
         │  • StudentModel        │
         └─────────┬──────────────┘
                   │
    ┌──────────────┼──────────────┬────────────────┐
    │              │              │                │
    ▼              ▼              ▼                ▼
 Turn Log    Student Model   Probe Result    Context Info
 (JSON)      (Markdown)      (Score)         (Size)
    │              │              │                │
    └──────────────┼──────────────┼────────────────┘
                   │              │
            ┌──────▼──────────────▼──────┐
            │  data/sessions.jsonl       │ ← Accumulate
            │  (JSONL format)            │
            │  Line 1: {turn 1 log}      │
            │  Line 2: {turn 2 log}      │
            │  Line 3: {session_end meta}│
            └──────────┬──────────────────┘
                       │
         ┌─────────────▼──────────────┐
         │  MetricsCollector         │
         │  (evaluation.py)          │
         │  • Load JSONL             │
         │  • Parse turns            │
         │  • Group by strategy      │
         └─────────────┬──────────────┘
                       │
        ┌──────────────▼──────────────┐
        │  metrics.py               │
        │  compute_all_metrics()    │
        │  • Context Retention      │
        │  • Error Repeat Rate      │
        │  • Token Efficiency       │
        │  • Response Coherence     │
        └──────────────┬─────────────┘
                       │
     ┌─────────────────▼──────────────┐
     │  report.py                    │
     ├─ export_turns_csv()           │
     │  → data/reports/turns_*.csv   │
     ├─ export_metrics_json()        │
     │  → data/reports/metrics_*.json│
     ├─ print_comparison_table()     │
     │  → Terminal table             │
     └────────────────┬──────────────┘
                      │
          ┌───────────▼────────┐
          │  eval_dashboard.py │
          │  • Charts & Graphs  │
          │  • Data Explorer    │
          │  • Raw metrics      │
          └────────────────────┘
```

---

## 📈 Metrics & Evaluation {#metrics}

### Dữ Liệu Được Thu Thập

**Per Turn (JSONL):**
```json
{
  "session_id": "s001_A",
  "strategy": "A",
  "turn_n": 1,
  "student_name": "Nguyễn Văn An",
  "topic": "Đạo hàm",
  "model_name": "meta-llama/llama-3.3-70b:free",
  "user_input": "f'(x) = x² - 3x... (sai không?)",
  "assistant_reply": "Lỗi phát hiện...",
  "timestamp_start": "2025-05-02T10:15:30.123",
  "timestamp_end": "2025-05-02T10:15:42.456",
  "latency_ms": 12333.0,
  "tokens_in_estimate": 45,
  "tokens_out_estimate": 180,
  "context_size_before": 2,
  "has_error": true,
  "error_type": "công thức",
  "error_severity": "high",
  "error_topic": "Đạo hàm",
  "subagents_called": ["diagnostic", "solver"],
  "is_probe_turn": false,
  "probe_question": "",
  "probe_score": -1.0,
  "student_model_snapshot": {
    "turn_count": 1,
    "total_errors": 1,
    "avg_mastery": 0.4
  }
}
```

### 4 Metrics Chính So Sánh

| Metric | Formula | Ý nghĩa | Tốt | Kém |
|--------|---------|---------|-----|-----|
| **Context Retention ↑** | avg(probe_scores) | Agent nhớ lỗi bao lâu? | 0.8 | 0.3 |
| **Error Repeat Rate ↓** | repeated_topics / total_topics | Học sinh lặp lại lỗi bao nhiêu? | 0.2 | 0.6 |
| **Token Efficiency ↑** | (useful_tokens / total_tokens) | Dùng token hiệu quả? | 0.7 | 0.4 |
| **Response Coherence ↑** | consistency_score | Phản hồi nhất quán? | 0.8 | 0.4 |

### Kết Quả Dự Kiến (Luận văn)

```
Strategy | Retention ↑ | RepeatErr ↓ | Efficiency | Coherence ↑ | Winner
---------|------------|-------------|-----------|-------------|--------
A        | 0.35       | 0.58        | 0.65      | 0.42        | ✗
B        | 0.52       | 0.42        | 0.68      | 0.58        | ⚠️
C        | 0.78       | 0.22        | 0.72      | 0.71        | ✅ ★
```

---

## 🚀 Cách Chạy & Sử Dụng

### Setup
```bash
cd math_tutor_deepagents_ver2
python3.11 -m venv venv311
source venv311/bin/activate  # Windows: venv311\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Chỉnh sửa .env: OPENROUTER_API_KEY=key_của_bạn
```

### Chạy ứng dụng chính
```bash
streamlit run app.py
# Mở http://localhost:8501
# Sidebar: chọn học sinh, strategy, model
# Bắt đầu chat
```

### Tạo dữ liệu thực nghiệm
```bash
# Option 1: Chạy app + chat thủ công
streamlit run app.py
# (Chọn strategy, chat 5-10 turn)

# Option 2: Tạo synthetic data
python synthetic_sessions.py --n-sessions 3 --strategy A
python synthetic_sessions.py --n-sessions 3 --strategy B
python synthetic_sessions.py --n-sessions 3 --strategy C
# Tạo 9 sessions tổng, ghi vào data/sessions.jsonl
```

### Xem kết quả
```bash
# Terminal: In bảng so sánh
python report.py table
# Output:
# Strategy | Sessions | Turns | Retention↑ | RepeatErr↓ | Coherence↑ | Tokens/T
# A        | 3        | 30    | 0.35       | 0.58       | 0.42       | 124.5
# B        | 3        | 30    | 0.52       | 0.42       | 0.58       | 136.2
# C        | 3        | 30    | 0.78       | 0.22       | 0.71       | 128.6 ★

# Export CSV
python report.py csv
# → data/reports/turns_20250502_143052.csv

# Export Metrics JSON
python report.py json
# → data/reports/metrics_20250502_143052.json

# Dashboard
streamlit run app.py
# → Click vào "Evaluation Dashboard" ở sidebar
# → Xem charts so sánh
```

---

## 📝 Tóm Tắt Kiến Trúc

```
┌──────────────────────────────────────────────────────────────┐
│                    MATH TUTOR ARCHITECTURE                   │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  APP LAYER:  app.py                                         │
│  ├─ Streamlit UI                                            │
│  └─ Chat interface                                          │
│                                                              │
│  CORE LAYER: tutor.py                                       │
│  ├─ TutorSession class                                      │
│  ├─ create_math_tutor() factory                             │
│  └─ 3 context strategies (A, B, C)                          │
│                                                              │
│  AGENT LAYER: subagents.py                                  │
│  ├─ Diagnostic agent                                        │
│  ├─ Solver agent                                            │
│  ├─ Generator agent                                         │
│  └─ Evaluator agent (NEW)                                   │
│                                                              │
│  STUDENT MODEL: student_model.py                            │
│  ├─ ErrorRecord (cấu trúc)                                 │
│  ├─ ExerciseRecord (cấu trúc)                              │
│  ├─ MasteryLevel (cấu trúc)                                │
│  └─ StudentModel class (quản lý state)                      │
│                                                              │
│  EVAL LAYER: evaluation.py                                  │
│  ├─ SessionLogger → JSONL                                   │
│  ├─ ContextMonitor → track context                          │
│  └─ EvaluationProbe → inject probe turns                    │
│                                                              │
│  METRICS: metrics.py                                        │
│  ├─ Context Retention Score                                 │
│  ├─ Error Repeat Rate                                       │
│  ├─ Token Efficiency                                        │
│  └─ Response Coherence Score                                │
│                                                              │
│  REPORT: report.py                                          │
│  ├─ CSV export                                              │
│  ├─ JSON export                                             │
│  └─ Terminal table                                          │
│                                                              │
│  DASHBOARD: pages/eval_dashboard.py                         │
│  ├─ Metrics table                                           │
│  ├─ Charts & graphs                                         │
│  └─ Raw data explorer                                       │
│                                                              │
│  SKILLS: skills/SKILL.md                                    │
│  └─ Knowledge base (Toán THPT)                              │
│                                                              │
│  SYNTHETIC: synthetic_sessions.py                           │
│  └─ Generate test data                                      │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

---

## 🎓 Đóng Góp Luận Văn

**Đóng góp kỹ thuật:**
- ✅ 3 chiến lược quản lý context (A baseline, B hybrid, C mới)
- ✅ StudentModel có cấu trúc để so sánh định lượng
- ✅ 4 metrics để đánh giá effectiveness
- ✅ EvaluationProbe để đo context retention
- ✅ Khung thực nghiệm tự động

**Kết luận (Dự kiến):**
- Strategy C (Student Model Memory) **tốt nhất** cho context management
- Retention score cao nhất (0.78 vs 0.35-0.52)
- Error repeat rate thấp nhất (0.22)
- Response coherence cao (0.71)
- Token efficiency cân bằng (0.72)

---

## 📚 Tài Liệu Tham Khảo

- [LangChain DeepAgents](https://docs.langchain.com/oss/python/deepagents/harness)
- [OpenRouter Free Models](https://openrouter.ai)
- [Streamlit Documentation](https://docs.streamlit.io/)
- HDSD.txt (hướng dẫn setup Tiếng Việt)
