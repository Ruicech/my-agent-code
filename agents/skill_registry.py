from dataclasses import dataclass
from pathlib import Path


@dataclass
class SkillDocument:
    name: str
    description: str
    path: Path
    body: str


class SkillRegistry:
    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.skills: dict[str, SkillDocument] = {}
        self.reload()

    def reload(self) -> None:
        self.skills = {}
        if not self.skills_dir.exists():
            return
        for path in sorted(self.skills_dir.rglob("SKILL.md")):
            doc = self._load_skill(path)
            self.skills[doc.name] = doc

    def list_manifest(self) -> list[dict]:
        return [
            {
                "name": doc.name,
                "description": doc.description,
                "path": str(doc.path),
            }
            for doc in self.skills.values()
        ]

    def describe_available(self) -> str:
        if not self.skills:
            return "(no skills found)"
        lines = []
        for doc in self.skills.values():
            description = f": {doc.description}" if doc.description else ""
            lines.append(f"- {doc.name}{description}")
        return "\n".join(lines)

    def load(self, name: str) -> str:
        doc = self.skills.get(name)
        if not doc:
            available = ", ".join(self.skills.keys()) or "none"
            return f"Error: Unknown skill '{name}'. Available skills: {available}"
        return (
            f"<skill name=\"{doc.name}\" path=\"{doc.path}\">\n"
            f"{doc.body.strip()}\n"
            f"</skill>"
        )

    def _load_skill(self, path: Path) -> SkillDocument:
        raw = path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(raw)
        name = str(meta.get("name") or path.parent.name).strip()
        description = str(meta.get("description") or "").strip()
        return SkillDocument(
            name=name,
            description=description,
            path=path,
            body=body,
        )


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        return {}, raw
    parts = raw.split("---", 2)
    if len(parts) < 3:
        return {}, raw
    meta = parse_simple_yaml(parts[1])
    return meta, parts[2].lstrip()


def parse_simple_yaml(text: str) -> dict:
    meta = {}
    current_key = None
    current_lines = []
    for line in text.splitlines():
        if not line.strip():
            if current_key:
                current_lines.append("")
            continue
        if line.startswith((" ", "\t")) and current_key:
            current_lines.append(line.strip())
            continue
        if current_key:
            meta[current_key] = "\n".join(current_lines).strip()
            current_key = None
            current_lines = []
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value in ("|", ">"):
            current_key = key
            current_lines = []
        else:
            meta[key] = value.strip("\"'")
    if current_key:
        meta[current_key] = "\n".join(current_lines).strip()
    return meta
