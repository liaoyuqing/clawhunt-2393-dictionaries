r"""生成 docs/evidence/ 下的证据文件，并对输出做脱敏。

用法（在仓库根目录执行）：

    python scripts/evidence.py            # 跑四条命令，脱敏后写入 docs/evidence/
    python scripts/evidence.py --dry-run  # 只打印脱敏结果，不写文件

脱敏规则（复核者可对照复现）：
  1. 任意 Windows 绝对路径（如 C:\Users\...\python.exe、E:\AI接单\...\run-clean）→ <repo>
  2. pytest 头 platform win32 -- Python 3.11.9, pytest-8.4.2 ... -- <python.exe>
     → platform sanitized -- Python 3.11.9 / pytest 8.4.2（保留版本，删解释器路径与 OS 版本）
  3. metadata: {...} 整行（含 Platform / JAVA_HOME / 插件清单）→ metadata: sanitized
  4. plugins: ... 长清单 → plugins: sanitized
  5. rootdir: <abs> → rootdir: <repo>
保留：每个用例 PASSED 行、72 passed 与耗时、末尾的 # command 与 # exit_code。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"

COMMANDS = [
    ("pytest-run.txt", [sys.executable, "-m", "pytest", "-v"]),
    ("validate-run.txt", [sys.executable, "scripts/validate_dictionaries.py"]),
    ("build-check.txt", [sys.executable, "scripts/build_dictionaries.py", "--check"]),
    ("artifacts.txt", [sys.executable, "scripts/inspect_artifacts.py"]),
]

WIN_PATH = re.compile(r"[A-Za-z]:\\[^\s'\x22<>|]*")
POSIX_PATH = re.compile(r"/(?:home|Users|root|tmp)/[^\s'\x22<>|]*")
PLATFORM_LINE = re.compile(r"^platform .*?-- Python ([\d.]+), pytest-([\d.]+).*$")


def sanitize(text: str) -> str:
    out: list[str] = []
    for line in text.splitlines():
        if line.startswith("metadata: "):
            out.append("metadata: sanitized")
            continue
        if line.startswith("plugins: "):
            out.append("plugins: sanitized")
            continue
        m = PLATFORM_LINE.match(line)
        if m:
            out.append(f"platform sanitized -- Python {m.group(1)} / pytest {m.group(2)}")
            continue
        if line.startswith("rootdir: "):
            out.append("rootdir: <repo>")
            continue
        line = WIN_PATH.sub("<repo>", line)
        line = POSIX_PATH.sub("<repo>", line)
        out.append(line)
    return "\n".join(out)


def run_one(name: str, argv: list[str], dry_run: bool) -> int:
    proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    body = sanitize((proc.stdout or "") + (proc.stderr or ""))
    display = "python " + " ".join(argv[1:])
    content = (
        body.rstrip("\n")
        + "\n\n# command: " + display + "\n"
        + "# note: 输出已脱敏（绝对路径→<repo>；platform/metadata/plugins 行已简化）\n"
        + f"# exit_code: {proc.returncode}\n"
    )
    if dry_run:
        print(f"===== {name} =====")
        print(content[:600])
    else:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / name).write_text(content, encoding="utf-8", newline="\n")
        print(f"[WRITE] docs/evidence/{name}  exit_code={proc.returncode}")
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    dry_run = "--dry-run" in argv
    worst = 0
    for name, cmd in COMMANDS:
        worst = max(worst, run_one(name, cmd, dry_run))
    print("RESULT:", "PASS" if worst == 0 else "FAIL", f"(worst exit={worst})")
    return 0 if worst == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
