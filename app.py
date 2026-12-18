"""RR2 Farm Bot entry point. No arguments: the control panel.
`--supervisor ...` / `--bot ...`: run supervisor.py / bot.py (used by the packaged app)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))


def main():
    args = sys.argv[1:]
    for stream in (sys.stdout, sys.stderr):
        # The packaged exe ignores PYTHONUNBUFFERED: without this the panel gets the output in late 8 KB lumps
        if stream is not None:
            stream.reconfigure(line_buffering=True)
    if args[:1] == ["--supervisor"]:
        import supervisor
        supervisor.main(args[1:])
    elif args[:1] == ["--bot"]:
        import bot
        bot.main(args[1:])
    else:
        import gui
        gui.main()


if __name__ == "__main__":
    main()
