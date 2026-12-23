"""The whole test suite in parallel processes (~3-6 min instead of ~10). Exit code 0 = every test passed.
Run from the followup-desk folder: venv\\Scripts\\python.exe docs/verification/run_tests.py"""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
ENV = {**os.environ, "PYTHONUTF8": "1"}


def run(*args):
    return subprocess.run([*PYTEST, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=ENV)


def main() -> int:
    start, parts = time.time(), max(2, min(14, (os.cpu_count() or 4) - 2))
    collected = run("--collect-only")
    ids = [line for line in collected.stdout.splitlines() if "::" in line]
    if collected.returncode or not ids:
        print(collected.stdout, collected.stderr)
        return 1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        def part(k: int):
            listed = os.path.join(tmp, f"ids{k}.txt")
            with open(listed, "w", encoding="utf-8") as f:
                f.write("\n".join(ids[k::parts]))
            return run(f"--basetemp={os.path.join(tmp, f'part{k}')}", "@" + listed)
        with ThreadPoolExecutor(parts) as pool:
            results = list(pool.map(part, range(min(parts, len(ids)))))
    for r in results:
        if r.returncode:
            print(r.stdout[-6000:], r.stderr[-2000:])
        else:
            print(r.stdout.splitlines()[-1])
    failed = sum(bool(r.returncode) for r in results)
    print(f"{len(ids)} tests, {failed} part(s) with failures, {time.time() - start:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
