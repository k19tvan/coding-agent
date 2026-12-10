"""Recognize questions about the purpose of the selected repository."""

import re
import unicodedata
from pathlib import Path


def is_project_overview(question: str, root: Path) -> bool:
    text = question.casefold().replace(str(root).casefold(), " ")
    if root.name and root.name.casefold() not in {"project", "repo", "repository"}:
        text = re.sub(r"(?<!\w)" + re.escape(root.name.casefold()) + r"(?!\w)", " ", text)
    text = unicodedata.normalize("NFD", text.replace("đ", "d"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = " ".join(re.findall(r"\w+", text))
    subject = r"(?:project|repo|repository|du an)"
    text = re.sub(r"^(?:hay |cho (?:toi|minh) biet |ban co the )", "", text)
    text = re.sub(r" (?:cho toi|cho minh|khong|nhe)$", "", text)
    return bool(re.fullmatch(
        rf"(?:dua tren readme md )?(?:(?:y tuong |muc dich )(?:cua )?)?{subject}"
        rf"(?: nay)? (?:(?:duoc )?(?:viet |xay dung )?de lam gi|dung de lam gi|lam gi|code gi|la gi|noi ve gi|co muc dich gi)"
        rf"(?: (?:trong|o) (?:day|nay|{subject}))?"
        rf"|(?:gioi thieu|tom tat|mo ta|tong quan)(?: tong quan)?(?: ve)? {subject}(?: nay)?"
        rf"|(?:summarize|describe) (?:this|the) {subject}"
        rf"|what (?:does (?:this|the) {subject} do|is (?:this|the) {subject} (?:about|for))",
        text,
    ))
