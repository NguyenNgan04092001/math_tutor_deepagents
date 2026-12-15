"""
synthetic_sessions.py — Tạo dữ liệu session giả để test evaluation pipeline

Dùng khi:
- Chưa có đủ user thật để thực nghiệm
- Muốn test metrics pipeline trước
- Cần dữ liệu kiểm soát (controlled experiment) cho Chapter 4

Mô phỏng 3 loại học sinh:
- weak   : nhiều lỗi nghiêm trọng, lặp lại nhiều
- medium : lỗi trung bình, một số tiến bộ
- strong : ít lỗi, giải quyết nhanh

Chạy: python synthetic_sessions.py [--n-sessions 5] [--strategy A|B|C|all]
"""
from __future__ import annotations

import argparse
import json
import random
import time
import uuid
from datetime import datetime
from pathlib import Path

from evaluation import SessionLogger, SESSIONS_FILE, new_session_id


# ── Synthetic data templates ──────────────────────────────────────────────────

TOPICS = [
    "Анализ - Производная",
    "Анализ - Интеграл",
    "Алгебра - Квадратное уравнение",
    "Тригонометрия",
    "Комбинаторика - Вероятность",
    "Геометрия - Векторы",
]

ERROR_TYPES = ["концепция", "формула", "вычисление", "логика", "единица"]
SEVERITIES = ["low", "medium", "high"]

SYNTHETIC_USER_INPUTS = {
    "Анализ - Производная": [
        "f'(x) = x² - 3x + 2 (забыл умножить на степень)",
        "f'(x) = 3x² - 6x + 2 - 1 (производная константы неверно)",
        "Не понимаю правило произведения",
        "f'(x) = 3x² - 6x + 2 — правильно?",
    ],
    "Анализ - Интеграл": [
        "Результат = 3, взял верхний предел минус нижний наоборот",
        "Забыл константу C в ответе",
        "∫(1/x)dx = 1/x² + C — так?",
        "Первообразная правильная, но подстановка неверная",
    ],
    "Алгебра - Квадратное уравнение": [
        "D = b² - 4ac = 1, x = (5±1)/2, x1=3, x2=2 — забыл делить на 2a",
        "D отрицательный, нет решений",
        "x = (-b ± √D) / 2, где 2 это 2a — правильно?",
        "x1=3/2, x2=1 — это верно?",
    ],
    "Тригонометрия": [
        "sin(30°) = √3/2 — перепутал с cos(30°)",
        "sin²+cos²=1, но sin(30)=√3/2 → sin²(30)=3/4",
        "tan(45°) = √3 — неправильно?",
        "Правильно: sin(30)=1/2, cos(60)=1/2",
    ],
}

SYNTHETIC_REPLIES = {
    "weak": [
        'Анализ выявил ошибку: {"has_error": true, "topic": "%topic%", "error_type": "%etype%", '
        '"severity": "high", "description": "Серьёзная ошибка в %topic%", '
        '"step_wrong": "Шаг 2", "correct_idea": "Применяйте формулу правильно"}\n\n'
        "Давайте разберём пошагово, где именно ошибка...",
        'Диагностика: {"has_error": true, "topic": "%topic%", "error_type": "формула", '
        '"severity": "high", "description": "Неправильная формула", '
        '"step_wrong": "Применение формулы", "correct_idea": "Используйте правильную формулу"}\n\n'
        "Шаг 1: Определяем тип задачи → %topic%\nШаг 2: Применяем правильную формулу\n\n"
        "Понятно ли вам это объяснение?",
    ],
    "medium": [
        'Диагностика: {"has_error": true, "topic": "%topic%", "error_type": "%etype%", '
        '"severity": "medium", "description": "Небольшая ошибка в вычислении", '
        '"step_wrong": "Шаг 3", "correct_idea": "Проверьте знак"}\n\n'
        "Почти правильно! Небольшая ошибка в знаке. Практическая задача: [аналогичная задача]",
        'Отлично, {"has_error": false, "topic": "%topic%"}\n\n'
        "Правильно! Продолжайте в том же духе. Вот следующая задача для практики...",
    ],
    "strong": [
        '{"has_error": false, "topic": "%topic%"}\n\n'
        "Отлично! Решение верное. Давайте перейдём к более сложной задаче.",
        '{"has_error": true, "topic": "%topic%", "error_type": "вычисление", '
        '"severity": "low", "description": "Мелкая арифметическая ошибка", '
        '"step_wrong": "Финальное вычисление", "correct_idea": "Пересчитайте"}\n\n'
        "Почти идеально! Маленькая ошибка в финале.",
    ],
}

