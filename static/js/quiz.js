document.addEventListener("DOMContentLoaded", () => {
    // ==========================================
    // 1. AI Wrong-Answer Explainer (results.html)
    // ==========================================
    document.querySelectorAll(".btn-explain-ai").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const answerId = btn.dataset.answerId;
            const wrap = btn.closest(".ai-explainer-wrap");
            const feedbackBox = wrap.querySelector(".ai-feedback-box");

            btn.disabled = true;
            btn.textContent = "Thinking...";

            try {
                const res = await fetch("/quiz/api/explain-answer", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ attempt_answer_id: answerId }),
                });
                const data = await res.json();

                feedbackBox.textContent = "";
                const label = document.createElement("strong");
                label.textContent = "Astro AI Tutor: ";
                feedbackBox.appendChild(label);
                feedbackBox.appendChild(
                    document.createTextNode(data.explanation || data.error || "No explanation returned.")
                );

                feedbackBox.hidden = false;
                btn.remove();
            } catch (err) {
                btn.disabled = false;
                btn.textContent = "Retry AI Explanation";
            }
        });
    });

    // ==========================================
    // 2. Active Quiz Arena (take_quiz.html)
    // ==========================================
    const quizForm = document.getElementById("quizForm");
    if (!quizForm) return;

    const totalQuestions = parseInt(quizForm.dataset.totalQuestions, 10) || 1;
    let remainingSeconds = parseInt(quizForm.dataset.remainingSeconds, 10) || 600;

    const slides = document.querySelectorAll(".question-slide");
    const navPills = document.querySelectorAll(".nav-pill");
    const prevBtn = document.getElementById("prevBtn");
    const nextBtn = document.getElementById("nextBtn");
    const submitBtn = document.getElementById("submitBtn");
    const answeredCounter = document.getElementById("answeredCounter");
    const timerDisplay = document.getElementById("timerDisplay");
    const timerBox = document.getElementById("timerBox");

    let currentQuestion = 1;
    let isAutoSubmitting = false;

    function showQuestion(num) {
        currentQuestion = Math.max(1, Math.min(totalQuestions, num));

        slides.forEach((slide) => {
            const qNum = parseInt(slide.dataset.question, 10);
            slide.classList.toggle("active", qNum === currentQuestion);
        });

        navPills.forEach((pill) => {
            const target = parseInt(pill.dataset.target, 10);
            pill.classList.toggle("current", target === currentQuestion);
        });

        prevBtn.disabled = currentQuestion === 1;
        nextBtn.style.display = currentQuestion === totalQuestions ? "none" : "inline-flex";
    }

    function updateAnsweredState() {
        let answeredCount = 0;
        for (let i = 1; i <= totalQuestions; i++) {
            const checked = quizForm.querySelector(`input[data-qnum="${i}"]:checked`);
            const pill = document.querySelector(`.nav-pill[data-target="${i}"]`);
            if (checked) {
                answeredCount++;
                if (pill) pill.classList.add("answered");
            }
        }
        answeredCounter.textContent = `${answeredCount} / ${totalQuestions}`;
        return answeredCount;
    }

    quizForm.querySelectorAll('input[type="radio"]').forEach((radio) => {
        radio.addEventListener("change", (e) => {
            const groupName = e.target.name;
            quizForm.querySelectorAll(`input[name="${groupName}"]`).forEach((r) => {
                r.closest(".option-card").classList.remove("selected");
            });
            e.target.closest(".option-card").classList.add("selected");
            updateAnsweredState();
        });
    });

    navPills.forEach((pill) => {
        pill.addEventListener("click", () => {
            showQuestion(parseInt(pill.dataset.target, 10));
        });
    });

    prevBtn.addEventListener("click", () => showQuestion(currentQuestion - 1));
    nextBtn.addEventListener("click", () => showQuestion(currentQuestion + 1));

    quizForm.addEventListener("submit", (e) => {
        if (isAutoSubmitting) return;
        const answeredCount = updateAnsweredState();
        if (answeredCount < totalQuestions) {
            const missing = totalQuestions - answeredCount;
            const proceed = confirm(
                `You still have ${missing} unanswered question(s). Submit quiz anyway?`
            );
            if (!proceed) {
                e.preventDefault();
            }
        }
    });

    function formatTime(secs) {
        const m = Math.floor(secs / 60);
        const s = secs % 60;
        return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }

    function tickTimer() {
        timerDisplay.textContent = formatTime(remainingSeconds);

        timerBox.classList.remove("timer-warn", "timer-danger");
        if (remainingSeconds <= 60) {
            timerBox.classList.add("timer-danger");
        } else if (remainingSeconds <= 120) {
            timerBox.classList.add("timer-warn");
        }

        if (remainingSeconds <= 0) {
            clearInterval(timerInterval);
            isAutoSubmitting = true;
            submitBtn.disabled = true;
            submitBtn.textContent = "Time Up! Submitting...";
            quizForm.submit();
            return;
        }
        remainingSeconds--;
    }

    showQuestion(1);
    updateAnsweredState();
    tickTimer();
    const timerInterval = setInterval(tickTimer, 1000);
});