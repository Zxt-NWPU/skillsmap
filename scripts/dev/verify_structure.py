"""Check the directory skeleton and local documentation links."""

import re
from pathlib import Path

from bootstrap_structure import DIRECTORIES, ROOT


def main() -> None:
    issues = []
    for relative in DIRECTORIES:
        directory = ROOT / relative
        if not directory.is_dir() or not (directory / "README.md").is_file():
            issues.append(f"Missing directory/README: {relative}")

    # Historical selection documents retain their original external paths.
    documents = [ROOT / "README.md", ROOT / "AGENTS.md"]
    documents.extend(ROOT / relative / "README.md" for relative in DIRECTORIES)
    documents.extend([
        ROOT / "docs/设计阶段/SkillsMap产品设计理念.md",
        ROOT / "docs/开发协作/项目结构与命名规范.md",
        ROOT / "docs/算法设计/算法设计交接模板.md",
        ROOT / "docs/测试验收/首版验收清单.md",
        ROOT / "docs/开发协作/Git协作规范.md",
        ROOT / "docs/开发协作/两人任务分工.md",
        ROOT / "docs/开发协作/团队同步检查记录.md",
        ROOT / "docs/算法设计/C8_SkillMap完整选题设计.md",
    ])
    documents.extend(sorted(
        path for path in (ROOT / "docs/前端设计/参考资料").glob("*.md")
        if path.name != "README.md"
    ))
    for document in documents:
        if not document.is_file():
            issues.append(f"Missing file: {document.relative_to(ROOT)}")
            continue
        for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
                continue
            target_path = target.split("#", 1)[0].strip("<>")
            if target_path and not (document.parent / target_path).exists():
                issues.append(f"Broken link in {document.relative_to(ROOT)}: {target}")
    if issues:
        raise SystemExit("\n".join(issues))
    print(f"OK: {len(DIRECTORIES)} directories and {len(documents)} documentation files checked.")


if __name__ == "__main__":
    main()
