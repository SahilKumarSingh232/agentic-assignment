from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from app.config import project_path

WORD_RE = re.compile(r"[a-z0-9]+", re.I)
PERCENT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|percent)(?![a-z])", re.I)
STOP_WORDS = {
    "a", "about", "an", "and", "are", "can", "do", "does", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "please", "the", "to", "what",
    "when", "where", "which", "who", "with",
}


@dataclass
class Passage:
    source: str
    title: str
    section: str
    text: str
    conflict_group: str = ""

    @property
    def citation(self) -> str:
        return f"{self.source} - {self.section}"

    def to_dict(self) -> dict:
        return asdict(self)


def load_passages() -> list[Passage]:
    folder = project_path("SAMPLE_DOCS_DIR", "sample_docs")
    passages: list[Passage] = []
    for path in sorted(folder.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        metadata: dict[str, str] = {}
        if raw.startswith("---\n"):
            parts = raw.split("---", 2)
            if len(parts) == 3:
                raw = parts[2]
                for line in parts[1].splitlines():
                    if ":" in line:
                        key, value = line.split(":", 1)
                        metadata[key.strip()] = value.strip().strip("\"'")
        title = metadata.get("title", path.stem.replace("_", " ").title())
        headings = list(re.finditer(r"(?m)^#{1,3}\s+(.+)$", raw))
        for index, match in enumerate(headings):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(raw)
            text = raw[match.end():end].strip()
            if text:
                passages.append(Passage(
                    source=path.name,
                    title=title,
                    section=match.group(1).strip(),
                    text=text,
                    conflict_group=metadata.get("conflict_group", ""),
                ))
        if not headings and raw.strip():
            passages.append(Passage(path.name, title, "Overview", raw.strip(), metadata.get("conflict_group", "")))
    return passages


def retrieve(question: str, limit: int = 6) -> list[Passage]:
    passages = load_passages()
    query = set(WORD_RE.findall(question.lower())) - STOP_WORDS
    if not query:
        return []

    def score(passage: Passage) -> int:
        content = set(WORD_RE.findall(f"{passage.title} {passage.section} {passage.text}".lower()))
        title = set(WORD_RE.findall(passage.title.lower()))
        section = set(WORD_RE.findall(passage.section.lower()))
        return len(query & content) + 2 * len(query & title) + 2 * len(query & section)

    ranked = sorted(((score(item), index, item) for index, item in enumerate(passages)), key=lambda row: (-row[0], row[1]))
    selected = [item for points, _, item in ranked[:limit] if points > 0]
    groups = {item.conflict_group for item in selected if item.conflict_group}
    if groups:
        selected.extend(item for item in passages if item.conflict_group in groups and item not in selected)
    return selected


def conflicts(passages: list[Passage]) -> list[str]:
    groups: dict[str, list[Passage]] = {}
    for item in passages:
        if item.conflict_group:
            groups.setdefault(item.conflict_group, []).append(item)
    issues: list[str] = []
    for group, items in groups.items():
        values_by_doc: dict[str, set[str]] = {}
        for item in items:
            values = {match.group(0).replace(" ", "").lower() for match in PERCENT_RE.finditer(item.text)}
            if values:
                values_by_doc.setdefault(item.source, set()).update(values)
        all_values = {value for values in values_by_doc.values() for value in values}
        if len(values_by_doc) > 1 and len(all_values) > 1:
            issues.append(f"Conflicting {group} values appear in {', '.join(sorted(values_by_doc))}.")
    return issues
