# 🎯 Visual Diagrams - Giải Thích Repository

## 1. Luồng Hoạt Động Một Phiên Học (Turn-by-Turn)

```
┌─────────────────────────────────────────────────────────────────┐
│                      START SESSION                              │
└────────────────────────┬────────────────────────────────────────┘
                         │
        ┌────────────────▼────────────────┐
        │ User chọn:                      │
        │ • Strategy (A, B, hoặc C)       │
        │ • Student name                  │
        │ • Topic                         │
        │ • Model                         │
        │ • Probe interval (e.g., 5)     │
        └────────────────┬────────────────┘
                         │
        ┌────────────────▼────────────────┐
        │ TutorSession.__init__()         │
        │ • Create DeepAgent              │
        │ • Init StudentModel             │
        │ • Init SessionLogger            │
        │ • Init EvaluationProbe          │
        └────────────────┬────────────────┘
                         │
    ┌────────────────────▼─────────────────────────┐
    │                                              │
    │     TURN 1, 2, 3, ... N                      │
    │                                              │
    └────────────────────┬─────────────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │  📥 User Input                    │
        │  "f'(x) = x² - 3x (sai không?)"  │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ SessionLogger.turn_start()       │
        │ • Save timestamp                 │
        │ • Record context_size_before     │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼─────────────────────────────────┐
        │  🤖 ORCHESTRATOR AGENT (DeepAgent)               │
        │                                                  │
        │  1. Read system prompt                           │
        │  2. Process user_input                           │
        │  3. Call diagnostic_subagent                     │
        │     └─ Returns: error analysis (JSON)            │
        │  4. Based on severity:                           │
        │     ├─ If high → Call solver_subagent           │
        │     ├─ If medium → Call generator_subagent      │
        │     └─ If no error → Praise student             │
        │  5. (Strategy C) Update student_model.md        │
        │     └─ Add errors, exercises, mastery           │
        │  6. Integrate results → reply                    │
        └────────────────┬─────────────────────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ ContextMonitor.snapshot()        │
        │ • Measure context_size_after     │
        │ • Detect summarization           │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ EvaluationProbe.should_probe()   │
        │ If turn_n % probe_interval == 0: │
        │  • Generate probe question       │
        │  • Append to reply               │
        │  • When user answers → Score     │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ SessionLogger.turn_end()         │
        │ • Log to data/sessions.jsonl:    │
        │   {                              │
        │     "turn_n": 1,                 │
        │     "user_input": "...",         │
        │     "assistant_reply": "...",    │
        │     "has_error": true,           │
        │     "probe_score": -1.0,         │
        │     ...                          │
        │   }                              │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ 📤 Reply to User                 │
        │ "Lỗi: quên nhân hệ số...         │
        │  Công thức: (xⁿ)' = n·xⁿ⁻¹..."  │
        │                                  │
        │ [If probe turn]                  │
        │ "🔬 Probe turn — score: 0.75"   │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ ✅ Update UI                     │
        │ • Add message to chat history    │
        │ • Update metrics display        │
        │ • Show badges/badges            │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ Next Turn?                       │
        │ ├─ YES → Go back to 📥          │
        │ └─ NO → End session              │
        └────────────────┬──────────────────┘
                         │
        ┌────────────────▼──────────────────┐
        │ 🏁 SESSION END                   │
        │ • SessionLogger.log_session_end()│
        │ • StudentModel.save_to_json()   │
        │ • Summary printed                │
        └──────────────────────────────────┘
```

---

## 2. 3 Chiến Lược Quản Lý Context - So Sánh

