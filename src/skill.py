from dataclasses import dataclass
from pathlib import Path

import yaml

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"

# Справочные файлы, которые подмешиваются в инструкцию навыка при загрузке.
SKILL_RESOURCES: dict[str, tuple[str, ...]] = {
    "destination-advisor": ("places.md",),
    "trip-booking": (),
}


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    description: str
    system_prompt: str


def load_skill(dir_name: str, resource_files: tuple[str, ...] = ()) -> Skill:
    """Читает SKILL.md: метаданные из заголовка, инструкцию из тела, плюс справочные файлы."""
    skill_dir = SKILLS_DIR / dir_name
    raw = (skill_dir / "SKILL.md").read_text(encoding="utf-8")

    _, frontmatter_raw, body = raw.split("---", 2)
    frontmatter = yaml.safe_load(frontmatter_raw)

    parts = [body.strip()]
    for resource_file in resource_files:
        parts.append(f"# {resource_file}\n" + (skill_dir / resource_file).read_text(encoding="utf-8").strip())

    return Skill(
        name=frontmatter["name"],
        version=str(frontmatter["version"]),
        description=" ".join(frontmatter["description"].split()),
        system_prompt="\n\n".join(parts),
    )


def load_all_skills() -> dict[str, Skill]:
    return {name: load_skill(name, resource_files=resources) for name, resources in SKILL_RESOURCES.items()}
