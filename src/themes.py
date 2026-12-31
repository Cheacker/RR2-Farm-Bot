"""The looks of the control panel: colors, fonts and edge shapes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    dark: bool
    fonts: tuple            # first installed one is used
    page: str
    card: str
    tiles: tuple            # stat tiles take these in turn
    field: str
    log: str
    text: str
    muted: str
    line: str               # card and field edges
    accent: str             # chosen buttons
    on_accent: str
    go: tuple               # Start button, left -> right
    on_go: str
    stop: tuple
    on_stop: str
    ok: str
    warn: str
    bad: str
    gold: str
    pearl: str
    shape: str = "round"    # round, chamfer (cut corners, double line), sketch (hand-drawn)
    card_radius: int = 14
    button_radius: int = 10
    line_width: float = 1
    shadow: str = ""        # "", soft, offset
    caps: bool = True       # section titles in capitals
    size: int = 0           # added to every font size
    glass: bool = False     # glowing page, see-through cards (glass.py)

    @property
    def inset(self):
        """Room the card's shadow takes inside its own box."""
        return {"": 0, "soft": 8, "offset": 4}[self.shadow]


THEMES = {t.name: t for t in (
    Theme(name="Royal", dark=True, fonts=("Palatino Linotype", "Georgia"),
          page="#170D12", card="#24141B", tiles=("#311C25",), field="#1B0F15", log="#1B0F15",
          text="#F7EBD3", muted="#C2A98F", line="#8C6B31", accent="#D9AC4B", on_accent="#24130A",
          go=("#EBC76A", "#BC8629"), on_go="#24130A", stop=("#B5304A", "#8C1F35"), on_stop="#FFF1DC",
          ok="#7FC08A", warn="#E3BC5C", bad="#F08A7E", gold="#EBC76A", pearl="#DDB9EC",
          shape="chamfer", card_radius=14, button_radius=9, line_width=1.2),
    Theme(name="Studio", dark=True, fonts=("Segoe UI Variable Display", "Segoe UI"),
          page="#0A0A0A", card="#151515", tiles=("#202020",), field="#242424", log="#0F0F0F",
          text="#FFFFFF", muted="#A0A0A0", line="#151515", accent="#FFE11A", on_accent="#0A0A0A",
          go=("#FFE11A", "#FFE11A"), on_go="#0A0A0A", stop=("#FF6A5E", "#FF6A5E"), on_stop="#0A0A0A",
          ok="#6EE7A0", warn="#FFE11A", bad="#FF7D72", gold="#FFE11A", pearl="#FFFFFF",
          card_radius=20, button_radius=999, line_width=0, glass=True),
    Theme(name="Aurora", dark=True, fonts=("Segoe UI Variable Display", "Segoe UI"),
          page="#0B0E20", card="#131831", tiles=("#1B2143",), field="#1B2143", log="#0E1226",
          text="#EFF2FF", muted="#9CA6D3", line="#2B3462", accent="#6C4DF2", on_accent="#FFFFFF",
          go=("#8344F5", "#2B78F0"), on_go="#FFFFFF", stop=("#D93A6C", "#A92E86"), on_stop="#FFFFFF",
          ok="#4FD6A5", warn="#F5C35B", bad="#FF7F9B", gold="#F7CF6B", pearl="#8FD8FF",
          card_radius=16, button_radius=10),
    Theme(name="Daylight", dark=False, fonts=("Segoe UI Variable Text", "Segoe UI"),
          page="#EDF1F6", card="#FFFFFF", tiles=("#FFFFFF",), field="#FFFFFF", log="#F7F9FC",
          text="#15202E", muted="#56667B", line="#D3DCE7", accent="#0F766E", on_accent="#FFFFFF",
          go=("#0F766E", "#0F766E"), on_go="#FFFFFF", stop=("#C23A3A", "#C23A3A"), on_stop="#FFFFFF",
          ok="#12805C", warn="#A15C00", bad="#C23A3A", gold="#94640A", pearl="#6B47B8",
          card_radius=14, button_radius=8, shadow="soft", caps=False),
    Theme(name="Sketchbook", dark=False, fonts=("Segoe Print", "Ink Free", "Comic Sans MS"),
          page="#FAF2E3", card="#FFFDF7", tiles=("#FFE0D3", "#FFF0BD", "#D6F0DB", "#D9E8FB", "#ECDDF8"),
          field="#FFFFFF", log="#FFFDF7", text="#3A3450", muted="#6C6480", line="#4A4363",
          accent="#FFC7B5", on_accent="#3A3450", go=("#A8E0B5", "#A8E0B5"), on_go="#2B3A33",
          stop=("#F7ABA8", "#F7ABA8"), on_stop="#4A2430", ok="#2F7D4C", warn="#96600F", bad="#B23A48",
          gold="#7A5200", pearl="#6A3F96", shape="sketch", card_radius=16, button_radius=14, line_width=1.6,
          shadow="offset", caps=False, size=-1),
)}
DEFAULT_THEME = "Daylight"
