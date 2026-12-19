"""
tutor.py — Hệ thống gia sư Toán trên nền DeepAgents Harness (phiên bản mở rộng)

Kiến trúc:
  - create_deep_agent() — điểm vào chính (sử dụng API harness deepagents)
  - 3 SubAgent: Diagnostic, Solver, Generator (context riêng biệt)
  - Skills: skills/SKILL.md (kiến thức sư phạm Toán THPT)

Mở rộng cho luận văn (so với phiên bản gốc):
  - SessionLogger    : ghi log từng turn vào data/sessions.jsonl
  - ContextMonitor   : đo context size trước/sau mỗi lần gọi agent
  - EvaluationProbe  : inject câu hỏi kiểm tra mỗi N turns
  - StudentModel     : quản lý trạng thái học sinh có cấu trúc (Strategy C)

Tham khảo: https://docs.langchain.com/oss/python/deepagents/harness
"""
import os
import json
import re
from pathlib import Path
from typing import Literal, Optional
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from deepagents import create_deep_agent
from subagents import ALL_SUBAGENTS
from student_model import StudentModel
from evaluation import SessionLogger, ContextMonitor, EvaluationProbe, new_session_id

load_dotenv()

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

FREE_MODELS = {
    "llama-3.3-70b":    "meta-llama/llama-3.3-70b-instruct:free",
    "llama-3.1-8b":     "meta-llama/llama-3.1-8b-instruct:free",
    "gemma-4-31b-it":   "google/gemma-4-31b-it:free",
    "gpt-oss-120b":     "openai/gpt-oss-120b:free",
    "gpt-oss-20b":      "openai/gpt-oss-20b:free",
    "gemma-3-27b-it":   "google/gemma-3-27b-it:free",
}

ContextStrategy = Literal["A", "B", "C"]

STRATEGY_NAMES = {
    "A": "A — Built-in Harness (суммирование + разгрузка)",
    "B": "B — MemoryMiddleware (AGENTS.md кросс-сессионная)",
    "C": "C — Student Model Memory (структурированное состояние + MemoryMiddleware)",
}


def _get_model(model_name: str | None = None, *, max_tokens: int = 1024,
               provider: str = "openrouter", request_timeout: float | None = None):
    if type(max_tokens) is not int or max_tokens <= 0:
        raise ValueError("max_tokens must be a positive integer")
    if provider == "groq":
        api_key = os.getenv("GROQ_API_KEY", "")
        if not api_key or api_key == "your_groq_api_key_here":
            raise ValueError("Set GROQ_API_KEY in your local .env file (https://console.groq.com/keys)")
        try:
            from langchain_groq import ChatGroq
        except ImportError as exc:
            raise RuntimeError("Install the optional Groq integration: pip install langchain-groq") from exc
        return ChatGroq(
            model=model_name or os.getenv("GROQ_MODEL_NAME", "openai/gpt-oss-20b"),
            api_key=api_key,
            temperature=0.3,
            max_tokens=max_tokens,
            max_retries=0,
            **({"timeout": request_timeout} if request_timeout is not None else {}),
        )
    if provider != "openrouter":
        raise ValueError("Unsupported model provider")
    api_key = os.getenv("OPENROUTER_API_KEY", "")
    if not api_key or api_key == "your_openrouter_api_key_here":
        raise ValueError(
            "Отсутствует OPENROUTER_API_KEY!\n"
            "1. Перейдите на https://openrouter.ai/keys\n"
            "2. Зарегистрируйтесь бесплатно через Google\n"
            "3. Создайте API ключ\n"
            "4. Скопируйте .env.example -> .env\n"
            "5. Заполните: OPENROUTER_API_KEY=ваш_ключ"
        )
    name = model_name or os.getenv("MODEL_NAME", "meta-llama/llama-3.3-70b-instruct:free")
    return ChatOpenAI(
        model=name,
        base_url=OPENROUTER_BASE_URL,
        api_key=api_key,
        temperature=0.3,
        max_tokens=max_tokens,
        default_headers={
            "HTTP-Referer": "https://github.com/math-tutor-thesis",
            "X-Title": "Adaptive Math Tutor Thesis",
        },
    )


# ── System prompts ────────────────────────────────────────────────────────────

