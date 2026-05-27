import random

from flask import session


def generate_captcha():
    left = random.randint(2, 9)
    right = random.randint(2, 9)
    session["captcha_answer"] = str(left + right)
    return f"{left} + {right}"


def validate_captcha(answer):
    expected = session.pop("captcha_answer", None)
    return bool(expected) and str(answer).strip() == expected
