"""Check original character playback and pause through actual Old 3DS rendering."""
import json
from PIL import Image

from azahar import BUILD, run_scenario, require
from full_match import INPUTS, check


def main():
    idle = [45, 55, 65, 75]
    cheers = [262, 280, 295, 310]
    paused = [530, 550, 570, 590, 610]
    endings = [1160, 1180]
    folder = run_scenario(BUILD / "checks/PGSD_Test.3dsx", idle + cheers + paused + endings, INPUTS)
    check(folder)

    def character(tick):
        # Exclude the counters, changing cup labels and pause caption.
        with Image.open(folder / f"frame_{tick:05d}_top.png") as im:
            return im.crop((140, 2, 250, 110)).tobytes()

    require(len({character(t) for t in idle}) > 1, "Idle sprite frames did not advance")
    require(len({character(t) for t in cheers}) > 1, "Cheers sprite frames did not advance")
    require(len({character(t) for t in paused}) == 1, "Paused character animation changed")
    require(all(character(t) not in {character(i) for i in idle} for t in endings),
            "End reaction did not replace idle")
    (folder / "original-report.json").write_text(json.dumps({
        "idle_animated": True, "cheers_animated": True, "pause_frozen": True,
        "end_reaction": True, "render_size": [120, 108]}, indent=2)+"\n", encoding="utf8")
    print("PASS: original idle, cheers, frozen pause and end reaction in rendered frames")


if __name__ == "__main__":
    main()
