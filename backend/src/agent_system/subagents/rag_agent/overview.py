"""Recognize questions about the purpose of the selected repository."""

import re
import unicodedata
from pathlib import Path

# Match the complete question. A named file, feature or symbol must still go
# through regular retrieval, even if the question also mentions the project.
_SUBJECT = r"(?:project|repo|repository|du an|do an|thu muc|folder|codebase|ma nguon)"
_LOCATION = rf"(?:o trong|trong|o) (?:day|nay|{_SUBJECT}(?: nay)?)"
_TOPIC = rf"(?:{_SUBJECT}(?: nay)?|code (?:nay|{_LOCATION}))"
_PURPOSE = r"(?:y tuong|muc dich|chuc nang|nhiem vu|tac dung)(?: chinh)?"
_QUESTIONS = (
    rf"(?:{_PURPOSE} (?:cua )?)?{_TOPIC} "
    rf"(?:(?:duoc )?(?:viet |xay dung |dung |tao ra )?de lam gi|lam gi|code gi|la gi|"
    rf"(?:noi |la )?ve (?:cai )?gi|co {_PURPOSE} gi|giai quyet van de gi)(?: {_LOCATION})?",
    rf"(?:gioi thieu|tom tat|mo ta|giai thich|tong quan)(?: tong quan| so qua)?(?: ve)? {_TOPIC}",
    rf"(?:day la {_SUBJECT} gi|{_LOCATION} co gi|{_PURPOSE} cua {_TOPIC})",
    rf"(?:summarize|describe|explain) (?:this|the) {_SUBJECT}",
    rf"what (?:does (?:this|the) {_SUBJECT} do|is (?:this|the) {_SUBJECT} (?:about|for)|"
    rf"is the purpose of (?:this|the) {_SUBJECT})",
)
_README_ORDER = ("readme.md", "readme.markdown", "readme.rst", "readme.txt")


def is_project_overview(question: str, root: Path) -> bool:
    text = question.casefold().strip().removeprefix("/qa ").removeprefix("/ask ")
    # Treat the selected folder's name as the subject in "Atlas làm gì?",
    # or as a qualifier in "project Atlas làm gì?". Keep subpaths intact.
    aliases = [str(root).casefold()]
    if root.name and not re.fullmatch(_SUBJECT, root.name.casefold()):
        aliases.append(root.name.casefold())
    alias = "|".join(map(re.escape, aliases))
    text = re.sub(r"(?<![\w/\\])(?:" + alias + r")(?![\w/\\])", " selectedrepo ", text)
    text = unicodedata.normalize("NFD", text.replace("đ", "d"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = " ".join(re.findall(r"\w+", text))
    text = re.sub(rf"\b({_SUBJECT}(?: nay)?) selectedrepo\b", r"\1", text)
    text = re.sub(r"\bselectedrepo\b", "project", text)
    # Strip only conversational framing, keeping any content-specific qualifiers.
    text = re.sub(
        r"^(?:dua tren readme(?: md)? )?(?:ban (?:co the |hay )?)?(?:hay |vui long |please )?"
        r"(?:cho (?:toi|minh) biet |toi muon biet |minh muon biet )?", "", text,
    )
    text = re.sub(r"(?: cho (?:toi|minh))?(?: duoc khong| khong| vay| the)?(?: nhe| nhi| a)?$", "", text)
    return any(re.fullmatch(pattern, text) for pattern in _QUESTIONS)


def root_readme(paths: set[str]) -> str | None:
    """Select one indexed top-level project document, never a dependency's README."""
    candidates = (path for path in paths if path.casefold() in _README_ORDER)
    return min(candidates, key=lambda path: (_README_ORDER.index(path.casefold()), path), default=None)
