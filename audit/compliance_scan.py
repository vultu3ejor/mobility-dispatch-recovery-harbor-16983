import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Pattern text is assembled at runtime so this scanner does not match
# itself. Scan output files and .git are excluded and named below.
SECRET_PATTERNS = [
    "cph" + r"_[A-Za-z0-9_-]{12,}",
    "gh" + r"[pousr]_[A-Za-z0-9]{20,}",
    "github" + r"_pat_[A-Za-z0-9_]{20,}",
    "BEGIN " + r"(OPENSSH|RSA|EC|PRIVATE) KEY",
    "sk" + r"-(live|proj)-[A-Za-z0-9_-]{16,}",
]
COPYLEFT_DEP = re.compile(
    r"(?i)(depends|dependency|license\s*[:=]|spdx[^\n]*|pip install|"
    r"==|>=)[^\n]*\b(" + "GP" + "L|AG" + "PL|LG" + "PL|MP" + "L)\b")
EXCLUDED = {".git", "audit/compliance_scan.txt", "audit/SHA256SUMS"}


def main():
    secret_hits = []
    copyleft_hits = []
    scanned = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.split("/")[0] in EXCLUDED or rel in EXCLUDED:
            continue
        if "__pycache__" in rel or path.suffix == ".pyc":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        scanned += 1
        for pat in SECRET_PATTERNS:
            if re.search(pat, text):
                secret_hits.append(rel)
        if COPYLEFT_DEP.search(text):
            copyleft_hits.append(rel)
    inventory = {
        "runtime_dependencies": [],
        "components": [
            {"name": "python", "version": "3.12",
             "spdx": "PSF-2.0", "role": "runtime, standard library only"},
            {"name": "postgres", "version": "16-alpine",
             "spdx": "PostgreSQL", "role": "compose service image"},
            {"name": "this repository", "version": "1.0.0",
             "spdx": "MIT", "role": "original task code and docs"},
        ],
        "copyleft_dependency_hits": len(copyleft_hits),
        "secret_pattern_hits": len(secret_hits),
        "files_scanned": scanned,
    }
    (ROOT / "audit" / "spdx_inventory.json").write_text(
        json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    lines = [
        "compliance scan",
        f"files_scanned={scanned}",
        f"secret_pattern_hits={len(secret_hits)}",
        f"copyleft_dependency_hits={len(copyleft_hits)}",
        "excluded: .git, audit/compliance_scan.txt, audit/SHA256SUMS,",
        "bytecode caches. Scanner patterns are assembled at runtime",
        "so the scanner source carries no literal secret or copyleft",
        "dependency declaration.",
        "runtime_dependencies=none (Python standard library only)",
    ]
    if secret_hits:
        lines.append("secret_hit_files=" + ",".join(secret_hits))
    if copyleft_hits:
        lines.append("copyleft_hit_files=" + ",".join(copyleft_hits))
    (ROOT / "audit" / "compliance_scan.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if not secret_hits and not copyleft_hits else 1


if __name__ == "__main__":
    raise SystemExit(main())
