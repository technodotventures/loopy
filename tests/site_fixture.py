"""A private copy of the exact inputs the site evaluators read."""

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = "docs/index.html"
BRAND = "docs/brand/index.html"
SCORER = ".loopy/evaluators/site_score.py"


class Site:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(exist_ok=True)
        for name in ("SPEC.md", "README.md", "AGENTS.md", "loopy.yml"):
            shutil.copyfile(ROOT / name, root / name)
        (root / "templates").mkdir()
        shutil.copyfile(ROOT / "templates/loopy.yml", root / "templates/loopy.yml")
        for name in ("docs", "examples", "brand", ".loopy/evaluators"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))

    def edit(self, name: str, old: str, new: str):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        if old not in text:
            raise AssertionError(f"{old!r} not in {name}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def snapshot(self):
        return {
            p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()
        }