ORCHESTRATOR_PROMPT = """Вы — умный и терпеливый репетитор по математике старших классов.
Задача: Помочь учащимся подготовиться к университетским экзаменам по математике через адаптивную обратную связь.

ПРОЦЕСС КАЖДОГО ХОДА:
1. Прочитайте решение/вопрос учащегося
2. Вызовите под-агента 'diagnostic' для анализа ошибки (ВСЕГДА делайте это первым)
3. На основе диагноза:
   - Если серьёзная ошибка (severity=high/medium): вызовите под-агента 'solver' для объяснения
   - Если лёгкая ошибка (severity=low) или учащийся понял: вызовите под-агента 'generator' для упражнений
   - Если ошибок нет: похвалите и предложите следующий шаг
4. Объедините результаты и ответьте учащемуся дружелюбно

СТИЛЬ:
- На русском, дружелюбный, конкретный
- Избегайте слишком длинных объяснений (максимум 5-6 предложений для основного ответа)
- Завершите вопросом проверки понимания"""

ORCHESTRATOR_PROMPT_C = ORCHESTRATOR_PROMPT + """

=== STUDENT MODEL MEMORY (Strategy C) ===
Файл /student_model.md содержит ПОЛНУЮ структурированную историю обучения учащегося.

ОБЯЗАТЕЛЬНО перед каждым ответом:
1. Прочитайте /student_model.md с помощью инструмента read_file
2. Используйте информацию об ошибках прошлых ходов при формировании ответа
3. После ответа обновите файл через edit_file:
   - В разделе "Лỗи đã phát hiện" добавьте новую ошибку (если есть)
   - В разделе "Bài tập đã giao" добавьте выданное упражнение (если есть)
   - Обновите поле "Số turn" (увеличьте на 1)
   - Обновите "Tỷ lệ giải quyết lỗi" на основе текущего прогресса

Это — основной технический вклад диссертации:
Strategy C сохраняет СТРУКТУРИРОВАННЫЙ контекст, в отличие от:
- Strategy A: полагается на встроенное суммирование (теряет детали)
- Strategy B: неструктурированная AGENTS.md (нет числовых метрик)"""


# ── Factory function ──────────────────────────────────────────────────────────

def create_math_tutor(
    strategy: ContextStrategy = "C",
    student_name: str = "Học sinh",
    topic: str = "Ôn tập Toán THPT",
    workdir: Path = None,
    model_name: str = None,
):
    """
    Tạo DeepAgent gia sư Toán với chiến lược quản lý context.

    Returns:
        (agent, workdir)
    """
    if workdir is None:
        workdir = Path(f"/tmp/math_tutor_{student_name.replace(' ', '_')}")
    workdir.mkdir(parents=True, exist_ok=True)

    model = _get_model(model_name)
    skills_dir = str(Path(__file__).parent / "skills")

    if strategy == "A":
        agent = create_deep_agent(
            model=model,
            system_prompt=ORCHESTRATOR_PROMPT,
            subagents=ALL_SUBAGENTS,
            skills=[skills_dir],
            debug=False,
        )

    elif strategy == "B":
        agents_md = workdir / "AGENTS.md"
        if not agents_md.exists():
            agents_md.write_text(
                f"# Долгосрочная память — {student_name}\n\n"
                "## Часто ошибочные концепции\n(Нет)\n\n"
                "## Предпочтения в обучении\n(Нет)\n",
                encoding="utf-8",
            )
        agent = create_deep_agent(
            model=model,
            system_prompt=ORCHESTRATOR_PROMPT,
            subagents=ALL_SUBAGENTS,
            memory=[str(agents_md)],
            skills=[skills_dir],
            debug=False,
        )

    else:  # Strategy C
        agents_md = workdir / "AGENTS.md"
        if not agents_md.exists():
            agents_md.write_text(
                f"# Долгосрочная память — {student_name}\n\n"
                "## Часто ошибочные концепции (автоматическое обновление)\n(Нет)\n\n"
                "## Недавно выданные упражнения\n(Нет)\n",
                encoding="utf-8",
            )
        agent = create_deep_agent(
            model=model,
            system_prompt=ORCHESTRATOR_PROMPT_C,
            subagents=ALL_SUBAGENTS,
            memory=[str(agents_md)],
            skills=[skills_dir],
            debug=False,
        )

    return agent, workdir


# ── TutorSession ──────────────────────────────────────────────────────────────

