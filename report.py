"""
report.py — Tạo báo cáo thực nghiệm so sánh 3 strategies cho luận văn

Chức năng:
1. Export turn logs → CSV (dùng trong Excel / pandas)
2. Generate summary JSON theo từng strategy
3. Print bảng so sánh ra terminal
4. Tạo báo cáo Markdown tự động (dùng cho Chapter 4)
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from evaluation import MetricsCollector, SESSIONS_FILE
from metrics import compute_all_metrics, metrics_summary_table


# ── Paths ─────────────────────────────────────────────────────────────────────
REPORTS_DIR = Path("data/reports")


# ── Export CSV ────────────────────────────────────────────────────────────────

def export_turns_csv(
    output_path: Path = None,
    sessions_file: Path = SESSIONS_FILE,
) -> Path:
    """
    Export tất cả turn logs ra CSV.
    Dùng để vẽ charts trong Excel hoặc Python (matplotlib/plotly).
    """
    collector = MetricsCollector(sessions_file)
    turns = collector.get_turn_logs()

    if output_path is None:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = REPORTS_DIR / f"turns_{ts}.csv"

    fieldnames = [
        "session_id", "strategy", "turn_n", "student_name", "topic", "model_name",
        "timestamp_start", "latency_ms",
        "tokens_in_estimate", "tokens_out_estimate", "context_size_before",
        "has_error", "error_type", "error_severity", "error_topic",
        "is_probe_turn", "probe_score",
    ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(turns)

    print(f"✓ Exported {len(turns)} turns → {output_path}")
    return output_path


def export_metrics_json(
    output_path: Path = None,
    sessions_file: Path = SESSIONS_FILE,
) -> Path:
    """Export metrics JSON cho từng strategy."""
    metrics = compute_all_metrics(sessions_file)

    if output_path is None:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = REPORTS_DIR / f"metrics_{ts}.json"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"✓ Exported metrics → {output_path}")
    return output_path


# ── Print bảng terminal ───────────────────────────────────────────────────────

def print_comparison_table(sessions_file: Path = SESSIONS_FILE):
    """In bảng so sánh 3 strategies ra terminal."""
    metrics = compute_all_metrics(sessions_file)
    if not metrics:
        print("⚠ Chưa có dữ liệu. Hãy chạy ít nhất 1 session trước.")
        return

    rows = metrics_summary_table(metrics)

    # Header
    sep = "─" * 90
    print(f"\n{'=' * 90}")
    print("  SO SÁNH 3 CHIẾN LƯỢC QUẢN LÝ CONTEXT — KẾT QUẢ THỰC NGHIỆM")
    print(f"{'=' * 90}")
    print(f"{'Strategy':<12} {'Sessions':>8} {'Turns':>6} {'Retention↑':>12} {'RepeatErr↓':>12} {'Coherence↑':>12} {'Tokens/T':>10} {'Latency':>10}")
    print(sep)

    for row in rows:
        def fmt(v):
            if v == -1 or v == -1.0:
                return "   N/A"
            return f"{v:>10.4f}"

        print(
            f"  {row['Strategy']:<10} "
            f"{row['Sessions']:>8} "
            f"{row['Turns']:>6} "
            f"{fmt(row['Context Retention ↑']):>12} "
            f"{fmt(row['Error Repeat Rate ↓']):>12} "
            f"{fmt(row['Coherence Score ↑']):>12} "
            f"{row['Avg Tokens/Turn']:>10.1f} "
            f"{row['Avg Latency (ms)']:>9.0f}ms"
        )

    print(sep)
    print("↑ = cao hơn tốt hơn  |  ↓ = thấp hơn tốt hơn  |  N/A = chưa đủ dữ liệu")
    print()

    # Kết luận tự động
    if len(metrics) >= 2:
        _auto_conclusion(metrics)


def _auto_conclusion(metrics: dict):
    """Tự động phát sinh nhận xét sơ bộ."""
    print("── Nhận xét sơ bộ ─────────────────────────────────────────────────")

    # So sánh retention
    retentions = {s: m["context_retention_score"] for s, m in metrics.items() if m["context_retention_score"] >= 0}
    if retentions:
        best = max(retentions, key=retentions.get)
        print(f"  • Context Retention: Strategy {best} tốt nhất ({retentions[best]:.4f})")

    # So sánh error repeat
    repeats = {s: m["error_repeat_rate"] for s, m in metrics.items() if m["error_repeat_rate"] >= 0}
    if repeats:
        best = min(repeats, key=repeats.get)
        print(f"  • Error Repeat Rate: Strategy {best} thấp nhất ({repeats[best]:.4f}) → tốt nhất")

    # So sánh coherence
    coherences = {s: m["response_coherence_score"] for s, m in metrics.items() if m["response_coherence_score"] >= 0}
    if coherences:
        best = max(coherences, key=coherences.get)
        print(f"  • Coherence Score  : Strategy {best} tốt nhất ({coherences[best]:.4f})")

    print()


# ── Generate Markdown report ──────────────────────────────────────────────────

def generate_markdown_report(
    output_path: Path = None,
    sessions_file: Path = SESSIONS_FILE,
) -> Path:
    """
    Tạo báo cáo Markdown tự động cho Chapter 4 luận văn.
    Bao gồm: mô tả thực nghiệm, bảng kết quả, nhận xét sơ bộ.
    """
    metrics = compute_all_metrics(sessions_file)
    collector = MetricsCollector(sessions_file)
    turns = collector.get_turn_logs()

    if output_path is None:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = REPORTS_DIR / f"report_{ts}.md"

    total_sessions = len(set(t["session_id"] for t in turns))
    total_turns = len(turns)
    strategies_present = sorted(metrics.keys())

    lines = [
        "# Báo cáo thực nghiệm — So sánh 3 chiến lược quản lý context",
        "",
        f"**Ngày tạo:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Tổng sessions:** {total_sessions}",
        f"**Tổng turns:** {total_turns}",
        f"**Strategies đã chạy:** {', '.join(strategies_present)}",
        "",
        "---",
        "",
        "## 1. Mô tả thực nghiệm",
        "",
        "Hệ thống gia sư Toán thích ứng được thử nghiệm với 3 chiến lược quản lý context:",
        "",
        "| Strategy | Mô tả |",
        "|----------|-------|",
        "| A | Built-in Harness — suммирование tự động khi >85% context, offload tool results lớn |",
        "| B | MemoryMiddleware — lưu thông tin vào AGENTS.md, đọc lại mỗi phiên |",
        "| C | Student Model Memory — AGENTS.md + student_model.md có cấu trúc (đề xuất của luận văn) |",
        "",
        "---",
        "",
        "## 2. Kết quả theo metrics",
        "",
    ]

    # Bảng kết quả
    rows = metrics_summary_table(metrics)
    if rows:
        lines += [
            "| Strategy | Sessions | Turns | Retention↑ | RepeatErr↓ | Coherence↑ | Tokens/Turn | Latency(ms) |",
            "|----------|----------|-------|------------|------------|------------|-------------|-------------|",
        ]
        for row in rows:
            def fmt(v):
                return "N/A" if v == -1 or v == -1.0 else f"{v:.4f}"
            lines.append(
                f"| {row['Strategy']} "
                f"| {row['Sessions']} "
                f"| {row['Turns']} "
                f"| {fmt(row['Context Retention ↑'])} "
                f"| {fmt(row['Error Repeat Rate ↓'])} "
                f"| {fmt(row['Coherence Score ↑'])} "
                f"| {row['Avg Tokens/Turn']:.1f} "
                f"| {row['Avg Latency (ms)']:.0f} |"
            )

    lines += ["", "---", "", "## 3. Chi tiết từng metric", ""]

    for strategy, m in metrics.items():
        te = m.get("token_efficiency", {})
        lines += [
            f"### Strategy {strategy}",
            "",
            f"- **Số sessions:** {m['n_sessions']}",
            f"- **Số turns:** {m['n_turns']}",
            f"- **Context Retention Score:** {m['context_retention_score']}",
            f"- **Error Repeat Rate:** {m['error_repeat_rate']}",
            f"- **Response Coherence Score:** {m['response_coherence_score']}",
            f"- **Avg tokens in/turn:** {te.get('avg_tokens_in_per_turn', 0):.1f}",
            f"- **Avg tokens out/turn:** {te.get('avg_tokens_out_per_turn', 0):.1f}",
            f"- **Context growth rate:** {te.get('avg_context_growth_per_turn', 0):.2f} msg/turn",
            f"- **Avg latency:** {m['avg_latency_ms']} ms",
            "",
        ]

    lines += [
        "---",
        "",
        "## 4. Nhận xét",
        "",
        "> *Mục này sẽ được điền thủ công dựa trên phân tích kết quả.*",
        "",
        "---",
        "",
        f"*Báo cáo được tạo tự động bởi report.py lúc {datetime.now().isoformat(timespec='seconds')}*",
    ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"✓ Generated Markdown report → {output_path}")
    return output_path


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"

    if cmd == "table":
        print_comparison_table()
    elif cmd == "csv":
        export_turns_csv()
    elif cmd == "json":
        export_metrics_json()
    elif cmd == "md":
        generate_markdown_report()
    else:
        # all
        print_comparison_table()
        export_turns_csv()
        export_metrics_json()
        generate_markdown_report()
