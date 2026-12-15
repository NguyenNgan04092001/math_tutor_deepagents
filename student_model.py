"""
student_model.py — Structured Student Model cho Strategy C

Class StudentModel quản lý trạng thái học sinh dưới dạng có cấu trúc:
- Parse từ file student_model.md
- Update sau mỗi turn (errors, exercises, mastery)
- Serialize lại thành markdown có cấu trúc
- Export snapshot JSON để lưu vào sessions.jsonl

Đây là contribution kỹ thuật cốt lõi của luận văn:
Strategy C dùng StudentModel thay vì plain text → dữ liệu có thể đo lường được.
"""
from __future__ import annotations

import json
from copy import deepcopy
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class ErrorRecord:
    """Một lỗi được phát hiện trong quá trình học."""
    topic: str                          # Ví dụ: "Анализ - Производная"
    error_type: str                     # концепция|формула|вычисление|логика|единица|оформление
    description: str                    # Mô tả ngắn gọn
    severity: str                       # low|medium|high
    step_wrong: str = ""                # Bước làm sai
    correct_idea: str = ""              # Ý tưởng đúng
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    resolved: bool = False              # Đã sửa chưa
    turn_detected: int = 0             # Turn phát hiện

    def to_md_line(self) -> str:
        status = "✓" if self.resolved else "✗"
        return (
            f"- [{status}] T{self.turn_detected} | {self.topic} | "
            f"{self.error_type} | {self.severity} | {self.description}"
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ExerciseRecord:
    """Một bài tập đã được giao."""
    topic: str
    question_summary: str               # Tóm tắt câu hỏi (ngắn)
    given_at_turn: int
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    student_answered: bool = False
    answered_correctly: Optional[bool] = None

    def to_md_line(self) -> str:
        status = "?" if not self.student_answered else ("✓" if self.answered_correctly else "✗")
        return f"- [{status}] T{self.given_at_turn} | {self.topic} | {self.question_summary}"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MasteryLevel:
    """Mức độ thành thạo theo từng chủ đề (0.0 → 1.0)."""
    topic: str
    score: float = 0.5                  # 0.0 = chưa biết, 1.0 = thành thạo
    attempts: int = 0
    correct: int = 0

    def update(self, is_correct: bool):
        self.attempts += 1
        if is_correct:
            self.correct += 1
        # Bayesian-style update đơn giản
        self.score = (self.correct + 1) / (self.attempts + 2)

    def to_dict(self) -> dict:
        return asdict(self)


# ── Main StudentModel class ───────────────────────────────────────────────────

class StudentModel:
    """
    Model học sinh có cấu trúc — trung tâm của Strategy C.

    Lưu trữ:
    - Danh sách lỗi có phân loại (ErrorRecord)
    - Danh sách bài tập đã giao (ExerciseRecord)
    - Mức thành thạo theo chủ đề (MasteryLevel)
    - Thống kê tổng quan (turn count, error repeat rate, v.v.)

    Cho phép đo lường định lượng để so sánh 3 strategies trong thực nghiệm.
    """

    def __init__(
        self,
        student_name: str = "Học sinh",
        topic: str = "Ôn tập Toán",
        session_id: str = "",
        strategy: str = "C",
    ):
        self.student_name = student_name
        self.topic = topic
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.strategy = strategy

        # Hypotheses are separate from observed errors and mastery.
        self._diagnostic_memory: list[dict] = []
        self.errors: list[ErrorRecord] = []
        self.exercises: list[ExerciseRecord] = []
        self.mastery: dict[str, MasteryLevel] = {}

        self.turn_count: int = 0
        self.created_at: str = datetime.now().isoformat(timespec="seconds")
        self.last_updated: str = self.created_at

        # Probe tracking — dùng cho evaluation
        self.probe_results: list[dict] = []

    # ── Update methods ────────────────────────────────────────────────────────

    def set_diagnostic_memory(self, records: list[dict]) -> None:
        """Replace hypotheses without recording a mathematical error or mastery update."""
        fields = {"diagnosis_id", "topic", "group", "label", "hypothesis",
                  "created_turn", "active"}
        if not isinstance(records, list):
            raise ValueError("Diagnostic memory must be a list")
        ids = set()
        for record in records:
            if not isinstance(record, dict) or set(record) != fields:
                raise ValueError("Invalid diagnostic memory fields")
            for key in fields - {"created_turn", "active"}:
                if not isinstance(record[key], str) or not record[key].strip():
                    raise ValueError(f"Invalid diagnostic memory field: {key}")
            if type(record["created_turn"]) is not int or record["created_turn"] < 0:
                raise ValueError("Invalid created_turn")
            if type(record["active"]) is not bool:
                raise ValueError("Invalid active flag")
            if record["diagnosis_id"] in ids:
                raise ValueError("Duplicate diagnostic ID")
            ids.add(record["diagnosis_id"])
        self._diagnostic_memory = deepcopy(records)

    def diagnostic_snapshot(self) -> list[dict]:
        """Return a detached snapshot of all hypotheses, including inactive ones."""
        return deepcopy(self._diagnostic_memory)

    def add_error(
        self,
        topic: str,
        error_type: str,
        description: str,
        severity: str,
        step_wrong: str = "",
        correct_idea: str = "",
        turn: int = 0,
    ) -> ErrorRecord:
        """Thêm một lỗi mới vào model."""
        err = ErrorRecord(
            topic=topic,
            error_type=error_type,
            description=description,
            severity=severity,
            step_wrong=step_wrong,
            correct_idea=correct_idea,
            turn_detected=turn or self.turn_count,
        )
        self.errors.append(err)
        self._update_mastery(topic, is_correct=False)
        self.last_updated = datetime.now().isoformat(timespec="seconds")
        return err

    def add_error_from_diagnostic(self, diagnostic_json: dict, turn: int = 0) -> Optional[ErrorRecord]:
        """
        Parse kết quả JSON từ Diagnostic SubAgent và thêm vào model.
        Trả về None nếu has_error=False.
        """
        if not diagnostic_json.get("has_error", False):
            return None
        return self.add_error(
            topic=diagnostic_json.get("topic", "Unknown"),
            error_type=diagnostic_json.get("error_type", "unknown"),
            description=diagnostic_json.get("description", ""),
            severity=diagnostic_json.get("severity", "medium"),
            step_wrong=diagnostic_json.get("step_wrong", ""),
            correct_idea=diagnostic_json.get("correct_idea", ""),
            turn=turn or self.turn_count,
        )

    def add_exercise(self, topic: str, question_summary: str, turn: int = 0) -> ExerciseRecord:
        """Thêm một bài tập đã giao."""
        ex = ExerciseRecord(
            topic=topic,
            question_summary=question_summary,
            given_at_turn=turn or self.turn_count,
        )
        self.exercises.append(ex)
        self.last_updated = datetime.now().isoformat(timespec="seconds")
        return ex

    def mark_error_resolved(self, topic: str):
        """Đánh dấu lỗi gần nhất của topic là đã giải quyết."""
        for err in reversed(self.errors):
            if err.topic == topic and not err.resolved:
                err.resolved = True
                self._update_mastery(topic, is_correct=True)
                break
        self.last_updated = datetime.now().isoformat(timespec="seconds")

    def increment_turn(self):
        self.turn_count += 1
        self.last_updated = datetime.now().isoformat(timespec="seconds")

    def add_probe_result(self, probe_question: str, score: float, turn: int):
        """Lưu kết quả probe (dùng cho evaluation)."""
        self.probe_results.append({
            "turn": turn,
            "question": probe_question,
            "score": score,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        })

    def _update_mastery(self, topic: str, is_correct: bool):
        if topic not in self.mastery:
            self.mastery[topic] = MasteryLevel(topic=topic)
        self.mastery[topic].update(is_correct)

    # ── Computed properties ───────────────────────────────────────────────────

    @property
    def error_repeat_rate(self) -> float:
        """
        Tỷ lệ lỗi lặp lại theo topic.
        = số topic có ≥2 lỗi / tổng số topic có lỗi
        """
        if not self.errors:
            return 0.0
        topic_counts: dict[str, int] = {}
        for err in self.errors:
            topic_counts[err.topic] = topic_counts.get(err.topic, 0) + 1
        repeated = sum(1 for v in topic_counts.values() if v >= 2)
        return repeated / len(topic_counts)

    @property
    def resolution_rate(self) -> float:
        """Tỷ lệ lỗi đã được giải quyết."""
        if not self.errors:
            return 1.0
        resolved = sum(1 for e in self.errors if e.resolved)
        return resolved / len(self.errors)

    @property
    def avg_mastery(self) -> float:
        """Điểm thành thạo trung bình."""
        if not self.mastery:
            return 0.5
        return sum(m.score for m in self.mastery.values()) / len(self.mastery)

    @property
    def high_severity_errors(self) -> list[ErrorRecord]:
        return [e for e in self.errors if e.severity == "high" and not e.resolved]

    @property
    def recent_errors(self) -> list[ErrorRecord]:
        """5 lỗi gần nhất."""
        return self.errors[-5:] if self.errors else []

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_structured_md(self) -> str:
        """
        Serialize thành markdown có cấu trúc để lưu vào student_model.md.
        Format được thiết kế để:
        1. LLM đọc dễ dàng (Strategy C orchestrator prompt)
        2. Có thể parse lại bằng from_md() nếu cần
        """
        lines = [
            f"# Student Model — {self.student_name}",
            f"session_id: {self.session_id}",
            f"strategy: {self.strategy}",
            f"created_at: {self.created_at}",
            f"last_updated: {self.last_updated}",
            "",
            "## Thông tin cơ bản",
            f"- Tên: {self.student_name}",
            f"- Chủ đề hiện tại: {self.topic}",
            f"- Số turn: {self.turn_count}",
            f"- Tỷ lệ lỗi lặp lại: {self.error_repeat_rate:.1%}",
            f"- Tỷ lệ giải quyết lỗi: {self.resolution_rate:.1%}",
            f"- Điểm thành thạo TB: {self.avg_mastery:.2f}",
            "",
            "## Lỗi đã phát hiện",
        ]

        if self.errors:
            for err in self.errors:
                lines.append(err.to_md_line())
        else:
            lines.append("(Chưa có — sẽ cập nhật trong quá trình học)")

        lines += ["", "## Bài tập đã giao"]
        if self.exercises:
            for ex in self.exercises:
                lines.append(ex.to_md_line())
        else:
            lines.append("(Chưa có)")

        lines += ["", "## Mức thành thạo theo chủ đề"]
        if self.mastery:
            for topic, level in self.mastery.items():
                bar = "█" * int(level.score * 10) + "░" * (10 - int(level.score * 10))
                lines.append(
                    f"- {topic}: {level.score:.2f} [{bar}] "
                    f"({level.correct}/{level.attempts} đúng)"
                )
        else:
            lines.append("(Chưa có dữ liệu)")

        lines += ["", "## Lỗi nghiêm trọng cần chú ý"]
        if self.high_severity_errors:
            for err in self.high_severity_errors:
                lines.append(f"- {err.topic}: {err.description}")
        else:
            lines.append("(Không có lỗi nghiêm trọng chưa giải quyết)")

        return "\n".join(lines)

    def to_snapshot_dict(self) -> dict:
        """Export snapshot nhỏ gọn để lưu vào sessions.jsonl."""
        return {
            "session_id": self.session_id,
            "strategy": self.strategy,
            "student_name": self.student_name,
            "topic": self.topic,
            "turn_count": self.turn_count,
            "total_errors": len(self.errors),
            "resolved_errors": sum(1 for e in self.errors if e.resolved),
            "error_repeat_rate": round(self.error_repeat_rate, 4),
            "resolution_rate": round(self.resolution_rate, 4),
            "avg_mastery": round(self.avg_mastery, 4),
            "total_exercises": len(self.exercises),
            "high_severity_unresolved": len(self.high_severity_errors),
            "mastery_by_topic": {
                t: round(m.score, 4) for t, m in self.mastery.items()
            },
            "error_types": self._error_type_distribution(),
            "last_updated": self.last_updated,
        }

    def _error_type_distribution(self) -> dict:
        dist: dict[str, int] = {}
        for err in self.errors:
            dist[err.error_type] = dist.get(err.error_type, 0) + 1
        return dist

    # ── Persistence ───────────────────────────────────────────────────────────

    def save_to_file(self, path: Path):
        """Ghi student_model.md có cấu trúc ra file."""
        path.write_text(self.to_structured_md(), encoding="utf-8")

    def save_json(self, path: Path):
        """Ghi full JSON (để debug / backup)."""
        data = {
            "meta": self.to_snapshot_dict(),
            "errors": [e.to_dict() for e in self.errors],
            "exercises": [ex.to_dict() for ex in self.exercises],
            "mastery": {t: m.to_dict() for t, m in self.mastery.items()},
            "probe_results": self.probe_results,
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def from_file(cls, path: Path, strategy: str = "C") -> "StudentModel":
        """
        Load từ student_model.md hiện có.
        Parse metadata từ dòng đầu, trả về model với thông tin cơ bản.
        """
        if not path.exists():
            return cls()

        text = path.read_text(encoding="utf-8")
        model = cls(strategy=strategy)

        # Parse tên học sinh từ header
        m = re.search(r"# Student Model — (.+)", text)
        if m:
            model.student_name = m.group(1).strip()

        # Parse session_id
        m = re.search(r"session_id: (.+)", text)
        if m:
            model.session_id = m.group(1).strip()

        # Parse turn count
        m = re.search(r"Số turn: (\d+)", text)
        if m:
            model.turn_count = int(m.group(1))

        # Parse chủ đề
        m = re.search(r"Chủ đề hiện tại: (.+)", text)
        if m:
            model.topic = m.group(1).strip()

        return model

    @classmethod
    def new_session(
        cls,
        student_name: str,
        topic: str,
        strategy: str = "C",
    ) -> "StudentModel":
        """Tạo model mới cho một session."""
        session_id = f"{strategy}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        return cls(
            student_name=student_name,
            topic=topic,
            session_id=session_id,
            strategy=strategy,
        )

    def __repr__(self) -> str:
        return (
            f"StudentModel(name={self.student_name!r}, strategy={self.strategy}, "
            f"turns={self.turn_count}, errors={len(self.errors)}, "
            f"mastery={self.avg_mastery:.2f})"
        )
