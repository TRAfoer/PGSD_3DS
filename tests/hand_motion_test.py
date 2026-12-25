"""Exercise the generated hand and label motion against WB_Choise key times."""
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PROBE = r"""
#include <assert.h>
#include <math.h>
#include "hand_motion.h"

typedef void (*Track)(unsigned, unsigned, unsigned, float *, float *, float *);

static void check(Track track, unsigned mode, unsigned ms, unsigned side,
                  float dx, float dy, float opacity)
{
    float x, y, alpha;
    track(mode, ms, side, &x, &y, &alpha);
    assert(fabsf(x-dx) < .001f && fabsf(y-dy) < .001f && fabsf(alpha-opacity) < .001f);
}

int main(void)
{
    for (unsigned side=0; side<2; ++side) {
        check(hand_motion, 0, 0, side, 0, 400, 1);
        check(hand_motion, 0, 125, side, 0, 337.5f, 1);
        check(hand_text_motion, 0, 250, side, 0, 200, 1);
        check(hand_motion, 0, 501, side, 0, 0, 1);
        unsigned mode=1+side;
        check(hand_motion, mode, 75, side, 0, 250, 1);
        check(hand_motion, mode, 650, side, 0, 500, 1);
        check(hand_motion, mode, 150, !side, 0, 0, 1);
        check(hand_text_motion, mode, 75, side, 0, 0, .5f);
        check(hand_text_motion, mode, 150, side, 0, 0, 0);
        check(hand_text_motion, mode, 200, !side, 0, 0, 1);
        check(hand_motion, 3, 150, side, 0, 0, .5f);
        check(hand_text_motion, 3, 300, side, 0, 0, 0);
        check(hand_motion, 4+side, 125, side, 0, -30, 1);
        check(hand_text_motion, 4+side, 250, side, 0, -60, 1);
        check(hand_motion, 4+side, 250, !side, 0, 0, 1);
        /* The alcohol reroll keeps both hands visible. Only the left
         * caption wobbles while T2DArray_Choise_No plays on Hand_L. */
        check(hand_motion, 6, 250, side, 0, 0, 1);
        check(hand_text_motion, 6, 200, 1, 0, 0, 1);
    }
    check(hand_text_motion, 1, 375, 1, 330, -25, 1);
    check(hand_text_motion, 1, 650, 1, 660, -50, 1);
    check(hand_text_motion, 2, 325, 0, -270, -25, 1);
    check(hand_text_motion, 2, 450, 0, -540, -50, 1);
    check(hand_text_motion, 6, 0, 0, 0, 0, 1);
    check(hand_text_motion, 6, 100, 0, -5, 0, 1);
    check(hand_text_motion, 6, 200, 0, -10, 0, 1);
    check(hand_text_motion, 6, 300, 0, -2.5f, 0, 1);
    check(hand_text_motion, 6, 400, 0, 5, 0, 1);
    check(hand_text_motion, 6, 525, 0, 2.5f, 0, 1);
    check(hand_text_motion, 6, 650, 0, 0, 0, 1);
    check(hand_text_motion, 6, 1300, 0, 0, 0, 1);
}
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        header = Path(tmp) / "hand_motion.h"
        exe = Path(tmp) / "probe.exe"
        subprocess.run([sys.executable, "-B", "tools/hand_motion.py",
                        ".local/original-full", str(header)], cwd=ROOT, check=True)
        subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", tmp,
                        "-x", "c", "-", "-lm", "-o", str(exe)],
                       input=PROBE, text=True, check=True)
        subprocess.run([str(exe)], check=True)
    print("PASS: WB_Choise entrance, focus, both responses and exit")


if __name__ == "__main__":
    main()
