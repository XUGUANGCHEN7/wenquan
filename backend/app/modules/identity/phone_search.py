import re

from sqlalchemy import false, func


def phone_matches(phone_column, code: str):
    if not re.fullmatch(r"\+?[0-9][0-9 ()-]*", code):
        return false()
    digits = re.sub(r"[^0-9]", "", code)
    mobile = re.fullmatch(r"(?:86)?(1[3-9][0-9]{9})", digits)
    candidates = (mobile[1], f"86{mobile[1]}") if mobile else (digits,)
    normalized = phone_column
    for separator in " +-()":
        normalized = func.replace(normalized, separator, "")
    return normalized.in_(candidates)
