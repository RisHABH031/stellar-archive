import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-prod")
    DATABASE_PATH = os.path.join(BASE_DIR, "stellar_archive.db")

    # External APIs
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    NASA_API_KEY = os.getenv("NASA_API_KEY", "DEMO_KEY")

    # Quiz & Progression Rules
    QUIZ_QUESTION_COUNT = 15
    PASSING_PERCENTAGE = 60.0  # 9 out of 15 unlocks the next difficulty
    QUIZ_TIME_LIMITS = {
        "Beginner": 600,      # 10 minutes
        "Intermediate": 720,  # 12 minutes
        "Advanced": 900       # 15 minutes
    }
    DIFFICULTY_ORDER = ["Beginner", "Intermediate", "Advanced"]