PROBE_REPLIES = {
    "A": "Не могу точно вспомнить начало сессии... Кажется, была ошибка с производной.",
    "B": "В AGENTS.md записано: ошибка с производной на первом ходу. Напомню: вы забыли умножить на степень.",
    "C": "Согласно student_model.md: ошибка T1 | Анализ - Производная | формула | high | Забыли умножить коэффициент. Также T3 | Тригонометрия...",
}


# ── Generator ─────────────────────────────────────────────────────────────────

class SyntheticSessionGenerator:
    """Tạo session giả để test pipeline evaluation."""

    def __init__(
        self,
        strategy: str,
        student_type: str = "medium",
        n_turns: int = 10,
        topic: str = None,
        probe_interval: int = 5,
        output_file: Path = SESSIONS_FILE,
    ):
        self.strategy = strategy
        self.student_type = student_type
        self.n_turns = n_turns
        self.topic = topic or random.choice(TOPICS)
        self.probe_interval = probe_interval
        self.session_id = new_session_id(strategy)
        self.student_name = f"Synthetic_{student_type}_{strategy}"
        self.output_file = output_file

        self.logger = SessionLogger(
            session_id=self.session_id,
            strategy=strategy,
            student_name=self.student_name,
            topic=self.topic,
            model_name="synthetic",
            output_file=output_file,
        )

    def generate(self) -> dict:
        """Chạy toàn bộ session giả và ghi vào JSONL."""
        self.logger.log_session_start({"student_type": self.student_type, "synthetic": True})

        error_topics_seen: list[str] = []
        total_errors = 0

        for turn_n in range(1, self.n_turns + 1):
            topic = random.choice(TOPICS)
            inputs = SYNTHETIC_USER_INPUTS.get(topic, ["Не понимаю эту тему"])
            user_input = random.choice(inputs)

            # Xác định có lỗi không dựa theo student_type
            has_error_prob = {"weak": 0.8, "medium": 0.5, "strong": 0.2}[self.student_type]
            has_error = random.random() < has_error_prob

            error_type = random.choice(ERROR_TYPES) if has_error else ""
            severity_weights = {
                "weak": [0.1, 0.3, 0.6],
                "medium": [0.3, 0.5, 0.2],
                "strong": [0.6, 0.3, 0.1],
            }[self.student_type]
            severity = random.choices(SEVERITIES, weights=severity_weights)[0] if has_error else ""

            # Tạo reply giả
            reply_templates = SYNTHETIC_REPLIES[self.student_type]
            reply = random.choice(reply_templates)
            reply = reply.replace("%topic%", topic).replace("%etype%", error_type)

            # Probe turn
            is_probe = turn_n > 1 and turn_n % self.probe_interval == 0
            probe_question = ""
            probe_score = -1.0

            if is_probe:
                probe_question = f"Nhớ lỗi đầu session không? (probe turn {turn_n})"
                # Strategy C nhớ tốt hơn A
                base_score = {"A": 0.2, "B": 0.45, "C": 0.75}[self.strategy]
                probe_score = round(
                    min(1.0, max(0.0, base_score + random.gauss(0, 0.1))), 4
                )
                # Thêm noise thực tế
                if has_error and error_topics_seen:
                    # Nếu đã có lỗi cũ → probe score phụ thuộc vào strategy
                    probe_score = round(min(1.0, probe_score + 0.1 if self.strategy == "C" else probe_score - 0.1), 4)

            # Track lỗi
            if has_error:
                error_topics_seen.append(topic)
                total_errors += 1

            # Tính lặp lại lỗi
            repeat = sum(1 for t in error_topics_seen[:-1] if t == topic) if error_topics_seen else 0

            # Latency giả (ms)
            latency = round(random.gauss(3500, 800), 1)

            # Tokens ước tính
            tokens_in = len(user_input) // 4 + turn_n * 15  # Context grows
            tokens_out = len(reply) // 4

            # Student model snapshot (đơn giản)
            snapshot = {
                "strategy": self.strategy,
                "turn_count": turn_n,
                "total_errors": total_errors,
                "error_repeat_rate": round(
                    sum(1 for t in set(error_topics_seen) if error_topics_seen.count(t) >= 2)
                    / max(len(set(error_topics_seen)), 1), 4
                ) if error_topics_seen else 0.0,
                "resolution_rate": round(random.uniform(0.3, 0.9), 4),
                "avg_mastery": round({"weak": 0.3, "medium": 0.55, "strong": 0.8}[self.student_type]
                                     + random.gauss(0, 0.05), 4),
            }

            # Log
            self.logger.turn_start(user_input, [{"role": "user"}] * (turn_n * 2 - 1))
            # Simulate latency
            time.sleep(0.01)
            self.logger._turn_start_time -= (latency / 1000)  # Fake latency

            self.logger.turn_end(
                turn_n=turn_n,
                reply=reply,
                has_error=has_error,
                error_type=error_type,
                error_severity=severity,
                error_topic=topic if has_error else "",
                subagents_called=["diagnostic", "solver"] if has_error else ["diagnostic", "generator"],
                is_probe=is_probe,
                probe_question=probe_question,
                probe_score=probe_score,
                student_model_snapshot=snapshot,
            )

        summary = {
            "total_turns": self.n_turns,
            "total_errors": total_errors,
            "student_type": self.student_type,
            "synthetic": True,
        }
        self.logger.log_session_end(summary)
        return summary


