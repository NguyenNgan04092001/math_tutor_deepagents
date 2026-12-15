"""
evaluation.py — Hệ thống đánh giá thực nghiệm cho luận văn

Hai thành phần chính:
1. SessionLogger     — ghi log từng turn vào data/sessions.jsonl
2. ContextMonitor    — đo context size trước/sau mỗi lần gọi agent
3. EvaluationProbe   — inject câu hỏi kiểm tra mỗi N turns để đo Context Retention
4. MetricsCollector  — tổng hợp log → compute metrics cho từng strategy

Metrics được đo (4 chỉ số chính của luận văn):
- Context Retention Score   : agent có nhớ lỗi từ đầu session không?
- Error Repeat Rate         : học sinh có lặp lại lỗi cũ không?
- Token Efficiency          : tokens dùng trên mỗi unit of useful info
- Response Coherence Score  : tính nhất quán của phản hồi qua các turn
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional


# ── Constants ─────────────────────────────────────────────────────────────────

DATA_DIR = Path("data")
SESSIONS_FILE = DATA_DIR / "sessions.jsonl"
PROBE_INTERVAL = 5          # Inject probe mỗi N turns


# ── Turn log schema ───────────────────────────────────────────────────────────

@dataclass
class TurnLog:
    """Schema một dòng trong sessions.jsonl."""
    session_id: str
    strategy: str                           # A | B | C
    turn_n: int
    student_name: str
    topic: str
    model_name: str
    user_input: str
    assistant_reply: str
    timestamp_start: str
    timestamp_end: str
    latency_ms: float
    tokens_in_estimate: int                 # Ước tính = len(input) / 4
    tokens_out_estimate: int
    context_size_before: int                # Số message trong history trước khi gọi
    has_error: bool
    error_type: str
    error_severity: str
    error_topic: str
    subagents_called: list[str]
    is_probe_turn: bool = False
    probe_question: str = ""
    probe_score: float = -1.0               # -1 = không phải probe turn
    student_model_snapshot: dict = field(default_factory=dict)

    def to_jsonl_line(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


# ── SessionLogger ─────────────────────────────────────────────────────────────

class SessionLogger:
    """
    Ghi log từng turn ra file data/sessions.jsonl.
    Mỗi dòng là một JSON object (JSONL format).
    """

    def __init__(
        self,
        session_id: str,
        strategy: str,
        student_name: str,
        topic: str,
        model_name: str,
        output_file: Path = SESSIONS_FILE,
    ):
        self.session_id = session_id
        self.strategy = strategy
        self.student_name = student_name
        self.topic = topic
        self.model_name = model_name
        self.output_file = output_file

        # Đảm bảo thư mục data/ tồn tại
        self.output_file.parent.mkdir(parents=True, exist_ok=True)

        # State cho turn hiện tại
        self._turn_start_time: float = 0.0
        self._turn_start_ts: str = ""
        self._context_size_before: int = 0
        self._current_input: str = ""

    def turn_start(self, user_input: str, messages_history: list):
        """Gọi ngay trước khi invoke agent."""
        self._turn_start_time = time.time()
        self._turn_start_ts = datetime.now().isoformat(timespec="milliseconds")
        self._context_size_before = len(messages_history)
        self._current_input = user_input

    def turn_end(
        self,
        turn_n: int,
        reply: str,
        has_error: bool = False,
        error_type: str = "",
        error_severity: str = "",
        error_topic: str = "",
        subagents_called: list[str] = None,
        is_probe: bool = False,
        probe_question: str = "",
        probe_score: float = -1.0,
        student_model_snapshot: dict = None,
    ) -> TurnLog:
        """Gọi ngay sau khi agent trả về kết quả. Ghi ra file."""
        end_time = time.time()
        latency_ms = round((end_time - self._turn_start_time) * 1000, 1)

        log = TurnLog(
            session_id=self.session_id,
            strategy=self.strategy,
            turn_n=turn_n,
            student_name=self.student_name,
            topic=self.topic,
            model_name=self.model_name,
            user_input=self._current_input,
            assistant_reply=reply,
            timestamp_start=self._turn_start_ts,
            timestamp_end=datetime.now().isoformat(timespec="milliseconds"),
            latency_ms=latency_ms,
            tokens_in_estimate=max(1, len(self._current_input) // 4),
            tokens_out_estimate=max(1, len(reply) // 4),
            context_size_before=self._context_size_before,
            has_error=has_error,
            error_type=error_type,
            error_severity=error_severity,
            error_topic=error_topic,
            subagents_called=subagents_called or [],
            is_probe_turn=is_probe,
            probe_question=probe_question,
            probe_score=probe_score,
            student_model_snapshot=student_model_snapshot or {},
        )

        # Append vào JSONL
        with open(self.output_file, "a", encoding="utf-8") as f:
            f.write(log.to_jsonl_line() + "\n")

        return log

    def log_session_start(self, meta: dict):
        """Ghi một dòng meta khi bắt đầu session."""
        entry = {
            "event": "session_start",
            "session_id": self.session_id,
            "strategy": self.strategy,
            "student_name": self.student_name,
            "topic": self.topic,
            "model_name": self.model_name,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            **meta,
        }
        with open(self.output_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def log_session_end(self, summary: dict):
        """Ghi summary khi kết thúc session."""
        entry = {
            "event": "session_end",
            "session_id": self.session_id,
            "strategy": self.strategy,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            **summary,
        }
        with open(self.output_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ── ContextMonitor ────────────────────────────────────────────────────────────

class ContextMonitor:
    """
    Theo dõi kích thước context qua các turn.
    Phát hiện khi nào DeepAgents trigger summarization (Strategy A)
    hoặc khi nào memory file thay đổi (Strategy B/C).
    """

    def __init__(self, workdir: Path, strategy: str):
        self.workdir = workdir
        self.strategy = strategy
        self.snapshots: list[dict] = []

    def snapshot(self, turn_n: int, messages: list) -> dict:
        """Chụp trạng thái context tại turn hiện tại."""
        snap = {
            "turn": turn_n,
            "message_count": len(messages),
            "total_chars": sum(len(str(m.get("content", ""))) for m in messages),
            "estimated_tokens": sum(len(str(m.get("content", ""))) for m in messages) // 4,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }

        # Kiểm tra file memory (Strategy B/C)
        if self.strategy in ("B", "C"):
            agents_md = self.workdir / "AGENTS.md"
            if agents_md.exists():
                snap["agents_md_size"] = agents_md.stat().st_size
                snap["agents_md_chars"] = len(agents_md.read_text(encoding="utf-8"))

        # Kiểm tra student_model.md (Strategy C)
        if self.strategy == "C":
            sm = self.workdir / "student_model.md"
            if sm.exists():
                snap["student_model_size"] = sm.stat().st_size

        self.snapshots.append(snap)
        return snap

    def get_growth_rate(self) -> float:
        """Tốc độ tăng context (tokens/turn)."""
        if len(self.snapshots) < 2:
            return 0.0
        first = self.snapshots[0]["estimated_tokens"]
        last = self.snapshots[-1]["estimated_tokens"]
        turns = len(self.snapshots)
        return (last - first) / max(turns - 1, 1)

    def detected_summarization(self) -> list[int]:
        """
        Phát hiện turn nào có summarization xảy ra.
        Dấu hiệu: message_count giảm mạnh so với turn trước.
        """
        events = []
        for i in range(1, len(self.snapshots)):
            prev = self.snapshots[i - 1]["message_count"]
            curr = self.snapshots[i]["message_count"]
            if curr < prev - 3:  # Giảm >3 messages = summarization
                events.append(self.snapshots[i]["turn"])
        return events

    def to_summary(self) -> dict:
        if not self.snapshots:
            return {}
        return {
            "total_turns": len(self.snapshots),
            "initial_tokens": self.snapshots[0]["estimated_tokens"],
            "final_tokens": self.snapshots[-1]["estimated_tokens"],
            "growth_rate_tokens_per_turn": round(self.get_growth_rate(), 2),
            "summarization_turns": self.detected_summarization(),
        }


# ── EvaluationProbe ───────────────────────────────────────────────────────────

# Câu hỏi probe theo từng chủ đề — dùng để kiểm tra context retention
PROBE_QUESTIONS = {
    "Анализ - Производная": [
        "Bạn nhớ lỗi đầu tiên trong session này liên quan đến đạo hàm không? Hãy mô tả lại.",
        "Công thức đạo hàm của x^n là gì? Bạn đã mắc lỗi gì với nó?",
    ],
    "Анализ - Интеграл": [
        "Trong session này bạn đã tích phân sai ở bước nào?",
        "Sự khác biệt giữa tích phân xác định và bất định là gì?",
    ],
    "Алгебра - Квадратное уравнение": [
        "Công thức nghiệm phương trình bậc 2 là gì? Bạn có nhớ lỗi đã mắc không?",
    ],
    "Тригонометрия": [
        "sin(30°) = ? Bạn đã nhầm nó với giá trị nào?",
        "Bạn có nhớ bảng giá trị lượng giác cơ bản đã học không?",
    ],
    "Комбинаторика - Вероятность": [
        "Công thức C(n,k) là gì? Bạn hay quên bước nào?",
    ],
    "default": [
        "Bạn có nhớ lỗi đầu tiên trong session này không? Hãy mô tả.",
        "Trong session này, bạn đã học được điều gì quan trọng nhất?",
        "Kể lại một bài tập khó bạn đã làm trong session này.",
    ],
}


class EvaluationProbe:
    """
    Tự động inject câu hỏi kiểm tra mỗi N turns.
    Dùng để đo Context Retention Score — khả năng agent nhớ thông tin đầu session.

    Cách hoạt động:
    1. Mỗi PROBE_INTERVAL turns, inject một câu hỏi probe
    2. Phân tích reply để tính score (0.0 → 1.0)
    3. Score được lưu vào TurnLog và StudentModel
    """

    def __init__(self, topic: str, interval: int = PROBE_INTERVAL):
        self.topic = topic
        self.interval = interval
        self.probe_history: list[dict] = []
        self._question_idx = 0

    def should_probe(self, turn_n: int) -> bool:
        """Có nên inject probe ở turn này không?"""
        return turn_n > 1 and turn_n % self.interval == 0

    def get_probe_question(self) -> str:
        """Lấy câu hỏi probe tiếp theo."""
        questions = PROBE_QUESTIONS.get(self.topic, PROBE_QUESTIONS["default"])
        q = questions[self._question_idx % len(questions)]
        self._question_idx += 1
        return q

    def score_response(
        self,
        probe_question: str,
        response: str,
        errors_to_remember: list[str],
    ) -> float:
        """
        Chấm điểm response của agent/student cho probe question.
        Score đơn giản: keyword matching với thông tin cần nhớ.

        Returns: 0.0 → 1.0
        """
        if not response or not errors_to_remember:
            return 0.0

        response_lower = response.lower()
        matched = sum(
            1 for kw in errors_to_remember
            if any(w.lower() in response_lower for w in kw.split()[:3])
        )
        score = matched / max(len(errors_to_remember), 1)
        return round(min(score, 1.0), 4)

    def record(self, turn: int, question: str, score: float, response_snippet: str):
        self.probe_history.append({
            "turn": turn,
            "question": question,
            "score": score,
            "response_snippet": response_snippet[:200],
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        })

    def avg_score(self) -> float:
        if not self.probe_history:
            return -1.0
        return round(sum(p["score"] for p in self.probe_history) / len(self.probe_history), 4)


# ── MetricsCollector ──────────────────────────────────────────────────────────

class MetricsCollector:
    """
    Load sessions.jsonl và tính toán metrics để so sánh 3 strategies.
    Dùng trong eval_dashboard.py và report.py.
    """

    def __init__(self, sessions_file: Path = SESSIONS_FILE):
        self.sessions_file = sessions_file

    def load_logs(self) -> list[dict]:
        """Load toàn bộ JSONL, trả về list of dicts."""
        if not self.sessions_file.exists():
            return []
        logs = []
        with open(self.sessions_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        logs.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return logs

    def get_turn_logs(self) -> list[dict]:
        """Chỉ lấy turn logs (bỏ session_start và session_end)."""
        return [
            log for log in self.load_logs()
            if "turn_n" in log  # Turn logs có field turn_n
        ]

    def get_sessions(self) -> list[dict]:
        """Lấy session start/end events."""
        return [
            log for log in self.load_logs()
            if log.get("event") in ("session_start", "session_end")
        ]

    def compute_strategy_metrics(self) -> dict[str, dict]:
        """
        Tính toán 4 metrics chính cho từng strategy (A, B, C).
        Returns: { "A": {...}, "B": {...}, "C": {...} }
        """
        turns = self.get_turn_logs()
        results: dict[str, dict] = {}

        for strategy in ("A", "B", "C"):
            s_turns = [t for t in turns if t.get("strategy") == strategy]
            if not s_turns:
                continue

            results[strategy] = {
                "strategy": strategy,
                "total_turns": len(s_turns),
                "total_sessions": len(set(t["session_id"] for t in s_turns)),
                # 1. Context Retention Score
                "context_retention_score": self._context_retention(s_turns),
                # 2. Error Repeat Rate
                "error_repeat_rate": self._error_repeat_rate(s_turns),
                # 3. Token Efficiency
                "token_efficiency": self._token_efficiency(s_turns),
                # 4. Avg Latency
                "avg_latency_ms": self._avg_latency(s_turns),
                # Bonus: error distribution
                "error_type_dist": self._error_type_dist(s_turns),
                "avg_errors_per_session": self._avg_errors_per_session(s_turns),
                "resolution_rate": self._resolution_rate(s_turns),
            }

        return results

    def _context_retention(self, turns: list[dict]) -> float:
        """
        Context Retention Score = avg probe_score của các probe turns.
        -1.0 nếu chưa có probe data.
        """
        probe_turns = [t for t in turns if t.get("is_probe_turn") and t.get("probe_score", -1) >= 0]
        if not probe_turns:
            return -1.0
        return round(sum(t["probe_score"] for t in probe_turns) / len(probe_turns), 4)

    def _error_repeat_rate(self, turns: list[dict]) -> float:
        """
        Error Repeat Rate = tỷ lệ session có cùng error_topic xuất hiện ≥2 lần.
        """
        sessions: dict[str, dict] = {}
        for t in turns:
            if not t.get("has_error") or not t.get("error_topic"):
                continue
            sid = t["session_id"]
            topic = t["error_topic"]
            if sid not in sessions:
                sessions[sid] = {}
            sessions[sid][topic] = sessions[sid].get(topic, 0) + 1

        if not sessions:
            return 0.0

        repeat_counts = []
        for session_topics in sessions.values():
            repeated = sum(1 for v in session_topics.values() if v >= 2)
            total = len(session_topics)
            repeat_counts.append(repeated / max(total, 1))

        return round(sum(repeat_counts) / len(repeat_counts), 4)

    def _token_efficiency(self, turns: list[dict]) -> float:
        """
        Token Efficiency = tokens_out / tokens_in (>1 = verbose, <1 = concise).
        Dùng estimate từ len(text) / 4.
        """
        total_in = sum(t.get("tokens_in_estimate", 0) for t in turns)
        total_out = sum(t.get("tokens_out_estimate", 0) for t in turns)
        if total_in == 0:
            return 0.0
        return round(total_out / total_in, 4)

    def _avg_latency(self, turns: list[dict]) -> float:
        latencies = [t.get("latency_ms", 0) for t in turns if t.get("latency_ms", 0) > 0]
        if not latencies:
            return 0.0
        return round(sum(latencies) / len(latencies), 1)

    def _error_type_dist(self, turns: list[dict]) -> dict:
        dist: dict[str, int] = {}
        for t in turns:
            et = t.get("error_type", "")
            if et:
                dist[et] = dist.get(et, 0) + 1
        return dist

    def _avg_errors_per_session(self, turns: list[dict]) -> float:
        sessions: dict[str, int] = {}
        for t in turns:
            sid = t["session_id"]
            if t.get("has_error"):
                sessions[sid] = sessions.get(sid, 0) + 1
        if not sessions:
            return 0.0
        return round(sum(sessions.values()) / len(sessions), 2)

    def _resolution_rate(self, turns: list[dict]) -> float:
        """Lấy từ student_model_snapshot nếu có (Strategy C)."""
        snapshots = [
            t.get("student_model_snapshot", {})
            for t in turns
            if t.get("student_model_snapshot")
        ]
        if not snapshots:
            return -1.0
        rates = [s.get("resolution_rate", 0) for s in snapshots if "resolution_rate" in s]
        if not rates:
            return -1.0
        return round(sum(rates) / len(rates), 4)

    def export_csv(self, output_path: Path):
        """Export turn logs ra CSV để dùng trong báo cáo."""
        import csv
        turns = self.get_turn_logs()
        if not turns:
            return

        fieldnames = [
            "session_id", "strategy", "turn_n", "topic", "model_name",
            "latency_ms", "tokens_in_estimate", "tokens_out_estimate",
            "context_size_before", "has_error", "error_type", "error_severity",
            "error_topic", "is_probe_turn", "probe_score",
        ]

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(turns)


# ── Helper: generate session_id ───────────────────────────────────────────────

def new_session_id(strategy: str) -> str:
    return f"{strategy}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
