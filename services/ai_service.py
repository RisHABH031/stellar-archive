import json
import re
import time
from google import genai
from google.genai import types
from config import Config


def _get_client():
    api_key = (Config.GEMINI_API_KEY or "").strip()
    if not api_key or "your_gemini" in api_key:
        return None
    return genai.Client(api_key=api_key)


def _candidate_models():
    """Tries configured model first, then less congested Gemini/Gemma fallbacks."""
    primary = (Config.GEMINI_MODEL or "gemini-3.1-flash-lite").strip()
    models = [
        primary,
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    ]
    return list(dict.fromkeys(models))


def _call_with_retry(client, model_name, contents, config, max_attempts=2):
    """Retries briefly on temporary 503 high-demand errors."""
    for attempt in range(max_attempts):
        try:
            return client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            err_msg = str(exc)
            is_503 = "503" in err_msg or "UNAVAILABLE" in err_msg
            if is_503 and attempt < max_attempts - 1:
                time.sleep(1.5)
                continue
            raise exc


def _clean_json_text(raw_text):
    text = (raw_text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def generate_ai_questions(topic_name, difficulty, count=15):
    client = _get_client()
    if not client:
        print("[AI Service]: GEMINI_API_KEY is missing or still placeholder in .env")
        return None

    difficulty_guidance = {
        "Beginner": "introductory, conceptual, clear language suitable for newcomers",
        "Intermediate": "moderately challenging, covering mechanisms, laws, and comparisons",
        "Advanced": "rigorous, university-level astrophysics, equations/limits, and modern discoveries",
    }.get(difficulty, "clear and educational")

    prompt = (
        f"Generate exactly {count} unique, scientifically accurate multiple-choice astronomy questions "
        f"on the topic '{topic_name}' at the '{difficulty}' level ({difficulty_guidance}).\n\n"
        "Return ONLY valid JSON matching this exact structure:\n"
        "{\n"
        '  "questions": [\n'
        "    {\n"
        '      "question_text": "...",\n'
        '      "option_a": "...",\n'
        '      "option_b": "...",\n'
        '      "option_c": "...",\n'
        '      "option_d": "...",\n'
        '      "correct_option": "A",\n'
        '      "explanation": "1-2 sentence explanation."\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Rules: correct_option MUST be one of A, B, C, or D."
    )

    gen_config = types.GenerateContentConfig(
        system_instruction="You are an expert astronomy professor creating accurate quiz assessments. Output valid JSON only.",
        response_mime_type="application/json",
        temperature=0.7,
    )

    for model_name in _candidate_models():
        try:
            response = _call_with_retry(client, model_name, prompt, gen_config)
            payload = json.loads(_clean_json_text(response.text))
            raw_questions = payload.get("questions", [])

            valid_questions = []
            for q in raw_questions:
                correct = str(q.get("correct_option", "")).strip().upper()
                if (
                    q.get("question_text")
                    and q.get("option_a")
                    and q.get("option_b")
                    and q.get("option_c")
                    and q.get("option_d")
                    and correct in ("A", "B", "C", "D")
                    and q.get("explanation")
                ):
                    valid_questions.append({
                        "question_text": str(q["question_text"]).strip(),
                        "option_a": str(q["option_a"]).strip(),
                        "option_b": str(q["option_b"]).strip(),
                        "option_c": str(q["option_c"]).strip(),
                        "option_d": str(q["option_d"]).strip(),
                        "correct_option": correct,
                        "explanation": str(q["explanation"]).strip(),
                    })

            if len(valid_questions) >= 5:
                print(f"[AI Service]: Generated {len(valid_questions[:count])} questions using {model_name}")
                return valid_questions[:count]
        except Exception as exc:
            print(f"[AI Service - {model_name} Error]: {exc}")

    return None


def explain_wrong_answer(question_text, selected_text, correct_text):
    client = _get_client()
    if not client:
        return "AI Tutor is unavailable right now (check GEMINI_API_KEY in .env)."

    prompt = (
        f"Question: {question_text}\n"
        f"Student's wrong answer: {selected_text}\n"
        f"Correct answer: {correct_text}\n\n"
        "In 2 to 4 clear, encouraging sentences, explain why the student's chosen answer is a common "
        "misconception or incorrect, and clarify why the correct answer is right."
    )

    gen_config = types.GenerateContentConfig(
        system_instruction="You are Astro Guide, a supportive and clear astronomy tutor.",
        temperature=0.5,
    )

    for model_name in _candidate_models():
        try:
            response = _call_with_retry(client, model_name, prompt, gen_config)
            text = (response.text or "").strip()
            if text:
                return text
        except Exception as exc:
            print(f"[AI Service - Explainer {model_name} Error]: {exc}")

    return "AI Tutor is experiencing high demand right now. Please rely on the standard explanation above."


def ask_astro_chatbot(user_message, history=None):
    client = _get_client()
    if not client:
        return "Astro Guide is offline because GEMINI_API_KEY is not configured in .env yet."

    history_lines = []
    if isinstance(history, list):
        for msg in history[-6:]:
            role = "Student" if msg.get("role") == "user" else "Astro Guide"
            text = str(msg.get("text", "")).strip()
            if text:
                history_lines.append(f"{role}: {text}")

    context_block = "\n".join(history_lines)
    full_prompt = (
        f"Recent conversation:\n{context_block}\n\nStudent's new question: {user_message}"
        if context_block
        else user_message
    )

    gen_config = types.GenerateContentConfig(
        system_instruction=(
            "You are Astro Guide, a friendly astronomy tutor for Stellar Archive. "
            "Answer astronomy and space science questions accurately in 3 to 5 simple sentences. "
            "If the user asks something completely unrelated to space or astronomy, politely guide "
            "them back to astronomy topics."
        ),
        temperature=0.6,
    )

    for model_name in _candidate_models():
        try:
            response = _call_with_retry(client, model_name, full_prompt, gen_config)
            text = (response.text or "").strip()
            if text:
                return text
        except Exception as exc:
            print(f"[AI Service - Chatbot {model_name} Error]: {exc}")

    return "Astro Guide is experiencing high demand right now. Please try again in a few seconds!"


def generate_learning_recommendations(progress_summary):
    client = _get_client()
    if not client:
        return None

    prompt = (
        f"Here is a student's current Stellar Archive astronomy progress:\n"
        f"{json.dumps(progress_summary, indent=2)}\n\n"
        "Give exactly 3 short, encouraging, actionable study recommendations (1-2 sentences each) "
        "telling the student which topic and level they should revise or attempt next and why."
    )

    gen_config = types.GenerateContentConfig(
        system_instruction="You are an academic astronomy mentor giving concise, practical study advice.",
        temperature=0.6,
    )

    for model_name in _candidate_models():
        try:
            response = _call_with_retry(client, model_name, prompt, gen_config)
            text = (response.text or "").strip()
            if text:
                return text
        except Exception as exc:
            print(f"[AI Service - Recommendations {model_name} Error]: {exc}")

    return None