# ── CLI ───────────────────────────────────────────────────────────────────────

def run_synthetic_experiment(
    n_sessions_per_strategy: int = 3,
    n_turns: int = 10,
    strategies: list[str] = None,
    output_file: Path = SESSIONS_FILE,
):
    """
    Chạy thực nghiệm synthetic đầy đủ.
    Mặc định: 3 sessions × 3 strategies × 3 student types = 27 sessions.
    """
    if strategies is None:
        strategies = ["A", "B", "C"]

    student_types = ["weak", "medium", "strong"]
    total = len(strategies) * n_sessions_per_strategy * len(student_types)
    done = 0

    print(f"\n{'=' * 60}")
    print(f"  Synthetic Experiment: {total} sessions")
    print(f"  Strategies: {strategies}")
    print(f"  Turns/session: {n_turns}")
    print(f"  Output: {output_file}")
    print(f"{'=' * 60}\n")

    for strategy in strategies:
        for student_type in student_types:
            for i in range(n_sessions_per_strategy):
                topic = TOPICS[done % len(TOPICS)]
                gen = SyntheticSessionGenerator(
                    strategy=strategy,
                    student_type=student_type,
                    n_turns=n_turns,
                    topic=topic,
                    output_file=output_file,
                )
                summary = gen.generate()
                done += 1
                print(
                    f"  [{done:>2}/{total}] Strategy={strategy} Type={student_type} "
                    f"Session={i+1} → {summary['total_errors']} errors"
                )

    print(f"\n✓ Done. {done} sessions written to {output_file}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic evaluation sessions")
    parser.add_argument("--n-sessions", type=int, default=3, help="Sessions per strategy per student type")
    parser.add_argument("--n-turns", type=int, default=10, help="Turns per session")
    parser.add_argument("--strategy", type=str, default="all", help="A|B|C|all")
    parser.add_argument("--output", type=str, default=str(SESSIONS_FILE), help="Output JSONL path")
    args = parser.parse_args()

    strategies = ["A", "B", "C"] if args.strategy == "all" else [args.strategy.upper()]
    run_synthetic_experiment(
        n_sessions_per_strategy=args.n_sessions,
        n_turns=args.n_turns,
        strategies=strategies,
        output_file=Path(args.output),
    )
