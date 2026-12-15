"""
metrics.py — Tính toán 4 metrics chính cho thực nghiệm luận văn

Metrics:
1. Context Retention Score  — agent nhớ thông tin đầu session tốt đến đâu?
2. Error Repeat Rate        — học sinh có lặp lại lỗi cũ không?
3. Token Efficiency         — hiệu quả sử dụng token
4. Response Coherence Score — độ nhất quán phản hồi qua các turn
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional
from evaluation import MetricsCollector, SESSIONS_FILE


# ── 1. Context Retention Score ────────────────────────────────────────────────

def context_retention_score(turns: list[dict]) -> float:
    """
    Đo khả năng agent nhớ thông tin từ đầu session.
    = trung bình probe_score của tất cả probe turns.
    Trả về -1.0 nếu chưa có probe data.
    """
    probe_turns = [
        t for t in turns
        if t.get("is_probe_turn") and t.get("probe_score", -1) >= 0
    ]
    if not probe_turns:
        return -1.0
    return round(sum(t["probe_score"] for t in probe_turns) / len(probe_turns), 4)


def retention_by_turn(turns: list[dict]) -> list[dict]:
    """Retention score tại từng probe turn — dùng để vẽ đường trên chart."""
    return [
        {"turn": t["turn_n"], "score": t["probe_score"], "strategy": t["strategy"]}
        for t in turns
        if t.get("is_probe_turn") and t.get("probe_score", -1) >= 0
    ]


# ── 2. Error Repeat Rate ──────────────────────────────────────────────────────

def error_repeat_rate(turns: list[dict]) -> float:
    """
    Tỷ lệ session có lỗi lặp lại theo topic.
    Cao = agent không nhắc lại lỗi cũ → học sinh mắc lại.
    Thấp = agent quản lý context tốt → học sinh tiến bộ.
    """
    sessions: dict[str, dict[str, int]] = {}
    for t in turns:
        if not t.get("has_error") or not t.get("error_topic"):
            continue
        sid = t["session_id"]
        topic = t["error_topic"]
        sessions.setdefault(sid, {})
        sessions[sid][topic] = sessions[sid].get(topic, 0) + 1

    if not sessions:
        return 0.0

    rates = []
    for session_topics in sessions.values():
        repeated = sum(1 for v in session_topics.values() if v >= 2)
        rates.append(repeated / max(len(session_topics), 1))

    return round(sum(rates) / len(rates), 4)


def error_repeat_timeline(turns: list[dict]) -> list[dict]:
    """Tích lũy error repeat theo turn — dùng để vẽ chart."""
    result = []
    seen: dict[str, set] = {}     # session_id → set of (topic) đã gặp lần đầu
    repeats: dict[str, int] = {}  # session_id → số lần repeat

    for t in turns:
        if not t.get("has_error") or not t.get("error_topic"):
            continue
        sid = t["session_id"]
        topic = t["error_topic"]
        seen.setdefault(sid, set())
        repeats.setdefault(sid, 0)
        if topic in seen[sid]:
            repeats[sid] += 1
        else:
            seen[sid].add(topic)
        result.append({
            "turn": t["turn_n"],
            "session_id": sid,
            "strategy": t["strategy"],
            "cumulative_repeats": repeats[sid],
        })
    return result


# ── 3. Token Efficiency ───────────────────────────────────────────────────────

def token_efficiency(turns: list[dict]) -> dict:
    """
    Phân tích hiệu quả token.
    Returns dict với nhiều sub-metrics.
    """
    if not turns:
        return {}

    total_in = sum(t.get("tokens_in_estimate", 0) for t in turns)
    total_out = sum(t.get("tokens_out_estimate", 0) for t in turns)
    total_turns = len(turns)

    avg_context_growth = 0.0
    context_sizes = [t.get("context_size_before", 0) for t in turns]
    if len(context_sizes) >= 2:
        avg_context_growth = (context_sizes[-1] - context_sizes[0]) / max(len(context_sizes) - 1, 1)

    return {
        "total_tokens_in": total_in,
        "total_tokens_out": total_out,
        "avg_tokens_in_per_turn": round(total_in / max(total_turns, 1), 1),
        "avg_tokens_out_per_turn": round(total_out / max(total_turns, 1), 1),
        "output_input_ratio": round(total_out / max(total_in, 1), 4),
        "avg_context_growth_per_turn": round(avg_context_growth, 2),
        "total_turns": total_turns,
    }


def token_usage_per_turn(turns: list[dict]) -> list[dict]:
    """Token usage từng turn — dùng để vẽ line chart."""
    return [
        {
            "turn": t["turn_n"],
            "strategy": t["strategy"],
            "tokens_in": t.get("tokens_in_estimate", 0),
            "tokens_out": t.get("tokens_out_estimate", 0),
            "context_size": t.get("context_size_before", 0),
        }
        for t in turns
    ]


# ── 4. Response Coherence Score ───────────────────────────────────────────────

def response_coherence_score(turns: list[dict]) -> float:
    """
    Đo độ nhất quán của phản hồi qua các turn trong cùng session.

    Phương pháp đơn giản (không cần embedding model):
    - Nếu turn N có lỗi topic X, và turn N+2 agent đề cập lại topic X → coherence tốt
    - Đo bằng: tỷ lệ turn có error_topic được đề cập lại trong reply của turn kế tiếp

    Score từ 0.0 → 1.0. -1.0 nếu không đủ data.
    """
    # Group by session
    sessions: dict[str, list[dict]] = {}
    for t in sorted(turns, key=lambda x: (x["session_id"], x["turn_n"])):
        sessions.setdefault(t["session_id"], []).append(t)

    scores = []
    for session_turns in sessions.values():
        if len(session_turns) < 2:
            continue
        session_score = _coherence_for_session(session_turns)
        if session_score >= 0:
            scores.append(session_score)

    if not scores:
        return -1.0
    return round(sum(scores) / len(scores), 4)


def _coherence_for_session(turns: list[dict]) -> float:
    """Coherence score cho một session."""
    coherent = 0
    total_checkable = 0

    for i in range(len(turns) - 1):
        curr = turns[i]
        nxt = turns[i + 1]
        if not curr.get("error_topic"):
            continue
        topic_keywords = curr["error_topic"].lower().split()
        next_reply = nxt.get("assistant_reply", "").lower()
        if any(kw in next_reply for kw in topic_keywords if len(kw) > 3):
            coherent += 1
        total_checkable += 1

    if total_checkable == 0:
        return -1.0
    return coherent / total_checkable


# ── Tổng hợp tất cả metrics ───────────────────────────────────────────────────

def compute_all_metrics(
    sessions_file: Path = SESSIONS_FILE,
) -> dict[str, dict]:
    """
    Load sessions.jsonl và tính tất cả metrics theo từng strategy.
    Returns: { "A": {...}, "B": {...}, "C": {...} }
    """
    collector = MetricsCollector(sessions_file)
    turns = collector.get_turn_logs()

    results: dict[str, dict] = {}

    for strategy in ("A", "B", "C"):
        s_turns = [t for t in turns if t.get("strategy") == strategy]
        if not s_turns:
            continue

        results[strategy] = {
            "strategy": strategy,
            "n_turns": len(s_turns),
            "n_sessions": len(set(t["session_id"] for t in s_turns)),

            # 4 metrics chính
            "context_retention_score": context_retention_score(s_turns),
            "error_repeat_rate": error_repeat_rate(s_turns),
            "token_efficiency": token_efficiency(s_turns),
            "response_coherence_score": response_coherence_score(s_turns),

            # Thêm
            "avg_latency_ms": round(
                sum(t.get("latency_ms", 0) for t in s_turns) / max(len(s_turns), 1), 1
            ),
            "error_rate": round(
                sum(1 for t in s_turns if t.get("has_error")) / max(len(s_turns), 1), 4
            ),
        }

    return results


def metrics_summary_table(metrics: dict[str, dict]) -> list[dict]:
    """
    Tạo bảng tóm tắt để hiển thị trong dashboard / báo cáo.
    """
    rows = []
    for strategy, m in metrics.items():
        te = m.get("token_efficiency", {})
        rows.append({
            "Strategy": strategy,
            "Sessions": m.get("n_sessions", 0),
            "Turns": m.get("n_turns", 0),
            "Context Retention ↑": m.get("context_retention_score", -1),
            "Error Repeat Rate ↓": m.get("error_repeat_rate", -1),
            "Coherence Score ↑": m.get("response_coherence_score", -1),
            "Avg Tokens/Turn": te.get("avg_tokens_out_per_turn", 0),
            "Avg Latency (ms)": m.get("avg_latency_ms", 0),
        })
    return rows