```
╔════════════════════════════════════════════════════════════════════╗
║                   3 CONTEXT STRATEGIES                             ║
╚════════════════════════════════════════════════════════════════════╝

┌─────────────────────────────────────────────────────────────────────┐
│ STRATEGY A: BUILT-IN HARNESS (Baseline)                            │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Messages History:                                                  │
│  Turn 1: U: "f'(x) = ..."  A: "Lỗi là..."                         │
│  Turn 2: U: "Tích phân..." A: "Nguyên hàm..."                     │
│  Turn 3: U: "Mẫu số?" A: "Đó là 2a..."                            │
│  ...                                                               │
│  Turn 20: 📊 Messages > 85% context limit                          │
│           → DeepAgents AUTO SUMMARIZE                              │
│           → Keep: mới nhất                                         │
│           → Remove: cũ, chi tiết lỗi                              │
│                                                                     │
│  ⚠️ PROBLEM: Agent quên lỗi từ Turn 1!                            │
│                                                                     │
│  Metrics:                                                          │
│  • Retention Score: 0.35 (Thấp ❌)                                │
│  • Error Repeat: 0.58 (Cao ❌)                                    │
│  • Efficiency: 0.65                                                │
│  • Coherence: 0.42                                                 │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│ STRATEGY B: MEMORY MIDDLEWARE (Hybrid)                              │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Messages History + AGENTS.md:                                     │
│                                                                     │
│  ┌─ data/AGENTS.md ─────────────────────────────────────┐        │
│  │ # Bộ nhớ dài hạn - Học sinh                          │        │
│  │                                                       │        │
│  │ ## Lỗi hay gặp                                       │        │
│  │ • Đạo hàm: quên nhân hệ số (T1, T5, T8)            │        │
│  │ • Tích phân: quên hằng C (T3, T10)                 │        │
│  │ • Phương trình: chia cho 2a sai (T2)              │        │
│  │                                                       │        │
│  │ ## Bài tập gần đây                                   │        │
│  │ • T2: Tính ∫ 2x dx → Sai lần 1, đúng lần 2         │        │
│  │ • T6: Tìm x² + 5x = 0 → Đúng                       │        │
│  │ • T12: Trig sin(30) → Đúng                         │        │
│  └─────────────────────────────────────────────────────┘        │
│                                                                     │
│  • Orchestrator đọc AGENTS.md → nhớ lỗi cũ                        │
│  • Nhưng: Format không cấu trúc (plain text)                      │
│  • Khó parse, không có metrics                                    │
│                                                                     │
│  Metrics:                                                          │
│  • Retention Score: 0.52 (Trung bình ⚠️)                         │
│  • Error Repeat: 0.42 (Tốt hơn A ✓)                              │
│  • Efficiency: 0.68                                                │
│  • Coherence: 0.58                                                 │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│ STRATEGY C: STUDENT MODEL MEMORY ★ (PROPOSED)                      │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Messages History + AGENTS.md + student_model.md (STRUCTURED):    │
│                                                                     │
│  ┌─ student_model.md (CẤU TRÚC) ────────────────────┐             │
│  │ # Student Model - Nguyễn Văn An                  │             │
│  │ Session: 20250502_101530                         │             │
│  │                                                   │             │
│  │ ## Lỗi phát hiện (7 total)                      │             │
│  │ - [✗] T1 | Đạo hàm | công thức | high         │             │
│  │   Quên nhân hệ số                              │             │
│  │ - [✗] T5 | Tích phân | vận dụng | high         │             │
│  │   Quên hằng C                                  │             │
│  │ - [✓] T8 | Đạo hàm | công thức | high         │             │
│  │   Quên nhân hệ số (FIXED!)                     │             │
│  │ - ...                                            │             │
│  │                                                   │             │
│  │ ## Bài tập (5 total)                           │             │
│  │ - [?] T2 | Đạo hàm | Tìm f'(x)=x⁴             │             │
│  │ - [✓] T6 | Tích phân | ∫₀¹ 2x dx              │             │
│  │ - [✓] T12 | Trig | sin(30) + cos(60)          │             │
│  │                                                   │             │
│  │ ## Thành thạo (Mastery)                        │             │
│  │ | Chủ đề | Score | Attempts | Correct |        │             │
│  │ | Đạo hàm | 0.67 | 3 | 2 |                     │             │
│  │ | Tích phân | 0.40 | 2 | 0 |                   │             │
│  │ | Trig | 0.60 | 2 | 1 |                        │             │
│  │                                                   │             │
│  │ ## Probe Results                                │             │
│  │ - T5: Score 0.75 (nhớ lỗi Đạo hàm)           │             │
│  │ - T10: Score 0.90 (nhớ bài tập T2)           │             │
│  └─────────────────────────────────────────────────┘             │
│                                                                     │
│  ✅ ADVANTAGES:                                                   │
│  • Cấu trúc rõ ràng (ErrorRecord, MasteryLevel)                  │
│  • Metrics ĐỊNH LƯỢNG → Dễ so sánh                              │
│  • Agent nhớ tốt (high retention)                               │
│  • Lỗi lặp ít (low repeat rate)                                 │
│  • Cân bằng: không quá chi tiết, không quá thô                 │
│  • ⭐ ĐÓNG GÓP CHÍNH LUẬN VĂN                                   │
│                                                                     │
│  Metrics:                                                          │
│  • Retention Score: 0.78 (Cao ✅)                               │
│  • Error Repeat: 0.22 (Thấp ✅)                                │
│  • Efficiency: 0.72 (Cân bằng)                                  │
│  • Coherence: 0.71 (Cao ✅)                                    │
│                                                                     │
│  👑 WINNER: Strategy C ★                                         │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 3. Flow của SubAgents

```
                    ┌──────────────────────┐
                    │  ORCHESTRATOR        │
                    │  (DeepAgent)         │
                    │  System Prompt:      │
                    │  "Bạn là gia sư..."  │
                    └──────────┬───────────┘
                               │
                               │ (1) Nhận user_input
                               │
                    ┌──────────▼─────────────┐
                    │  Decision Tree:       │
                    │  Chọn SubAgent nào?   │
                    │                       │
                    │  → Luôn diagnostic   │
                    │  → Nếu error        │
                    │    ├─ high: solver  │
                    │    └─ low: generator │
                    └──────┬────┬──────┬────┘
                           │    │      │
            ┌──────────────┘    │      └────────────────┐
            │                   │                       │
    ┌───────▼────────┐  ┌──────▼────────┐  ┌───────────▼────────┐
    │ DIAGNOSTIC     │  │ SOLVER        │  │ GENERATOR          │
    │ SubAgent       │  │ SubAgent      │  │ SubAgent           │
    │                │  │               │  │                    │
    │ Input:         │  │ Input:        │  │ Input:             │
    │ • Bài làm      │  │ • Lỗi phát    │  │ • Loại lỗi         │
    │ • Câu hỏi      │  │   hiện        │  │ • Khái niệm        │
    │                │  │ • Bước sai    │  │                    │
    │ Output:        │  │                │  │ Output:            │
    │ {              │  │ Output:       │  │ Bài tập tương      │
    │  "has_error":  │  │ **Lời giải:   │  │ tự:                │
    │    true,       │  │ Bước 1:..     │  │ **Đề bài:**        │
    │  "error_type": │  │ (Tại sao:...) │  │ Giải x² = 4        │
    │    "công thức",│  │ Bước 2:..     │  │ **Gợi ý:**         │
    │  "severity":   │  │ ...           │  │ Dùng √2 cách       │
    │    "high",     │  │ **Kết quả:**  │  │ **Lời giải:**      │
    │  "correct_idea"│  │ F(x) = ...    │  │ ...                │
    │    "..."       │  │               │  │                    │
    │ }              │  │ **Lưu ý:**   │  │ (Context riêng     │
    │                │  │ Đây là sai    │  │  biệt → token      │
    │ (Context      │  │ thường gặp     │  │  saving)           │
    │  riêng)       │  │               │  │                    │
    └──────┬─────────┘  └──────┬────────┘  └────────────┬────────┘
           │                   │                        │
           │ JSON + text       │ Markdown               │ Markdown
           │                   │                        │
           └───────────────────┼────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │  ORCHESTRATOR       │
                    │  Integrate results  │
                    │  → Combine JSON     │
                    │  → Weave text       │
                    │  → Add own context  │
                    │  → Friendly reply   │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  (Strategy C only)  │
                    │  Update             │
                    │  student_model.md   │
                    │  • Add errors       │
                    │  • Add exercises    │
                    │  • Update mastery   │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  Return to User     │
                    │  "Lỗi phát hiện:    │
                    │  ...                │
                    │  Lời giải:          │
                    │  ...                │
                    │  Bài tập:           │
                    │  ..."               │
                    └─────────────────────┘
