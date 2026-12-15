"""
app.py — Streamlit Web UI cho Hệ thống Gia sư Toán THPT (phiên bản mở rộng)

Dựa trên: LangChain DeepAgents Harness (create_deep_agent)
Mở rộng: SessionLogger, ContextMonitor, EvaluationProbe, StudentModel

Chạy: streamlit run app.py
"""
import streamlit as st
from pathlib import Path
from dotenv import load_dotenv
import re

load_dotenv()


def fix_latex_delimiters(text: str) -> str:
    """Đổi \\(...\\) → $...$ và \\[...\\] → $$...$$ cho Streamlit render đúng."""
    if not text:
        return text
    text = re.sub(r'\\\[(.+?)\\\]', r'$$\1$$', text, flags=re.DOTALL)
    text = re.sub(r'\\\((.+?)\\\)', r'$\1$', text, flags=re.DOTALL)
    return text


# ── Cấu hình trang ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AI Gia sư Toán · DeepAgents",
    page_icon="📐",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.strategy-badge {
    display: inline-block;
    padding: 3px 12px;
    border-radius: 20px;
    font-size: 12px;
    font-weight: 700;
}
.badge-A { background: #fef3c7; color: #92400e; }
.badge-B { background: #dbeafe; color: #1e40af; }
.badge-C { background: #d1fae5; color: #065f46; }
.thesis-note {
    background: #f0f9ff;
    border-left: 4px solid #0284c7;
    padding: 8px 12px;
    border-radius: 4px;
    font-size: 13px;
    color: #0c4a6e;
    margin: 8px 0;
}
.metric-row {
    display: flex;
    gap: 8px;
    margin: 4px 0;
}
.probe-badge {
    background: #fdf4ff;
    border: 1px solid #d946ef;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    color: #7e22ce;
}
</style>
""", unsafe_allow_html=True)


# ── Session state ─────────────────────────────────────────────────────────────
def start_session(name: str, topic: str, strategy: str, model_name: str, probe_interval: int):
    from tutor import TutorSession
    st.session_state.session = TutorSession(
        strategy=strategy,
        student_name=name,
        topic=topic,
        model_name=model_name,
        probe_interval=probe_interval,
    )
    st.session_state.messages_ui = []
    st.session_state.started = True
    st.session_state.last_metrics = {}


if "started" not in st.session_state:
    st.session_state.started = False
    st.session_state.session = None
    st.session_state.messages_ui = []
    st.session_state.last_metrics = {}


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙️ Cài đặt")

    # Thông tin học sinh
    st.subheader("👤 Học sinh")
    sname = st.text_input("Tên", value="Nguyễn Văn An", key="sname")

    from sample_questions import get_topics
    topics = get_topics() + ["Nhập thủ công..."]
    sel_topic = st.selectbox("Chủ đề học", topics, key="sel_topic")
    if sel_topic == "Nhập thủ công...":
        sel_topic = st.text_input("Chủ đề:", value="Ôn tập Toán")

    # Chọn strategy
    st.subheader("🔬 Chiến lược Context (Luận văn)")
    st.markdown(
        '<div class="thesis-note">Chọn chiến lược để so sánh hiệu quả quản lý context '
        '— đây là đóng góp kỹ thuật chính của luận văn.</div>',
        unsafe_allow_html=True,
    )

    strategy = st.radio(
        "Chiến lược quản lý context:",
        options=["A", "B", "C"],
        index=2,
        format_func=lambda x: {
            "A": "A — Built-in Harness",
            "B": "B — MemoryMiddleware",
            "C": "C — Student Model Memory ★",
        }[x],
    )

    strategy_desc = {
        "A": "Chỉ dùng cơ chế built-in của DeepAgents: tóm tắt tự động khi >85% context + offload tool results lớn. Baseline đơn giản nhất.",
        "B": "Thêm MemoryMiddleware: lưu thông tin vào AGENTS.md, đọc lại mỗi phiên. Tốt hơn A nhưng không có cấu trúc.",
        "C": "Student Model Memory: MemoryMiddleware + student_model.md có cấu trúc (lỗi, bài tập, tiến độ). Đề xuất của luận văn — giữ đúng thông tin cần thiết.",
    }[strategy]
    st.caption(strategy_desc)

    # Probe interval
    st.subheader("🔬 Evaluation settings")
    probe_interval = st.slider(
        "Probe interval (turns)",
        min_value=3, max_value=10, value=5,
        help="Cứ N turns sẽ inject câu hỏi kiểm tra context retention",
    )

    # Chọn model
    st.subheader("🤖 Model (OpenRouter, miễn phí)")
    model_options = {
        "meta-llama/llama-3.3-70b-instruct:free": "LLAMA-3.3-70B",
        "google/gemma-4-31b-it:free": "GEMMA-4-31B",
        "google/gemma-3-27b-it:free": "GEMMA-3-27B",
        "openai/gpt-oss-120b:free": "GPT-OSS-120B",
        "openai/gpt-oss-20b:free": "GPT-OSS-20B",
    }
    sel_model = st.selectbox(
        "Model miễn phí:",
        options=list(model_options.keys()),
        format_func=lambda x: model_options[x],
        key="sel_model",
    )

    if st.button("🚀 Bắt đầu phiên mới", use_container_width=True, type="primary"):
        with st.spinner("Khởi tạo DeepAgent... (~10-20 giây lần đầu)"):
            start_session(sname, sel_topic, strategy, sel_model, probe_interval)
        st.rerun()

    st.divider()

    # Sample questions
    from sample_questions import get_by_topic
    sample = get_by_topic(sel_topic)
    if sample:
        st.subheader("📚 Bài tập mẫu")
        st.markdown(f"**Bài:** {sample['question']}")
        with st.expander("Đáp án đúng"):
            st.code(sample["correct_answer"])
        with st.expander("Bài làm sai mẫu (để demo)"):
            for i, wrong in enumerate(sample["demo_wrong_answers"], 1):
                st.markdown(f"**Sai {i}:** {wrong}")
                if st.button(f"📋 Dùng bài sai {i}", key=f"copy_{i}", use_container_width=True):
                    st.session_state["prefill"] = wrong
        st.caption(f"💡 Gợi ý: {sample['hint']}")

    st.divider()

    # Debug panel
    if st.session_state.started and st.session_state.session:
        sess = st.session_state.session
        st.subheader("🔍 Debug & Metrics")

        st.metric("Số turn", sess.turn_count)
        badge_class = f"badge-{strategy}"
        st.markdown(
            f'Chiến lược: <span class="strategy-badge {badge_class}">{sess.strategy_name}</span>',
            unsafe_allow_html=True,
        )
        st.caption(f"Session ID: `{sess.session_id[:20]}...`")
        st.caption(f"Model: `{sess.model_name}`")

        # Live metrics (MỚI)
        if st.session_state.last_metrics:
            m = st.session_state.last_metrics
            with st.expander("📊 Live Metrics", expanded=True):
                col1, col2 = st.columns(2)
                col1.metric("Lỗi phát hiện", m.get("total_errors", 0))
                col2.metric("Repeat rate", f"{m.get('error_repeat_rate', 0):.2f}")
                col1.metric("Mastery TB", f"{m.get('avg_mastery', 0):.2f}")
                col2.metric("Probe score", f"{m.get('avg_probe_score', -1):.2f}" if m.get('avg_probe_score', -1) >= 0 else "N/A")

        # Student model viewer (Strategy C)
        if strategy == "C":
            with st.expander("📋 Student Model File"):
                sm = sess.get_student_model()
                st.text(sm)

        with st.expander("📁 Working Directory"):
            st.code(sess.workdir)
            wd = Path(sess.workdir)
            if wd.exists():
                for f in wd.iterdir():
                    st.markdown(f"• `{f.name}` ({f.stat().st_size} bytes)")

        # Session summary button
        if st.button("📊 Xuất Session Summary", use_container_width=True):
            summary = sess.get_session_summary()
            st.json(summary)

        # Lưu StudentModel JSON
        if st.button("💾 Lưu Student Model JSON", use_container_width=True):
            path = sess.save_student_model_json()
            st.success(f"✓ Đã lưu: {path}")


# ── Main area ─────────────────────────────────────────────────────────────────
st.title("📐 AI Gia sư Toán")
st.caption(
    "Hệ thống đa agent trên **LangChain DeepAgents Harness** cho học sinh ôn Toán THPT. "
    "Luận văn Thạc sĩ MISIS 09.04.03"
)

if not st.session_state.started:
    st.info("👈 Chọn thông tin học sinh và nhấn **Bắt đầu phiên mới** ở sidebar.", icon="ℹ️")

    st.subheader("Kiến trúc hệ thống")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("""
**🎯 Orchestrator Agent**
- Điều phối toàn bộ phiên học
- Gọi sub-agents theo tình huống
- Đọc/ghi student_model.md (Strategy C)
- Sử dụng create_deep_agent()
""")
    with col2:
        st.markdown("""
**🔧 4 SubAgents (DeepAgents)**
- **Diagnostic**: phân tích lỗi → JSON
- **Solver**: giải từng bước có giải thích
- **Generator**: tạo bài tập tương tự
- **Evaluator**: tổng kết phiên học *(MỚI)*

Mỗi sub-agent có context RIÊNG BIỆT.
""")
    with col3:
        st.markdown("""
**🧠 3 Chiến lược + Evaluation *(MỚI)***
- **A**: built-in summarization/offload
- **B**: + AGENTS.md memory
- **C**: + student_model.md có cấu trúc ★

**Đo lường tự động:**
- Context Retention Score (probe mỗi N turns)
- Error Repeat Rate
- Token Efficiency
- Response Coherence
""")
    st.stop()

# Hiển thị lịch sử chat
for msg in st.session_state.messages_ui:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("is_probe"):
            st.markdown(
                f'<span class="probe-badge">🔬 Probe turn — score: {msg.get("probe_score", "N/A")}</span>',
                unsafe_allow_html=True,
            )

# Prefill từ nút "Dùng bài sai"
prefill = st.session_state.pop("prefill", "")
user_input = st.chat_input(f"Nhập bài làm hoặc câu hỏi về {sel_topic}...")
if prefill and not user_input:
    user_input = prefill

if user_input:
    st.session_state.messages_ui.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        with st.spinner("DeepAgent đang xử lý... (lần đầu có thể 10–20 giây)"):
            try:
                result = st.session_state.session.chat(user_input)
            except ValueError as e:
                st.error(f"Lỗi API: {e}")
                st.stop()
            except Exception as e:
                st.error(f"Lỗi: {e}")
                st.stop()

        result["reply"] = fix_latex_delimiters(result["reply"])
        st.markdown(result["reply"])

        # Probe indicator (MỚI)
        if result.get("is_probe"):
            score = result.get("probe_score", -1)
            score_str = f"{score:.4f}" if score >= 0 else "N/A"
            st.markdown(
                f'<div class="probe-badge">🔬 Probe turn — Context Retention Score: {score_str}</div>',
                unsafe_allow_html=True,
            )

        # Metadata row
        col1, col2, col3 = st.columns([2, 1, 1])
        with col2:
            badge = f"badge-{strategy}"
            st.markdown(
                f'<div style="text-align:right"><span class="strategy-badge {badge}">'
                f'Turn {result["turn_count"]}</span></div>',
                unsafe_allow_html=True,
            )
        with col3:
            if result.get("has_error"):
                st.markdown(
                    f'<div style="text-align:right; font-size:11px; color:#dc2626;">'
                    f'⚠ {result.get("error_type", "lỗi")}</div>',
                    unsafe_allow_html=True,
                )

        # Student model viewer (Strategy C)
        if strategy == "C" and result.get("student_model"):
            with st.expander("📋 Student Model (đã cập nhật)", expanded=False):
                st.text(result["student_model"])

        # Live metrics update
        if result.get("metrics"):
            st.session_state.last_metrics = result["metrics"]

    # Lưu vào UI messages
    st.session_state.messages_ui.append({
        "role": "assistant",
        "content": result["reply"],
        "is_probe": result.get("is_probe", False),
        "probe_score": result.get("probe_score", -1),
    })
