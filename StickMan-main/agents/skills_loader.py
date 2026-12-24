"""Loads reusable domain skill rulebooks from skills/*.md into agent prompts."""
from .common import SKILLS


def load_skill(name):
    fn = name if name.endswith(".md") else f"{name}.md"
    p = SKILLS / fn
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8").strip()


def load_skills(names):
    chunks = []
    for n in names:
        txt = load_skill(n)
        if txt:
            chunks.append(txt)
    return "\n\n".join(chunks)


def list_skills():
    if not SKILLS.exists():
        return []
    return sorted(p.stem for p in SKILLS.glob("*.md"))
