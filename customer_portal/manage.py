#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys
from pathlib import Path


def _venv_python() -> Path:
    return Path(__file__).resolve().parent / "venv" / "Scripts" / "python.exe"


def _relaunch_with_venv() -> None:
    """If this file was started with system Python, switch to the portal venv."""
    venv_python = _venv_python()
    if not venv_python.exists():
        return
    try:
        if Path(sys.executable).resolve() == venv_python.resolve():
            return
    except OSError:
        return
    os.execv(str(venv_python), [str(venv_python), *sys.argv])


def main():
    """Run administrative tasks."""
    _relaunch_with_venv()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "customer_portal.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        venv_python = _venv_python()
        hint = (
            "Couldn't import Django. Create the portal venv and install packages:\n"
            f"  {sys.executable} -m venv venv\n"
            f"  {venv_python} -m pip install -r requirements.txt\n"
            f"Then run: {venv_python} manage.py runserver 127.0.0.1:8000"
        )
        raise ImportError(hint) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
