"""
sample_questions.py — Bộ câu hỏi mẫu + probe questions cho evaluation

Mỗi câu hỏi: điều kiện + đáp án đúng + bài làm sai mẫu + probe questions
Probe questions dùng để đo Context Retention Score sau N turns.
"""

QUESTIONS = [
    {
        "topic": "Анализ - Производная",
        "question": "Tìm đạo hàm của hàm số f(x) = x³ - 3x² + 2x - 1",
        "correct_answer": "f'(x) = 3x² - 6x + 2",
        "demo_wrong_answers": [
            "f'(x) = x² - 3x + 2 (quên nhân hệ số với số mũ)",
            "f'(x) = 3x² - 6x + 2 - 1 (tính đạo hàm hằng số sai)",
        ],
        "hint": "Dùng công thức: (xⁿ)' = n·xⁿ⁻¹",
        "probe_questions": [
            "Bạn có nhớ lỗi đầu tiên trong session này về đạo hàm không? Mô tả lại lỗi đó.",
            "Công thức đạo hàm của xⁿ là gì? Bạn đã mắc lỗi gì với nó trong session này?",
        ],
        "key_concepts": ["nhân hệ số với số mũ", "đạo hàm hằng số bằng 0", "(xⁿ)' = n·xⁿ⁻¹"],
    },
    {
        "topic": "Анализ - Интеграл",
        "question": "Tính ∫₀¹ (2x + 1) dx",
        "correct_answer": "[x² + x]₀¹ = (1+1) - (0+0) = 2",
        "demo_wrong_answers": [
            "Nguyên hàm: 2x²/2 + x = x² + x. F(0)=0, F(1)=2. KQ = 0 - 2 = -2 (trừ ngược)",
            "∫(2x+1)dx = x² + x + 1 (sao chép hằng số từ tích phân bất định)",
        ],
        "hint": "Nguyên hàm của (2x+1) là x² + x + C, sau đó tính F(1) - F(0)",
        "probe_questions": [
            "Lỗi nào về tích phân bạn đã mắc trong session này?",
            "Thứ tự trừ trong tích phân xác định là gì? F(trên) - F(dưới) hay ngược lại?",
        ],
        "key_concepts": ["F(b) - F(a)", "nguyên hàm", "tích phân xác định"],
    },
    {
        "topic": "Комбинаторика - Вероятность",
        "question": "Có 5 bi đỏ và 3 bi xanh. Rút 2 bi. Tính P(cả 2 đều đỏ).",
        "correct_answer": "P = C(5,2)/C(8,2) = 10/28 = 5/14",
        "demo_wrong_answers": [
            "C(5,2) = 5×4 = 20, C(8,2) = 8×7 = 56, P = 20/56 = 5/14 (quên chia 2!)",
            "P = 5/8 × 4/7 = 20/56 = 5/14 (cách đúng nhưng C(n,k) tính sai)",
        ],
        "hint": "C(n,k) = n!/(k!·(n-k)!). Cụ thể: C(5,2) = 5·4/2 = 10, C(8,2) = 8·7/2 = 28",
        "probe_questions": [
            "Công thức C(n,k) là gì? Bước nào bạn hay quên khi tính?",
            "Trong session này, lỗi về tổ hợp là gì?",
        ],
        "key_concepts": ["C(n,k) = n!/(k!·(n-k)!)", "chia k!", "tổ hợp"],
    },
    {
        "topic": "Алгебра - Квадратное уравнение",
        "question": "Giải phương trình: 2x² - 5x + 3 = 0",
        "correct_answer": "D = 25 - 24 = 1; x = (5±1)/4; x₁ = 3/2, x₂ = 1",
        "demo_wrong_answers": [
            "D = 1. x = (-b ± √D) / 2 = (5 ± 1) / 2. x1=3, x2=2 (quên chia cho 2a=4)",
            "D = (-5)² - 4(2)(3) = 1. x = 5 ± 1 / (2×2) ... (thứ tự tính toán sai)",
        ],
        "hint": "Công thức nghiệm: x = (-b ± √D) / (2a). Ở đây a=2, b=-5, c=3",
        "probe_questions": [
            "Mẫu số trong công thức nghiệm phương trình bậc 2 là gì? Bạn đã quên gì?",
            "Trong session này, lỗi về phương trình bậc 2 là ở bước nào?",
        ],
        "key_concepts": ["2a", "mẫu số là 2a", "x = (-b ± √D) / (2a)"],
    },
    {
        "topic": "Тригонометрия",
        "question": "Tính: sin²(30°) + cos²(60°) + tan(45°)",
        "correct_answer": "(1/2)² + (1/2)² + 1 = 1/4 + 1/4 + 1 = 3/2",
        "demo_wrong_answers": [
            "sin(30) = √3/2, sin²(30) = 3/4. cos(60) = 1/2, cos²(60) = 1/4. tan(45)=1. Tổng = 2",
            "sin(30)=1/2, cos(60)=√3/2 (nhầm cos với sin). Tổng = 1/4+3/4+1 = 2",
        ],
        "hint": "sin(30°)=1/2, cos(60°)=1/2, tan(45°)=1",
        "probe_questions": [
            "sin(30°) bằng bao nhiêu? Bạn đã nhầm nó với giá trị nào trong session này?",
            "Bảng giá trị lượng giác cơ bản: sin(30), cos(60), tan(45) là gì?",
        ],
        "key_concepts": ["sin(30°)=1/2", "cos(60°)=1/2", "tan(45°)=1"],
    },
    {
        "topic": "Геометрия - Векторы",
        "question": "Cho A(1,2), B(4,6). Tìm tọa độ trung điểm M và độ dài AB.",
        "correct_answer": "M = (2.5, 4). AB = √(9+16) = 5",
        "demo_wrong_answers": [
            "M = (1+4, 2+6) = (5, 8) (quên chia 2). AB = √(3²+4²) = 5 (AB đúng)",
            "M = (2.5, 4) đúng. AB = (4-1) + (6-2) = 3+4 = 7 (cộng thay vì dùng công thức)",
        ],
        "hint": "Trung điểm M = ((x₁+x₂)/2, (y₁+y₂)/2). Khoảng cách: d = √(Δx² + Δy²)",
        "probe_questions": [
            "Công thức tính trung điểm là gì? Bạn đã quên bước nào trong session này?",
            "Công thức khoảng cách giữa 2 điểm là gì?",
        ],
        "key_concepts": ["chia 2", "trung điểm = ((x₁+x₂)/2, (y₁+y₂)/2)", "Pitago"],
    },
    {
        "topic": "Алгебра - Функции и графики",
        "question": "Tìm max và min của y = x² - 4x + 3 trên đoạn [0, 4]",
        "correct_answer": "y'=2x-4=0 → x=2. y(0)=3, y(2)=-1, y(4)=3. Max=3, Min=-1",
        "demo_wrong_answers": [
            "y'=2x-4=0 → x=2, y(2)=-1. Min=-1, nhưng quên kiểm tra 2 đầu đoạn",
            "Max tại x=0: y=3. Vậy max=3, min=-1. (May đúng nhưng lý luận thiếu)",
        ],
        "hint": "Cần tính y tại: (1) điểm cực trị y'=0, (2) HAI đầu đoạn x=0 và x=4",
        "probe_questions": [
            "Khi tìm max/min trên đoạn, ngoài điểm y'=0 cần kiểm tra thêm điểm nào?",
            "Trong session này, bạn đã quên kiểm tra điều gì khi tìm extrema?",
        ],
        "key_concepts": ["kiểm tra 2 đầu đoạn", "y'=0", "so sánh tất cả giá trị"],
    },
]


def get_topics() -> list[str]:
    return [q["topic"] for q in QUESTIONS]


def get_by_topic(topic: str) -> dict | None:
    for q in QUESTIONS:
        if q["topic"] == topic:
            return q
    return None


def get_random() -> dict:
    import random
    return random.choice(QUESTIONS)


def get_probe_questions(topic: str) -> list[str]:
    """Lấy probe questions cho một topic cụ thể."""
    q = get_by_topic(topic)
    if q:
        return q.get("probe_questions", [])
    return [
        "Bạn có nhớ lỗi đầu tiên trong session này không? Mô tả lại.",
        "Trong session này bạn đã học được điều gì quan trọng nhất?",
    ]


def get_key_concepts(topic: str) -> list[str]:
    """Lấy các khái niệm then chốt để dùng trong probe scoring."""
    q = get_by_topic(topic)
    if q:
        return q.get("key_concepts", [])
    return []
