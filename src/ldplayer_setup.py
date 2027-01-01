"""Gives an LDPlayer instance the settings the bot needs, so that the player doesn't have to: 1600x900 and ADB.
They live in vms/config/leidian<N>.config. LDPlayer writes that file when it closes, so it may only be changed while
the instance is closed. `ldconsole modify` is no help: it has no ADB setting."""
import json
import os
import shutil

WANTED = {"advancedSettings.resolution": {"width": 1600, "height": 900}, "advancedSettings.resolutionDpi": 240,
          "basicSettings.adbDebug": 1}


def config_path(ldplayer_dir, index):
    return os.path.join(ldplayer_dir, "vms", "config", f"leidian{index}.config")


def read(ldplayer_dir, index):
    """The instance's settings, None when they can't be read."""
    try:
        with open(config_path(ldplayer_dir, index), encoding="utf-8") as f:
            settings = json.load(f)
        return settings if isinstance(settings, dict) else None
    except (OSError, ValueError):
        return None


def is_ready(ldplayer_dir, index):
    settings = read(ldplayer_dir, index)
    return settings is not None and all(settings.get(k) == v for k, v in WANTED.items())


def prepare(ldplayer_dir, index):
    """Call only while the instance is closed. True when something was changed; the old file is kept as .rr2bak."""
    settings = read(ldplayer_dir, index)
    if settings is None or all(settings.get(k) == v for k, v in WANTED.items()):
        return False
    path = config_path(ldplayer_dir, index)
    try:
        shutil.copyfile(path, path + ".rr2bak")
        with open(path + ".rr2new", "w", encoding="utf-8") as f:
            json.dump({**settings, **WANTED}, f, indent=4, ensure_ascii=False)
        os.replace(path + ".rr2new", path)      # never a half-written file
    except OSError as e:
        print(f"[EMULATOR] Could not change LDPlayer's settings: {e}")
        return False
    return True