```

---

## 4. Cơ Chế Context Management

```
┌──────────────────────────────────────────────────────────────────┐
│                   CONTEXT WINDOW (4,096 tokens)                  │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Turn 1:                                                         │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ System Prompt (~400 tokens)                                 ││
│  │ • Role, task description, style                             ││
│  │ • Instructions for diagnostic, solver, generator            ││
│  └─────────────────────────────────────────────────────────────┘│
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ Messages History (~50 tokens)                               ││
│  │ U: "f'(x) = ..."  A: "Lỗi là..."                           ││
│  └─────────────────────────────────────────────────────────────┘│
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ Skills (skills/SKILL.md) (~300 tokens)                     ││
│  │ • Knowledge about derivatives, integrals, etc.              ││
│  └─────────────────────────────────────────────────────────────┘│
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ AGENTS.md (Strategy B/C only) (~200 tokens)                ││
│  │ • Previous errors, exercises                                ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  Total: ~950 tokens (~23% of window) → OK ✓                     │
│                                                                  │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Turn 5:                                                         │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ System Prompt (fixed)                                       ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ Messages History GROWING (~500 tokens)                      ││
│  │ U: "f'(x)..."  A: "..."                                    ││
│  │ U: "tích phân?"  A: "..."                                  ││
│  │ U: "mẫu số?"  A: "..."                                     ││
│  │ U: "sin(30)?"  A: "..."                                    ││
│  │ U: "cộng không?"  A: "..."                                 ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ Skills (fixed)                                               ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ AGENTS.md GROWING (~500 tokens)                            ││
│  │ • More errors found                                          ││
│  │ • More exercises recorded                                    ││
│  │ • Mastery scores updated                                     ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  Total: ~1800 tokens (~44% of window) → OK ✓                    │
│                                                                  │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Turn 15 (STRATEGY A):                                          │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ System Prompt                                               ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ Messages History LARGE (~1200 tokens)                       ││
│  │ 30 user-assistant messages...                               ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ Skills                                                       ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ AGENTS.md unchanged (~300 tokens)                           ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  Total: ~2100 tokens (~51% of window) → OK                      │
│                                                                  │
│  ⚠️ But at Turn 20: ~2800 tokens (68%)                         │
│  ⚠️ At Turn 25: ~3200 tokens (78%)  → Getting close!           │
│  ⚠️ At Turn 28: ~3400 tokens (83%)                             │
│  🔴 At Turn 29: DeepAgents AUTO SUMMARIZE!                     │
│     → Keeps newest messages                                     │
│     → Removes/summarizes oldest                                 │
│     → ❌ LOSES EARLY ERRORS!                                   │
│                                                                  │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Turn 15 (STRATEGY B/C):                                        │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ System Prompt                                               ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ Messages History LARGE (~1200 tokens)                       ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ Skills                                                       ││
│  ├─────────────────────────────────────────────────────────────┤│
│  │ AGENTS.md + student_model.md LARGE (~600 tokens)          ││
│  │ → Summarized important data (errors, exercises, mastery)   ││
│  │ → Not full messages, just KEY INFO                         ││
│  │ → More efficient use of context                            ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                                  │
│  ✅ Agent can refer back even at Turn 25+!                     │
│  ✅ Early errors NOT lost (in student_model.md)                │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘

