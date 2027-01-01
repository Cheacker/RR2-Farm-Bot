"""Looks for a newer release on GitHub, reads what is new in it, and shows a Windows notification about it."""
import json
import os
import re
import sys
import threading
import urllib.request
from dataclasses import dataclass
from xml.sax.saxutils import escape

from paths import FROZEN, ROOT

REPO = "Cheacker/RR2-Farm-Bot"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
CHANGELOG = f"https://raw.githubusercontent.com/{REPO}/{{tag}}/CHANGELOG.md"
RELEASES = f"https://github.com/{REPO}/releases"
APP_ID = "RR2FarmBot.Updates"                   # Windows keeps the first icon it saw for an id: a new icon needs a new id
PACKED = getattr(sys, "_MEIPASS", ROOT)         # where build.ps1 puts pyproject.toml and the icon
CHECK_EVERY, RETRY_AFTER = 6 * 3600, 30 * 60
# the installer leaves its uninstaller next to the exe: that is how an installed copy is told from an unzipped one
INSTALLED = os.path.exists(os.path.join(ROOT, "unins000.exe"))

_shown = []             # a notification that Python throws away can't be clicked


@dataclass(frozen=True)
class Update:
    version: str
    notes: tuple        # (version, [what is new, ...]) of every release the user doesn't have yet, newest first
    url: str            # the download that fits this copy


def current_version():
    """From pyproject.toml, the only place the version is written. build.ps1 packs it into the app."""
    try:
        with open(os.path.join(PACKED, "pyproject.toml"), encoding="utf-8") as f:
            return re.search(r'(?m)^version = "(.+?)"', f.read()).group(1)
    except (OSError, AttributeError):
        return ""


def number(version):
    """"v0.10.1" -> (0, 10, 1), so that 0.10 comes after 0.9."""
    return tuple(int(n) for n in re.findall(r"\d+", version))


def read_notes(changelog, have, latest):
    """The CHANGELOG.md sections after version `have`, up to `latest`."""
    notes = []
    for section in re.split(r"(?m)^## ", changelog)[1:]:
        version, _, body = section.partition("\n")
        version = version.strip()
        if not number(have) < number(version) <= number(latest):
            continue
        items = [" ".join(item.split()) for item in re.split(r"(?m)^- ", body)[1:]]
        notes.append((version, items))
    return tuple(notes)


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "RR2-Farm-Bot"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        return answer.read().decode("utf-8")


def find_update():
    """The newest release if it is newer than this copy, else None. Raises OSError / ValueError when GitHub can't be read."""
    have = current_version()
    tag = json.loads(_get(LATEST)).get("tag_name", "")
    if not have or number(tag) <= number(have):
        return None
    version = tag.lstrip("v")
    try:
        notes = read_notes(_get(CHANGELOG.format(tag=tag)), have, version)
    except OSError:
        notes = ()      # the news is that there is a new version
    name = "RR2Bot-Setup.exe" if INSTALLED else "RR2Bot-windows.zip"
    url = f"{RELEASES}/download/{tag}/{name}" if FROZEN else f"{RELEASES}/tag/{tag}"
    return Update(version, notes, url)


def watch(found):
    """Checks now and every few hours in the background; calls found(update) from that thread."""
    def loop():
        pause = threading.Event()
        while True:
            try:
                update = find_update()
                if update:
                    found(update)
                wait = CHECK_EVERY
            except (OSError, ValueError):       # offline, or GitHub is busy
                wait = RETRY_AFTER
            pause.wait(wait)
    threading.Thread(target=loop, daemon=True).start()


def notify(title, text, clicked):
    """A Windows notification, which also stays in the notification center. Calls clicked() from another thread when the
    user clicks it while the app is open. (The balloon of a tray icon needs no package, but Windows 11 doesn't show it.)"""
    try:
        import winreg

        from winrt.windows.data.xml.dom import XmlDocument
        from winrt.windows.ui.notifications import ToastNotification, ToastNotificationManager

        # Windows shows this name and picture above the notification
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "RR2 Farm Bot")
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, os.path.join(PACKED, "docs", "icon.png"))
        content = XmlDocument()
        content.load_xml(f'<toast><visual><binding template="ToastGeneric"><text>{escape(title)}</text>'
                         f'<text>{escape(text)}</text></binding></visual></toast>')
        toast = ToastNotification(content)
        toast.add_activated(lambda *_: clicked())
        ToastNotificationManager.create_toast_notifier_with_id(APP_ID).show(toast)
        _shown.append(toast)
    except (ImportError, OSError):
        pass            # the panel tells it too
