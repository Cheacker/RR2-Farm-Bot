"""Where the bot reads templates and writes its data: the repo root, or the app folder when packaged."""
import os
import shutil
import sys

FROZEN = getattr(sys, "frozen", False)
ROOT = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(ROOT, "logs")
TEMPLATE_DIR = os.path.join(ROOT, "En_Templates")
# Per user, not per folder: a copy of the app elsewhere must still see a bot that is already running.
LOCK_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "RR2FarmBot")
EXIT_DONE = 10      # bot exit code: it reached its goal, the supervisor must not restart it


def find_tesseract():
    """The bundled copy (packaged app) first, then the default install, then PATH."""
    for path in (os.path.join(ROOT, "tesseract", "tesseract.exe"),
                 r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                 r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        if os.path.exists(path):
            return path
    return shutil.which("tesseract")


def python_command(module, args):
    """Command line that runs supervisor.py / bot.py: `python -u <script>` from source,
    `RR2Bot.exe --<module>` when packaged (the app dispatches on that flag)."""
    if FROZEN:
        return [sys.executable, f"--{module}", *args]
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        # pythonw has no console: every adb call the bot makes would flash a new window
        exe = os.path.join(os.path.dirname(exe), "python.exe")
    script = {"supervisor": os.path.join(ROOT, "supervisor.py"),
              "bot": os.path.join(ROOT, "src", "bot.py")}[module]
    return [exe, "-u", script, *args]
