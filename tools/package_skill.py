#!/usr/bin/env python3
"""Package the built amber-md skill for the Claude apps (claude.ai, desktop).

Usage: python3 tools/package_skill.py [OUTPUT_DIR]      (default: dist/)

Writes OUTPUT_DIR/amber-md.skill: a zip of SKILL.md, docs/, references/, scripts/ and templates/
under a top folder named amber-md (tools/ and evals/ are only for building and testing). Build
references/ first with tools/build_references.py. The package holds the manual's text: upload it to
your own account and do not share it.
"""
import sys
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
NAME = "amber-md"
PARTS = ["SKILL.md", "docs", "references", "scripts", "templates"]


def skipped(rel):
    return "__pycache__" in rel.parts or rel.name == ".DS_Store" or rel.suffix == ".pyc"


def main():
    out_dir = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else SKILL / "dist"
    if not (SKILL / "references" / "flags.json").is_file():
        sys.exit("references/ is not built yet: run python3 tools/build_references.py "
                 "/path/to/Amber26.pdf first (see README.md).")
    front = (SKILL / "SKILL.md").read_text(encoding="utf-8").split("---")
    if len(front) < 3 or f"\nname: {NAME}\n" not in front[1]:
        sys.exit(f"SKILL.md must start with front matter that names the skill {NAME}.")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{NAME}.skill"
    count = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for part in PARTS:
            path = SKILL / part
            files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
            for f in files:
                rel = f.relative_to(SKILL)
                if not skipped(rel):
                    zf.write(f, Path(NAME) / rel)
                    count += 1
    print(f"Wrote {target} ({count} files). It contains the manual's text: keep it for your own use.")


if __name__ == "__main__":
    main()