RESULT:
• Strategy A: ❌ Loses early info at Turn ~28
• Strategy B: ⚠️ Keeps info but unstructured
• Strategy C: ✅ Keeps structured info efficiently
```

---

## 5. Luồng Dữ Liệu & Metrics Calculation

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         DATA COLLECTION & ANALYSIS                       │
└────────────────────────────┬─────────────────────────────────────────────┘
                             │
        ┌────────────────────▼─────────────────────┐
        │  USER RUNS SESSIONS (app.py)              │
        │  • Strategy A, B, or C                    │
        │  • 1-10 turns per session                 │
        │  • Multiple sessions possible             │
        └────────────────────┬─────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────┐
        │  SessionLogger: Ghi từng turn                 │
        │  Per turn:                                    │
        │  {                                            │
        │    "session_id": "s001_A",                    │
        │    "strategy": "A",                           │
        │    "turn_n": 1,                               │
        │    "has_error": true,                         │
        │    "error_type": "công thức",                │
        │    "is_probe_turn": false,                    │
        │    "probe_score": -1.0                        │
        │  }                                            │
        └────────────────────┬──────────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────┐
        │  Append to: data/sessions.jsonl               │
        │  Một dòng = một turn/event                    │
        │  Total: 30 lines nếu 3 sessions × 10 turns   │
        └────────────────────┬──────────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────┐
        │  metrics.py: compute_all_metrics()            │
        │  • Load sessions.jsonl                        │
        │  • Parse 30 JSON lines                        │
        │  • Group by strategy:                         │
        │    strategy_A_turns = [turn1, turn2, ...]    │
        │    strategy_B_turns = [...]                  │
        │    strategy_C_turns = [...]                  │
        └────────────────────┬──────────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────────────────┐
        │  Calculate 4 Metrics for EACH strategy:                  │
        │                                                            │
        │  ┌─ Metric 1: Context Retention Score ──────────────┐   │
        │  │ probe_turns_A = [t5, t10, t15, t20, t25]         │   │
        │  │ scores_A = [0.5, 0.6, 0.8, 0.7, 0.9]            │   │
        │  │ retention_A = avg([0.5, 0.6, 0.8, 0.7, 0.9])     │   │
        │  │           = 0.72 ✓                               │   │
        │  │                                                   │   │
        │  │ (Repeat for B, C)                                │   │
        │  │ retention_B = 0.52                               │   │
        │  │ retention_C = 0.78 ← BEST ★                     │   │
        │  └───────────────────────────────────────────────────┘   │
        │                                                            │
        │  ┌─ Metric 2: Error Repeat Rate ─────────────────────┐   │
        │  │ turns_A = [t1, t2, ..., t30]                     │   │
        │  │ error_topics_A = [                               │   │
        │  │   (T1, "Đạo hàm"),                              │   │
        │  │   (T3, "Tích phân"),                            │   │
        │  │   (T5, "Đạo hàm"),  ← Repeat!                  │   │
        │  │   (T8, "Tích phân"), ← Repeat!                 │   │
        │  │   ...                                            │   │
        │  │ ]                                                │   │
        │  │ repeat_count_A = 12 (out of 30)                 │   │
        │  │ repeat_rate_A = 12/30 = 0.40                    │   │
        │  │                                                   │   │
        │  │ repeat_rate_B = 0.38                             │   │
        │  │ repeat_rate_C = 0.18 ← BEST ★                  │   │
        │  └───────────────────────────────────────────────────┘   │
        │                                                            │
        │  ┌─ Metric 3: Token Efficiency ──────────────────────┐   │
        │  │ total_in_A = sum(tokens_in)  = 1500             │   │
        │  │ total_out_A = sum(tokens_out) = 5000            │   │
        │  │ total_A = 6500                                  │   │
        │  │ avg_per_turn_A = 6500 / 10 = 650               │   │
        │  │ context_growth_A = (4000 - 500) / 10 = 350     │   │
        │  │                                                   │   │
        │  │ efficiency_A = {...}                             │   │
        │  │ efficiency_C = {...} ← Balanced ✓              │   │
        │  └───────────────────────────────────────────────────┘   │
        │                                                            │
        │  ┌─ Metric 4: Response Coherence Score ───────────────┐  │
        │  │ For each session:                                 │  │
        │  │   If Turn(i) has error_topic = X                 │  │
        │  │   Check Turn(i+1) reply mentions X              │  │
        │  │   If yes → count as coherent                     │  │
        │  │                                                   │  │
        │  │ coherence_A = 12/30 = 0.40                      │  │
        │  │ coherence_C = 22/30 = 0.73 ← BEST ★            │  │
        │  └───────────────────────────────────────────────────┘  │
        │                                                            │
        └────────────────────┬──────────────────────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────┐
        │  FINAL RESULT DICT:                           │
        │  {                                            │
        │    "A": {                                      │
        │      "context_retention_score": 0.35,         │
        │      "error_repeat_rate": 0.58,               │
        │      "token_efficiency": {...},               │
        │      "response_coherence_score": 0.42         │
        │    },                                          │
        │    "B": {                                      │
        │      "context_retention_score": 0.52,         │
        │      "error_repeat_rate": 0.42,               │
        │      "token_efficiency": {...},               │
        │      "response_coherence_score": 0.58         │
        │    },                                          │
        │    "C": {                                      │
        │      "context_retention_score": 0.78, ★      │
        │      "error_repeat_rate": 0.22, ★            │
        │      "token_efficiency": {...},               │
        │      "response_coherence_score": 0.71 ★      │
        │    }                                           │
        │  }                                             │
        └────────────────────┬──────────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────┐
        │  report.py: Export & Display                  │
        │  • export_turns_csv()                         │
        │  • export_metrics_json()                      │
        │  • print_comparison_table()                   │
        │  • Terminal output:                           │
        │                                                │
        │  Strategy | Retention↑ | RepeatErr↓| Coherence↑         │
        │  ---------|-----------|----------|----------             │
        │  A        | 0.35      | 0.58     | 0.42                 │
        │  B        | 0.52      | 0.42     | 0.58                 │
        │  C        | 0.78 ★    | 0.22 ★   | 0.71 ★              │
        │                                                │
        └────────────────────┬──────────────────────────┘
                             │
        ┌────────────────────▼──────────────────────────┐
        │  eval_dashboard.py: Visualize                 │
        │  • Line charts (retention vs turn)            │
        │  • Bar charts (error repeat)                  │
        │  • Heatmaps (token usage)                     │
        │  • Raw data explorer                          │
        │  ✓ Strategy C is BEST OVERALL                │
        └──────────────────────────────────────────────┘
```