class TutorSession:
    """
    Quản lý một phiên học — tích hợp logging, monitoring, evaluation.

    So với phiên bản gốc, bổ sung:
    - SessionLogger : ghi log từng turn vào sessions.jsonl
    - ContextMonitor: đo context size
    - EvaluationProbe: kiểm tra context retention mỗi N turns
    - StudentModel  : trạng thái học sinh có cấu trúc (Strategy C)
    """

    def __init__(
        self,
        strategy: ContextStrategy = "C",
        student_name: str = "Học sinh",
        topic: str = "Ôn tập Toán THPT",
        model_name: str = None,
        probe_interval: int = 5,
    ):
        self.strategy = strategy
        self.student_name = student_name
        self.topic = topic
        self.model_name = model_name or os.getenv("MODEL_NAME", "meta-llama/llama-3.3-70b-instruct:free")

        # Workdir
        self.workdir = Path(f"/tmp/math_tutor_{student_name.replace(' ', '_')}")
        self.agent, self.workdir = create_math_tutor(
            strategy=strategy,
            student_name=student_name,
            topic=topic,
            workdir=self.workdir,
            model_name=model_name,
        )

        # Conversation history
        self.messages: list[dict] = []
        self.turn_count = 0

        # Session ID duy nhất
        self.session_id = new_session_id(strategy)

        # ── Evaluation components (MỚI) ────────────────────────────────────
        self.logger = SessionLogger(
            session_id=self.session_id,
            strategy=strategy,
            student_name=student_name,
            topic=topic,
            model_name=self.model_name,
        )
        self.context_monitor = ContextMonitor(
            workdir=self.workdir,
            strategy=strategy,
        )
        self.probe = EvaluationProbe(
            topic=topic,
            interval=probe_interval,
        )

        # StudentModel — chỉ dùng nội bộ để track, Strategy C dùng cả file
        self.student_model = StudentModel.new_session(
            student_name=student_name,
            topic=topic,
            strategy=strategy,
        )

        # Khởi tạo student_model.md file (Strategy C)
        if strategy == "C":
            sm_path = self.workdir / "student_model.md"
            self.student_model.save_to_file(sm_path)

        # Ghi session start
        self.logger.log_session_start({
            "session_id": self.session_id,
            "model_name": self.model_name,
        })

    # ── Chat ──────────────────────────────────────────────────────────────────

    def chat(self, user_input: str) -> dict:
        """
        Gửi một lượt chat đến DeepAgent.
        Tích hợp: logging, context monitoring, probe injection, student model update.

        Returns: {
            reply, turn_count, strategy_name,
            student_model (str), session_id,
            metrics (dict), is_probe (bool)
        }
        """
        self.turn_count += 1
        self.student_model.increment_turn()

        # Kiểm tra có probe turn không
        is_probe = self.probe.should_probe(self.turn_count)
        probe_question = ""
        actual_input = user_input

        if is_probe:
            probe_question = self.probe.get_probe_question()
            # Append probe vào input, agent không biết đây là probe
            actual_input = (
                f"{user_input}\n\n"
                f"[Câu hỏi bổ sung từ giáo viên: {probe_question}]"
            )

        # Log turn start
        self.logger.turn_start(user_input, self.messages)

        # Context snapshot trước khi gọi
        self.context_monitor.snapshot(self.turn_count, self.messages)

        # Append user message
        self.messages.append({"role": "user", "content": actual_input})

        # ── Gọi DeepAgent ────────────────────────────────────────────────────
        result = self.agent.invoke({"messages": self.messages})
        reply = result["messages"][-1].content

        # Lưu reply vào history
        self.messages.append({"role": "assistant", "content": reply})

        # ── Parse diagnostic info từ reply ───────────────────────────────────
        diag = self._extract_diagnostic(reply)
        has_error = diag.get("has_error", False)
        error_type = diag.get("error_type", "")
        error_severity = diag.get("severity", "")
        error_topic = diag.get("topic", self.topic)

        # Cập nhật StudentModel từ diagnostic
        if has_error:
            self.student_model.add_error_from_diagnostic(diag, turn=self.turn_count)
        if "упражнение" in reply.lower() or "задача" in reply.lower():
            self.student_model.add_exercise(
                topic=error_topic or self.topic,
                question_summary=reply[:100],
                turn=self.turn_count,
            )

        # Subagents called (heuristic từ reply)
        subagents_called = self._detect_subagents_called(reply)

        # ── Probe scoring ─────────────────────────────────────────────────────
        probe_score = -1.0
        if is_probe and probe_question:
            error_keywords = [e.topic + " " + e.description for e in self.student_model.errors]
            probe_score = self.probe.score_response(probe_question, reply, error_keywords)
            self.probe.record(self.turn_count, probe_question, probe_score, reply)
            self.student_model.add_probe_result(probe_question, probe_score, self.turn_count)

        # ── Ghi student_model.md (Strategy C) ────────────────────────────────
        student_model_content = ""
        if self.strategy == "C":
            sm_path = self.workdir / "student_model.md"
            self.student_model.save_to_file(sm_path)
            student_model_content = sm_path.read_text(encoding="utf-8")

        # ── Log turn end ──────────────────────────────────────────────────────
        self.logger.turn_end(
            turn_n=self.turn_count,
            reply=reply,
            has_error=has_error,
            error_type=error_type,
            error_severity=error_severity,
            error_topic=error_topic,
            subagents_called=subagents_called,
            is_probe=is_probe,
            probe_question=probe_question,
            probe_score=probe_score,
            student_model_snapshot=self.student_model.to_snapshot_dict(),
        )

        return {
            "reply": reply,
            "turn_count": self.turn_count,
            "strategy_name": STRATEGY_NAMES[self.strategy],
            "student_model": student_model_content,
            "session_id": self.session_id,
            "is_probe": is_probe,
            "probe_score": probe_score,
            "has_error": has_error,
            "error_type": error_type,
            "metrics": self._current_metrics(),
            "workdir": str(self.workdir),
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _extract_diagnostic(self, reply: str) -> dict:
        """
        Cố gắng parse JSON từ diagnostic subagent trong reply của Orchestrator.
        Orchestrator thường nhúng JSON từ diagnostic vào reply của mình.
        """
        json_pattern = re.compile(r'\{[^{}]*"has_error"[^{}]*\}', re.DOTALL)
        match = json_pattern.search(reply)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
        # Fallback: heuristic từ keywords trong reply
        has_error = any(kw in reply.lower() for kw in ["ошибка", "неправильно", "lỗi", "sai"])
        severity = "medium"
        if "серьёзн" in reply.lower() or "high" in reply.lower():
            severity = "high"
        elif "небольш" in reply.lower() or "low" in reply.lower():
            severity = "low"
        return {
            "has_error": has_error,
            "topic": self.topic,
            "error_type": "unknown",
            "severity": severity,
            "description": "",
        }

    def _detect_subagents_called(self, reply: str) -> list[str]:
        """Heuristic: phát hiện sub-agent nào đã được gọi dựa trên nội dung reply."""
        called = []
        reply_lower = reply.lower()
        if any(kw in reply_lower for kw in ["анализ условия", "шаг 1", "шаг 2", "bước"]):
            called.append("solver")
        if any(kw in reply_lower for kw in ["практическая задача", "подсказка", "bài tập"]):
            called.append("generator")
        if any(kw in reply_lower for kw in ["has_error", "error_type", "severity"]):
            called.append("diagnostic")
        if not called:
            called.append("diagnostic")  # Luôn có diagnostic
        return called

    def _current_metrics(self) -> dict:
        """Metrics hiện tại của session."""
        return {
            "turn_count": self.turn_count,
            "total_errors": len(self.student_model.errors),
            "error_repeat_rate": round(self.student_model.error_repeat_rate, 4),
            "resolution_rate": round(self.student_model.resolution_rate, 4),
            "avg_mastery": round(self.student_model.avg_mastery, 4),
            "avg_probe_score": self.probe.avg_score(),
            "context_growth_rate": round(self.context_monitor.get_growth_rate(), 2),
        }

    # ── Public API ────────────────────────────────────────────────────────────

    def get_student_model(self) -> str:
        """Đọc nội dung student_model.md hiện tại."""
        if self.strategy == "C":
            sm_path = self.workdir / "student_model.md"
            if sm_path.exists():
                return sm_path.read_text(encoding="utf-8")
        return self.student_model.to_structured_md()

    def get_session_summary(self) -> dict:
        """Tổng kết phiên học."""
        summary = {
            "session_id": self.session_id,
            "strategy": self.strategy,
            "total_turns": self.turn_count,
            "total_errors": len(self.student_model.errors),
            "error_repeat_rate": round(self.student_model.error_repeat_rate, 4),
            "resolution_rate": round(self.student_model.resolution_rate, 4),
            "avg_mastery": round(self.student_model.avg_mastery, 4),
            "avg_probe_score": self.probe.avg_score(),
            "context_monitor": self.context_monitor.to_summary(),
            "mastery_by_topic": {t: round(m.score, 4) for t, m in self.student_model.mastery.items()},
        }
        self.logger.log_session_end(summary)
        return summary

    def save_student_model_json(self):
        """Lưu full StudentModel JSON để debug."""
        path = self.workdir / "student_model_full.json"
        self.student_model.save_json(path)
        return path

    @property
    def strategy_name(self) -> str:
        return STRATEGY_NAMES[self.strategy]
