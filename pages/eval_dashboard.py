"""
pages/eval_dashboard.py — Dashboard đánh giá thực nghiệm (Streamlit Multipage)

Hiển thị:
1. Bảng tóm tắt 4 metrics theo strategy
2. Chart: Context Retention Score theo turn
3. Chart: Error Repeat Rate theo session
4. Chart: Token usage so sánh
5. Chart: Latency distribution
6. Raw data explorer

Chạy từ root project: streamlit run app.py (dashboard tự xuất hiện trong sidebar)
"""
import json
from pathlib import Path

import streamlit as st

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Evaluation Dashboard · Math Tutor",
    page_icon="📊",
    layout="wide",
)

# ── Import evaluation modules ─────────────────────────────────────────────────
try:
    from evaluation import MetricsCollector, SESSIONS_FILE
    from metrics import (
        compute_all_metrics,
        metrics_summary_table,
        retention_by_turn,
        error_repeat_timeline,
        token_usage_per_turn,
    )
    from report import export_turns_csv, export_metrics_json, generate_markdown_report
    MODULES_OK = True
except ImportError as e:
    MODULES_OK = False
    IMPORT_ERROR = str(e)

# ── Styles ────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
.metric-card {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 16px;
    text-align: center;
}
.strategy-A { border-top: 4px solid #f59e0b; }
.strategy-B { border-top: 4px solid #3b82f6; }
.strategy-C { border-top: 4px solid #10b981; }
.better { color: #059669; font-weight: bold; }
.worse  { color: #dc2626; }
</style>
""", unsafe_allow_html=True)

st.title("📊 Evaluation Dashboard")
st.caption(
    "So sánh 3 chiến lược quản lý context: **A** (Built-in) · **B** (MemoryMiddleware) · **C** (Student Model Memory ★)"
)

if not MODULES_OK:
    st.error(f"Lỗi import modules: {IMPORT_ERROR}")
    st.info("Đảm bảo bạn đang chạy từ thư mục root project.")
    st.stop()

# ── Load data ─────────────────────────────────────────────────────────────────
collector = MetricsCollector(SESSIONS_FILE)
turns = collector.get_turn_logs()
all_logs = collector.load_logs()

if not turns:
    st.warning("⚠️ Chưa có dữ liệu. Hãy:")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
**Cách 1 — Chạy session thật:**
1. Quay lại trang chính
2. Chọn strategy và bắt đầu chat
3. Quay lại dashboard này
        """)
    with col2:
        st.markdown("""
**Cách 2 — Tạo dữ liệu synthetic:**
```bash
python synthetic_sessions.py --n-sessions 3
```
        """)
    if st.button("🔄 Tạo dữ liệu synthetic ngay (27 sessions)", type="primary"):
        with st.spinner("Đang tạo dữ liệu..."):
            try:
                from synthetic_sessions import run_synthetic_experiment
                run_synthetic_experiment(n_sessions_per_strategy=3, n_turns=10)
                st.success("✓ Đã tạo xong! Refresh trang để xem kết quả.")
                st.rerun()
            except Exception as e:
                st.error(f"Lỗi: {e}")
    st.stop()

# Tính metrics
metrics = compute_all_metrics(SESSIONS_FILE)
summary_rows = metrics_summary_table(metrics)

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📋 Tổng quan",
    "🎯 Context Retention",
    "🔁 Error Repeat",
    "💡 Token & Latency",
    "🗂 Raw Data",
])

# ────────────────────────────────────────────────────────────────────────────────
# TAB 1: Tổng quan
# ────────────────────────────────────────────────────────────────────────────────
with tab1:
    st.subheader("Bảng tóm tắt 4 metrics chính")

    STRATEGY_COLORS = {"A": "#f59e0b", "B": "#3b82f6", "C": "#10b981"}
    STRATEGY_LABELS = {
        "A": "A — Built-in Harness",
        "B": "B — MemoryMiddleware",
        "C": "C — Student Model ★",
    }

    cols = st.columns(len(metrics))
    for idx, (strategy, m) in enumerate(sorted(metrics.items())):
        te = m.get("token_efficiency", {})
        with cols[idx]:
            color = STRATEGY_COLORS.get(strategy, "#888")
            st.markdown(
                f'<div style="border-top: 4px solid {color}; '
                f'background: #f8fafc; border-radius: 8px; padding: 16px; text-align: center;">'
                f'<h3 style="color:{color}; margin:0">{STRATEGY_LABELS.get(strategy, strategy)}</h3>'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.metric("Sessions", m["n_sessions"])
            st.metric("Turns", m["n_turns"])

            crs = m["context_retention_score"]
            st.metric(
                "Context Retention ↑",
                f"{crs:.4f}" if crs >= 0 else "N/A",
                help="Cao hơn = agent nhớ context tốt hơn",
            )

            err = m["error_repeat_rate"]
            st.metric(
                "Error Repeat Rate ↓",
                f"{err:.4f}" if err >= 0 else "N/A",
                delta=f"{err:.4f}" if err >= 0 else None,
                delta_color="inverse",
                help="Thấp hơn = học sinh ít lặp lỗi cũ = tốt hơn",
            )

            coh = m["response_coherence_score"]
            st.metric(
                "Coherence Score ↑",
                f"{coh:.4f}" if coh >= 0 else "N/A",
                help="Cao hơn = phản hồi nhất quán hơn",
            )

            st.metric("Avg Latency", f"{m['avg_latency_ms']:.0f} ms")
            st.metric("Avg Tokens Out/Turn", f"{te.get('avg_tokens_out_per_turn', 0):.1f}")

    # Bảng đầy đủ
    st.divider()
    st.subheader("Bảng so sánh đầy đủ")
    if summary_rows:
        st.dataframe(summary_rows, use_container_width=True)

    # Export buttons
    st.divider()
    st.subheader("📥 Export báo cáo")
    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("📊 Export CSV", use_container_width=True):
            path = export_turns_csv()
            st.success(f"✓ Đã export: {path}")
    with col2:
        if st.button("📋 Export JSON", use_container_width=True):
            path = export_metrics_json()
            st.success(f"✓ Đã export: {path}")
    with col3:
        if st.button("📝 Generate Markdown Report", use_container_width=True):
            path = generate_markdown_report()
            st.success(f"✓ Đã tạo: {path}")
            content = path.read_text(encoding="utf-8")
            st.download_button(
                "⬇️ Download Report",
                data=content,
                file_name=path.name,
                mime="text/markdown",
            )


# ────────────────────────────────────────────────────────────────────────────────
# TAB 2: Context Retention
# ────────────────────────────────────────────────────────────────────────────────
with tab2:
    st.subheader("🎯 Context Retention Score theo turn")
    st.caption(
        "Đo khả năng agent nhớ thông tin từ đầu session. "
        "Được đo bằng cách inject câu hỏi probe mỗi 5 turns."
    )

    probe_data = [t for t in turns if t.get("is_probe_turn") and t.get("probe_score", -1) >= 0]

    if not probe_data:
        st.info(
            "Chưa có dữ liệu probe. Probe được inject mỗi 5 turns. "
            "Hãy chạy session ít nhất 5 turns hoặc dùng synthetic data."
        )
    else:
        # Vẽ chart bằng Streamlit native (không cần plotly)
        import pandas as pd

        df_probe = pd.DataFrame(probe_data)[["session_id", "strategy", "turn_n", "probe_score"]]

        # Avg per strategy per turn
        avg_by_strategy = (
            df_probe.groupby(["strategy", "turn_n"])["probe_score"]
            .mean()
            .reset_index()
            .rename(columns={"probe_score": "avg_retention", "turn_n": "Turn"})
        )

        col1, col2 = st.columns([2, 1])
        with col1:
            # Pivot để vẽ line chart
            pivot = avg_by_strategy.pivot(index="Turn", columns="strategy", values="avg_retention")
            st.line_chart(pivot, use_container_width=True, height=300)
            st.caption("Trục Y: Context Retention Score (0→1). Cao hơn = tốt hơn.")

        with col2:
            st.markdown("**Trung bình theo strategy:**")
            for strategy in sorted(df_probe["strategy"].unique()):
                avg = df_probe[df_probe["strategy"] == strategy]["probe_score"].mean()
                color = STRATEGY_COLORS.get(strategy, "#888")
                st.markdown(
                    f'<span style="color:{color}; font-size:20px; font-weight:bold;">{strategy}</span>: '
                    f'<span style="font-size:20px;">{avg:.4f}</span>',
                    unsafe_allow_html=True,
                )

        st.divider()
        st.markdown("**Dữ liệu probe chi tiết:**")
        st.dataframe(df_probe, use_container_width=True)

    # Giải thích
    with st.expander("ℹ️ Cách tính Context Retention Score"):
        st.markdown("""
**Phương pháp:**
1. Mỗi 5 turns, hệ thống inject thêm câu hỏi probe vào user input
2. Câu hỏi probe yêu cầu agent nhắc lại lỗi từ đầu session
3. Reply của agent được score dựa trên keyword matching với lỗi đã lưu

**Formula:**
```
retention_score = matched_keywords / total_error_keywords
avg_score = mean(all probe scores in session)
```

**Kỳ vọng:**
- Strategy A: thấp (agent tóm tắt, mất chi tiết)
- Strategy B: trung bình (AGENTS.md có ghi nhưng không có cấu trúc)
- Strategy C: cao (student_model.md có cấu trúc rõ ràng)
        """)


# ────────────────────────────────────────────────────────────────────────────────
# TAB 3: Error Repeat
# ────────────────────────────────────────────────────────────────────────────────
with tab3:
    st.subheader("🔁 Error Repeat Rate")
    st.caption("Tỷ lệ học sinh lặp lại lỗi cũ. Thấp hơn = agent quản lý context tốt hơn.")

    error_turns = [t for t in turns if t.get("has_error")]

    if not error_turns:
        st.info("Chưa có dữ liệu lỗi. Hãy chạy thêm sessions.")
    else:
        import pandas as pd

        # Error rate per strategy
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**Error Repeat Rate theo strategy:**")
            for strategy, m in sorted(metrics.items()):
                rate = m["error_repeat_rate"]
                color = "#059669" if rate < 0.3 else ("#f59e0b" if rate < 0.6 else "#dc2626")
                st.markdown(
                    f'<span style="color:{STRATEGY_COLORS.get(strategy, "#888")}; '
                    f'font-weight:bold; font-size:18px;">{strategy}</span>: '
                    f'<span style="color:{color}; font-size:18px;">{rate:.4f}</span>',
                    unsafe_allow_html=True,
                )

        with col2:
            # Bar chart
            repeat_data = {s: m["error_repeat_rate"] for s, m in metrics.items() if m["error_repeat_rate"] >= 0}
            if repeat_data:
                import pandas as pd
                df_repeat = pd.DataFrame(
                    list(repeat_data.items()), columns=["Strategy", "Error Repeat Rate"]
                ).set_index("Strategy")
                st.bar_chart(df_repeat, height=200)

        # Error type distribution
        st.divider()
        st.markdown("**Phân phối loại lỗi theo strategy:**")

        for strategy, m in sorted(metrics.items()):
            dist = m.get("error_type_dist", {})
            if dist:
                color = STRATEGY_COLORS.get(strategy, "#888")
                st.markdown(f'<span style="color:{color}; font-weight:bold;">Strategy {strategy}</span>', unsafe_allow_html=True)
                df_dist = pd.DataFrame(list(dist.items()), columns=["Loại lỗi", "Số lần"]).set_index("Loại lỗi")
                st.bar_chart(df_dist, height=150)


# ────────────────────────────────────────────────────────────────────────────────
# TAB 4: Token & Latency
# ────────────────────────────────────────────────────────────────────────────────
with tab4:
    st.subheader("💡 Token Usage & Latency")

    import pandas as pd

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**Token Efficiency theo strategy:**")
        for strategy, m in sorted(metrics.items()):
            te = m.get("token_efficiency", {})
            color = STRATEGY_COLORS.get(strategy, "#888")
            st.markdown(f'<span style="color:{color}; font-weight:bold;">Strategy {strategy}</span>', unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            c1.metric("In/turn", f"{te.get('avg_tokens_in_per_turn', 0):.1f}")
            c2.metric("Out/turn", f"{te.get('avg_tokens_out_per_turn', 0):.1f}")
            c3.metric("Growth/turn", f"{te.get('avg_context_growth_per_turn', 0):.2f}")

    with col2:
        st.markdown("**Avg Latency (ms):**")
        lat_data = {s: m["avg_latency_ms"] for s, m in metrics.items()}
        df_lat = pd.DataFrame(list(lat_data.items()), columns=["Strategy", "Latency (ms)"]).set_index("Strategy")
        st.bar_chart(df_lat, height=200)

    # Token usage per turn chart
    st.divider()
    st.markdown("**Context size tăng dần theo turn:**")
    token_data = token_usage_per_turn(turns)
    if token_data:
        df_tok = pd.DataFrame(token_data)
        pivot_ctx = df_tok.pivot_table(index="turn", columns="strategy", values="context_size", aggfunc="mean")
        st.line_chart(pivot_ctx, use_container_width=True, height=250)
        st.caption("Context size (số messages trong history) — Strategy A tự tóm tắt khi đạt 85%")


# ────────────────────────────────────────────────────────────────────────────────
# TAB 5: Raw Data
# ────────────────────────────────────────────────────────────────────────────────
with tab5:
    st.subheader("🗂 Raw Data Explorer")

    import pandas as pd

    col1, col2 = st.columns([1, 3])
    with col1:
        filter_strategy = st.multiselect(
            "Filter Strategy:", options=["A", "B", "C"], default=["A", "B", "C"]
        )
        filter_has_error = st.checkbox("Chỉ hiện turns có lỗi", value=False)
        filter_probe = st.checkbox("Chỉ hiện probe turns", value=False)

    filtered = [
        t for t in turns
        if t.get("strategy") in filter_strategy
        and (not filter_has_error or t.get("has_error"))
        and (not filter_probe or t.get("is_probe_turn"))
    ]

    with col2:
        st.metric("Số turns hiển thị", len(filtered))

    if filtered:
        display_cols = [
            "session_id", "strategy", "turn_n", "topic",
            "has_error", "error_type", "error_severity", "error_topic",
            "is_probe_turn", "probe_score", "latency_ms",
            "tokens_in_estimate", "tokens_out_estimate", "context_size_before",
        ]
        df_raw = pd.DataFrame(filtered)
        existing_cols = [c for c in display_cols if c in df_raw.columns]
        st.dataframe(df_raw[existing_cols], use_container_width=True, height=400)

        # Download
        csv_data = df_raw[existing_cols].to_csv(index=False).encode("utf-8")
        st.download_button(
            "⬇️ Download filtered CSV",
            data=csv_data,
            file_name="filtered_turns.csv",
            mime="text/csv",
        )

    # Session log file info
    st.divider()
    st.markdown(f"**File:** `{SESSIONS_FILE}` — {SESSIONS_FILE.stat().st_size if SESSIONS_FILE.exists() else 0} bytes")
    if st.checkbox("Xem raw JSONL (100 dòng đầu)"):
        if SESSIONS_FILE.exists():
            lines = SESSIONS_FILE.read_text(encoding="utf-8").split("\n")[:100]
            st.text_area("Raw JSONL", "\n".join(lines), height=300)
