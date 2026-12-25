"""Run the top-screen outline material model without a 3DS or game assets."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
with TemporaryDirectory(prefix="pgsd-glow-") as temp:
    for module in ("original_glow", "original_search"):
        exe = Path(temp) / (module + ".exe")
        subprocess.run([
            "gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Isource",
            f"source/{module}.c", f"tests/{module}_test.c", "-lm", "-o", str(exe),
        ], cwd=ROOT, check=True)
        subprocess.run([str(exe)], cwd=ROOT, check=True)
