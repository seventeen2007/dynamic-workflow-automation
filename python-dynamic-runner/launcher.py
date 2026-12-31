#!/usr/bin/env python3
"""Peluncur lintas platform: menyiapkan lingkungan Python lalu menjalankan demo."""
from pathlib import Path
import os
import subprocess
import sys
import venv

BASE = Path(__file__).resolve().parent

def main():
    if sys.version_info < (3, 10):
        print("Diperlukan Python 3.10 atau lebih baru.")
        return 1
    env = BASE / ".venv"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        if not python.exists():
            try:
                import openpyxl  # noqa: F401
                python = Path(sys.executable)
            except ImportError:
                print("Menyiapkan lingkungan Python untuk pertama kali (perlu internet)...")
                venv.EnvBuilder(with_pip=True).create(env)
        subprocess.run([str(python), "-c", "import openpyxl"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if python != Path(sys.executable) else None
    except subprocess.CalledProcessError:
        pass
    except OSError as e:
        print("Gagal menyiapkan Python:", e)
        return 1
    try:
        check = subprocess.run([str(python), "-c", "import openpyxl"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if check.returncode:
            subprocess.run([str(python), "-m", "pip", "install", "-r", str(BASE / "requirements.txt")], check=True)
        args = sys.argv[1:] or ["--all", "--dry-run"]
        return subprocess.run([str(python), str(BASE / "runner.py"), *args], cwd=BASE).returncode
    except (OSError, subprocess.CalledProcessError) as e:
        print("Gagal menjalankan program:", e)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