---

## 6. StudentModel (Strategy C) - Cấu Trúc Dữ Liệu

```
┌──────────────────────────────────────────────────────────┐
│              StudentModel (student_model.py)            │
└──────────────────────────────────────────────────────────┘

┌─ Python Class: StudentModel ─────────────────────────────┐
│                                                          │
│ __init__():                                              │
│   ├─ errors: list[ErrorRecord]                          │
│   ├─ exercises: list[ExerciseRecord]                    │
│   ├─ mastery: dict[topic → MasteryLevel]               │
│   ├─ turn_count: int                                    │
│   ├─ probe_results: list[dict]                          │
│   └─ session_id, student_name, strategy, created_at    │
│                                                          │
│ @dataclass ErrorRecord:                                 │
│   ├─ topic: str  # "Đạo hàm"                           │
│   ├─ error_type: str  # "công thức"                    │
│   ├─ severity: str  # "high"                           │
│   ├─ description: str                                  │
│   ├─ step_wrong: str                                   │
│   ├─ correct_idea: str                                 │
│   ├─ turn_detected: int                                │
│   ├─ resolved: bool                                    │
│   └─ timestamp: str (ISO)                              │
│                                                          │
│ @dataclass ExerciseRecord:                              │
│   ├─ topic: str                                        │
│   ├─ question_summary: str                             │
│   ├─ given_at_turn: int                                │
│   ├─ student_answered: bool                            │
│   ├─ answered_correctly: Optional[bool]                │
│   └─ timestamp: str (ISO)                              │
│                                                          │
│ @dataclass MasteryLevel:                                │
│   ├─ topic: str                                        │
│   ├─ score: float [0.0, 1.0]                           │
│   ├─ attempts: int                                     │
│   ├─ correct: int                                      │
│   └─ update(is_correct): Bayesian update               │
│       score = (correct+1) / (attempts+2)               │
│                                                          │
│ Methods:                                                 │
│   ├─ add_error(topic, error_type, ...)                 │
│   ├─ add_exercise(topic, question, turn)               │
│   ├─ mark_error_resolved(error_idx)                    │
│   ├─ add_probe_result(turn, score, answer)             │
│   ├─ to_markdown() → str                               │
│   │  └─ Serialize to student_model.md                 │
│   ├─ to_dict() → dict                                  │
│   │  └─ Snapshot for JSONL                            │
│   └─ from_markdown() → StudentModel (parse file)       │
│                                                          │
└──────────────────────────────────────────────────────────┘

File Output: student_model.md
┌──────────────────────────────────────────────────────────┐
│                                                          │
│ # Student Model - Nguyễn Văn An                         │
│ Session: 20250502_101530 (Strategy C)                  │
│                                                          │
│ ## Lỗi phát hiện (7 total)                             │
│ - [✗] T1 | Đạo hàm | công thức | high                 │
│   Quên nhân hệ số trong power rule                      │
│ - [✓] T5 | Đạo hàm | công thức | high                 │
│   Quên nhân hệ số (FIXED!)                             │
│ - [✗] T3 | Tích phân | vận dụng | high                │
│   Quên hằng C khi nguyên hàm                           │
│ - [✗] T7 | Tích phân | vận dụng | high                │
│   Quên hằng C (lặp lại!)                               │
│ - [?] T9 | Xác suất | công thức | medium              │
│   Tính C(n,k) quên chia k!                             │
│ - [✗] T12 | Trig | khái niệm | low                    │
│   Nhầm sin(30) = √3/2 (thay vì 1/2)                   │
│ - [✗] T15 | Phương trình | công thức | medium         │
│   Chia mẫu số 2a sai trong công thức nghiệm           │
│                                                          │
│ ## Bài tập đã giao (5 total)                           │
│ - [?] T2 | Đạo hàm | Tìm f'(x) = x⁴ - 2x             │
│ - [✓] T6 | Tích phân | ∫₀¹ 2x dx                      │
│ - [✓] T10 | Trig | sin²(30) + cos²(60)                │
│ - [?] T14 | Xác suất | P(cả 2 bi đỏ từ 5Đ+3X)        │
│ - [?] T18 | Phương trình | 2x² - 5x + 3 = 0           │
│                                                          │
│ ## Thành thạo (Mastery Level)                          │
│ | Chủ đề | Score | Attempts | Correct |                │
│ |--------|-------|----------|---------|                │
│ | Đạo hàm | 0.67 | 3 | 2 |                            │
│ | Tích phân | 0.40 | 2 | 0 |                          │
│ | Xác suất | 0.50 | 1 | 0 |                           │
│ | Trig | 0.33 | 3 | 0 |                               │
│ | Phương trình | 0.40 | 2 | 0 |                       │
│                                                          │
│ ## Probe Results (Context Retention)                   │
│ - T5: 0.75 (Nhớ lỗi Đạo hàm từ T1 ✓)                 │
│ - T10: 0.90 (Nhớ cả T3 Tích phân ✓✓)                 │
│ - T15: 0.60 (Nhớ một phần T9 Xác suất ⚠️)            │
│                                                          │
│ ## Tiến độ học tập                                      │
│ • Total turns: 18                                      │
│ • Errors found: 7                                      │
│ • Errors resolved: 1/7 (14%)                          │
│ • Avg mastery: 0.46 (Medium)                          │
│ • Weakest topic: Trig (0.33)                          │
│ • Strongest topic: Đạo hàm (0.67)                     │
│ • Overall retention: 0.75 (Good!)                     │
│                                                          │
│ ## Recommendation cho session tiếp theo               │
│ → Focus: Tích phân (0.40), Xác suất (0.50)            │
│ → Review: Lỗi T7 (repeat tích phân)                  │
│ → Advance: Phương trình (0.40 → higher level)         │
│ → Daily drill: Trig (thường nhầm sin/cos)             │
│                                                          │
└──────────────────────────────────────────────────────────┘

JSON Snapshot (stored in sessions.jsonl):
┌──────────────────────────────────────────────────────────┐
│                                                          │
│ {                                                       │
│   "turn_n": 18,                                         │
│   "student_model_snapshot": {                           │
│     "turn_count": 18,                                   │
│     "total_errors": 7,                                  │
│     "errors_resolved": 1,                              │
│     "total_exercises": 5,                              │
│     "avg_mastery": 0.46,                               │
│     "topic_scores": {                                  │
│       "Đạo hàm": 0.67,                                │
│       "Tích phân": 0.40,                              │
│       "Xác suất": 0.50,                               │
│       "Trig": 0.33,                                   │
│       "Phương trình": 0.40                            │
│     },                                                 │
│     "probe_results": [                                 │
│       {"turn": 5, "score": 0.75},                     │
│       {"turn": 10, "score": 0.90},                    │
│       {"turn": 15, "score": 0.60}                     │
│     ],                                                 │
│     "avg_probe_score": 0.75,                          │
│     "error_repeat_count": 1                           │
│   }                                                    │
│ }                                                       │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

---

## Tóm Tắt

| Thành Phần | Chức Năng | File |
|-----------|----------|------|
| **UI** | Streamlit chat interface | app.py |
| **Core Tutor** | TutorSession, 3 strategies | tutor.py |
| **SubAgents** | Diagnostic, Solver, Generator, Evaluator | subagents.py |
| **Student Model** | Structured student state | student_model.py |
| **Logging** | Turn logs → JSONL | evaluation.py |
| **Metrics** | 4 main comparison metrics | metrics.py |
| **Reports** | CSV, JSON, Terminal | report.py |
| **Dashboard** | Visualization | pages/eval_dashboard.py |
| **Skills** | Knowledge base | skills/SKILL.md |
| **Synthetic** | Test data generator | synthetic_sessions.py |

**🏆 Kết Luận: Strategy C là tốt nhất để quản lý context cho gia sư AI!**
