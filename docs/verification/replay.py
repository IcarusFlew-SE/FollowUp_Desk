"""What the app would send on a few dates, as counts and hashes: prints no customer data and sends nothing.
Save the output before a change to rules, identity, ledger or parsing, and compare after: a different hash must be explained.
Run from the followup-desk folder: venv\\Scripts\\python.exe docs/verification/replay.py "..\\client-data" """
import hashlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATES = ("2026-12-22", "2027-01-15", "2027-03-01", "2027-06-01", "2027-09-15")


def check(job):
    folder, pos, day = job
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "followup_desk", "--check", str(folder / "FOLLOW UP.xlsx"),
                        "--date", day, *(["--details", str(pos)] if pos else [])],
                       capture_output=True, text=True, encoding="utf-8")
    lines = [line for line in r.stdout.splitlines() if line.strip().startswith(("DUE", "MISSED", "PROBLEM"))]
    return f"{'with POS' if pos else 'no POS  '} {day} {len(lines):4} {hashlib.sha256(chr(10).join(lines).encode()).hexdigest()[:16]}"


if __name__ == "__main__":
    data = Path(sys.argv[1]).resolve()
    pos_file = next((p for p in data.iterdir() if p.name.upper() == "DB01.XLS"), None)
    with ThreadPoolExecutor(5) as pool:
        for text in pool.map(check, [(data, p, d) for p in ((None, pos_file) if pos_file else (None,)) for d in DATES]):
            print(text)
