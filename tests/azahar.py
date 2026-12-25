"""Run a 3DS regression locally (Old 3DS by default) using Azahar's Windows libretro core.

python -B tests/azahar.py --rounds --app build/checks/PGSD_Test.3dsx
python -B tests/azahar.py --shots 30,125,220 --press 90:A --tap 190:160:120

The first visible LCD is tick 0. Ticks count retro_run calls, including repeated
frames. Inputs are held for 8 ticks unless followed by a duration, e.g. 90:A:12.
Each invocation has a private emulated SD and a new output folder in build/checks.
"""
import argparse
import ctypes as ct
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ("build/full" if os.environ.get("PGSD_FULL") == "1" else
                "build/custom" if os.environ.get("PGSD_CUSTOM") == "1" else "build")
CORE = Path(os.getenv("CTR_SDK_ROOT", "C:/devkitPro/3ds")) / "azahar/azahar_libretro.dll"
PROFILE_DIR = Path("Azahar/sdmc/3ds/PGSD_3DS")
SAVE_NAMES = ("pgsd0.sav", "pgsd1.sav")
BUTTONS = "B Y SELECT START UP DOWN LEFT RIGHT A X L R ZL ZR UNUSED14 UNUSED15 PADLEFT PADRIGHT PADUP PADDOWN CLEFT CRIGHT CUP CDOWN".split()
BLACK_LCD = hashlib.sha256(bytes(320 * 240 * 3)).hexdigest()
OPTIONS = {b"citra_is_new_3ds": b"Old 3DS", b"citra_graphics_api": b"OpenGL",
           b"citra_factor_3d": b"0", b"citra_use_disk_shader_cache": b"disabled",
           b"citra_use_hw_shader_cache": b"disabled"}
FAULT = re.compile(rb"unmapped(?:access| read| write)|HW\.Memory <(?:Error|Critical)>|"
                   rb"data abort|prefetch abort|undefined instruction", re.I)
Ptr, Text, Uint, Int, Flag = ct.c_void_p, ct.c_char_p, ct.c_uint, ct.c_int, ct.c_bool
Size, Short = ct.c_size_t, ct.c_int16


class Game(ct.Structure):
    _fields_ = [("path", Text), ("data", Ptr), ("size", Size), ("meta", Text)]


class Renderer(ct.Structure):
    _fields_ = [("api", Uint), ("reset", Ptr), ("get_framebuffer", Ptr), ("get_proc", Ptr),
                ("depth", Flag), ("stencil", Flag), ("bottom_left", Flag), ("major", Uint),
                ("minor", Uint), ("cache", Flag), ("destroy", Ptr), ("debug", Flag)]


def fn(lib, name, ret, *args):
    call = getattr(lib, name)
    call.restype, call.argtypes = ret, args
    return call


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run_scenario(app, shots, inputs, import_save=None):
    """Run a scripted guest in its own process and return its unique output folder."""
    args = [sys.executable, "-B", str(Path(__file__).resolve()), "--app", str(app),
            "--shots", ",".join(map(str, shots)), "--expect-exit", "--expect-change", "--expect-black-bottom"]
    if import_save:
        args.extend(["--import-save", str(import_save)])
    for spec in inputs:
        args.extend(["--tap" if spec.split(":")[1].isdigit() else "--press", spec])
    run = subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE, text=True, timeout=210)
    print(run.stdout, end="", flush=True)
    run.check_returncode()
    # Other scenarios can be running concurrently. Never pick a folder by time.
    return Path(next(line.removeprefix("Run folder ") for line in run.stdout.splitlines()
                     if line.startswith("Run folder ")))


def round_scenario(args):
    """Complete two deals with buttons and confirm a dormant touch screen."""
    args.shots = "15,65,165,200,290,380,490,540"
    args.press = ["25:A", "80:X", "105:A", "125:RIGHT", "145:Y", "185:A", "315:A", "335:A",
                  "360:LEFT", "400:A", "520:START", "555:X"]
    # This would spend a coin if the old lower-screen hit targets were active.
    args.tap = ["50:160:218"]
    args.expect_exit = args.expect_change = args.expect_black_bottom = True


def soak_scenario(args):
    """Play 100 deals alternating right and left selections."""
    args.shots = "15,65,150,6200,12195,19195"
    args.press, args.tap = ["25:A"], []
    for i in range(100):
        t = 80 + 192 * i
        direction = "LEFT" if i % 2 else "RIGHT"
        args.press += [f"{t}:A", f"{t+24}:{direction}", f"{t+48}:Y", f"{t+72}:A", f"{t+168}:A"]
    args.press += ["19300:START", "19330:X"]
    args.expect_exit = args.expect_change = args.expect_audio = args.expect_black_bottom = True


def check_soak(events, audio_seconds):
    actions = [e.split("action=")[1].split()[0] for e in events if e.startswith("PGSD phase=")]
    expected = ["init"] + ["accept", "move", "peek", "lock", "settle", "again"] * 100
    require(["again" if a in ("next", "restart") else a for a in actions] == expected,
            "100-deal action sequence did not match")
    samples = [tuple(map(int, re.findall(r"\d+", e))) for e in events if e.startswith("PGSD stats ")]
    require(samples and samples[-1][0] >= 300000, "Run the soak test on PGSD_Test.3dsx for 5 minutes")
    ms, frames, slow, linear, vram = samples[-1]
    require(linear >= 2*1024*1024 and all(s[3:] == (linear, vram) for s in samples),
            f"Check sampled free memory {samples}")
    require(set(range(1, 301)) <= audio_seconds, "Missing audio in one or more full seconds")
    print(f"100 deals, {actions.count('restart')} restarts. At {ms} ms: {frames} frames, "
          f"{slow} intervals over 1/30 s. Free bytes: linear {linear}, VRAM {vram}.")


def check_rounds(events, shots):
    observed = []
    for event in events:
        m = re.match(r"PGSD phase=(\w+) round=(\d+) action=(\w+)", event)
        if m:
            observed.append((m[1], int(m[2]), m[3]))
    expected = [
        ("group", 1, "init"), ("group", 1, "reroll"), ("pick", 1, "accept"),
        ("pick", 1, "move"), ("pick", 1, "peek"), ("reveal", 1, "lock"),
        ("result", 1, "settle"), ("group", 2, "next"), ("pick", 2, "accept"),
        ("pick", 2, "move"), ("reveal", 2, "lock"), ("result", 2, "settle"),
    ]
    # Two maximum scores can finish the match on deal 2.
    if observed and observed[-1] == ("over", 2, "settle"):
        expected[-1] = observed[-1]
    require(observed == expected, f"Unexpected phase transitions {observed}")
    pause = [event for event in events if event.startswith(("PGSD pause=", "PGSD exit"))]
    require(len(pause) >= 2 and pause[0].startswith("PGSD pause=1") and
            pause[-1].startswith("PGSD exit"), f"Missing pause or exit {pause}")
    require(len({pair["top"] for t, pair in shots.items() if t > 25}) >= 2, "Frozen top LCD")


class Display:
    """An invisible SDL context with a native-resolution libretro framebuffer."""

    def __init__(self):
        path = Path(importlib.util.find_spec("pygame").origin).with_name("SDL2.dll")
        self.sdl = sdl = ct.CDLL(str(path))
        err = fn(sdl, "SDL_GetError", Text)
        require(fn(sdl, "SDL_Init", Int, Uint)(32) == 0, err())
        attribute = fn(sdl, "SDL_GL_SetAttribute", Int, Int, Int)
        for key, value in [(17, 4), (18, 6), (21, 1), (5, 1)]:
            require(attribute(key, value) == 0, err())
        window = fn(sdl, "SDL_CreateWindow", Ptr, Text, Int, Int, Int, Int, Uint)
        self.window = window(b"PGSD regression", 0, 0, 400, 480, 0x02 | 0x08)
        require(self.window, err())
        self.context = fn(sdl, "SDL_GL_CreateContext", Ptr, Ptr)(self.window)
        require(self.context, err())
        self.proc = fn(sdl, "SDL_GL_GetProcAddress", Ptr, Text)

        def gl(name, ret, *types):
            addr = self.proc(("gl" + name).encode())
            require(addr, "Missing OpenGL call " + name)
            return ct.CFUNCTYPE(ret, *types)(addr)

        self.version = gl("GetString", Text, Uint)(0x1F02).decode()
        self.bind = gl("BindFramebuffer", None, Uint, Uint)
        self.read = gl("ReadPixels", None, Int, Int, Int, Int, Uint, Uint, Ptr)
        self.storage = ct.create_string_buffer(400 * 480 * 4)
        framebuffer, texture = Uint(), Uint()
        gl("GenFramebuffers", None, Int, Ptr)(1, ct.byref(framebuffer))
        gl("GenTextures", None, Int, Ptr)(1, ct.byref(texture))
        self.fb = framebuffer.value
        self.bind(0x8D40, self.fb)
        bind = gl("BindTexture", None, Uint, Uint)
        bind(0x0DE1, texture)
        image = gl("TexImage2D", None, Uint, Int, Int, Int, Int, Int, Uint, Uint, Ptr)
        image(0x0DE1, 0, 0x8058, 400, 480, 0, 0x1908, 0x1401, None)
        attach = gl("FramebufferTexture2D", None, Uint, Uint, Uint, Uint, Int)
        attach(0x8D40, 0x8CE0, 0x0DE1, texture, 0)
        require(gl("CheckFramebufferStatus", Uint, Uint)(0x8D40) == 0x8CD5, "Incomplete FBO")
        bind(0x0DE1, 0)
        self.bind(0x8D40, 0)

    def pixels(self):
        self.bind(0x8D40, self.fb)
        self.read(0, 0, 400, 480, 0x1908, 0x1401, self.storage)
        self.bind(0x8D40, 0)
        return Image.frombytes("RGB", (400, 480), self.storage.raw, "raw", "RGBX", 0, -1)

    def close(self):
        fn(self.sdl, "SDL_GL_DeleteContext", None, Ptr)(self.context)
        fn(self.sdl, "SDL_DestroyWindow", None, Ptr)(self.window)
        fn(self.sdl, "SDL_Quit", None)()


class Run:
    def __init__(self, folder, args):
        self.folder, self.args = folder, args
        self.base = folder.as_posix().encode()
        self.log = (folder / "azahar.log").open("wb", buffering=0)
        self.options, self.messages, self.faults, self.shots = {}, [], [], {}
        self.options_dirty = False
        self.tick, self.first, self.stop = 0, None, False
        self.audible, self.polls, self.mask, self.pointer = 0, 0, 0, None
        self.audio_seconds = set()
        self.recording = bytearray()
        self.audio_offsets = []
        self.gl = Display()
        self.core = ct.CDLL(str(CORE))
        self.reset = None
        callback = ct.CFUNCTYPE
        self.framebuffer = callback(Size)(lambda: self.gl.fb)
        self.get_proc = callback(Ptr, Text)(self.gl.proc)
        self.logger = callback(None, Int, Text, Ptr)(self.log_line)
        self.callbacks = {
            "environment": callback(Flag, Uint, Ptr)(self.environment),
            "input_poll": callback(None)(lambda: None),
            "input_state": callback(Short, Uint, Uint, Uint, Uint)(self.input),
            "audio_sample": callback(None, Short, Short)(lambda l, r: None),
            "audio_sample_batch": callback(Size, Ptr, Size)(self.audio),
            "video_refresh": callback(None, Ptr, Uint, Uint, Size)(self.video),
        }
        for name, handler in self.callbacks.items():
            fn(self.core, "retro_set_" + name, None, Ptr)(handler)

    def log_line(self, level, fmt, arg):
        if not fmt:
            return
        line = ct.string_at(arg) if arg and fmt.startswith(b"%s") else fmt
        self.log.write(str(self.tick).encode() + b" " + line.rstrip() + b"\n")
        if FAULT.search(line):
            self.faults.append(line.decode(errors="replace"))

    def environment(self, key, data):
        command = key & 0xFFFF
        if command == 3:  # Can duplicate the previous video frame.
            ct.cast(data, ct.POINTER(Flag))[0] = True
        elif command == 6:
            self.messages.append(ct.cast(data, ct.POINTER(Text))[0].decode(errors="replace"))
        elif command == 7:
            self.stop = True
        elif command in (9, 30, 31):  # system, assets and saves
            ct.cast(data, ct.POINTER(Text))[0] = self.base
        elif command == 14:
            render = ct.cast(data, ct.POINTER(Renderer)).contents
            if render.api not in (1, 3):
                return False
            self.reset = ct.CFUNCTYPE(None)(render.reset)
            render.get_framebuffer = ct.cast(self.framebuffer, Ptr)
            render.get_proc = ct.cast(self.get_proc, Ptr)
        elif command == 15:
            pair = ct.cast(data, ct.POINTER(Text))
            name = pair[0]
            pair[1] = OPTIONS.get(name)
            if name not in OPTIONS:
                return False
            self.options[name.decode()] = pair[1].decode()
        elif command == 17:
            ct.cast(data, ct.POINTER(Flag))[0] = self.options_dirty
            self.options_dirty = False
        elif command == 27:
            ct.cast(data, ct.POINTER(Ptr))[0] = ct.cast(self.logger, Ptr)
        else:
            return command in (10, 11, 16, 18, 32, 35, 37)
        return True

    def input(self, port, device, index, key):
        if port:
            return 0
        if device == 5 and index in (0,1) and key in (0,1):
            axis = 16 + index*4 + key*2
            return 32767 * (((self.mask >> (axis+1))&1) - ((self.mask >> axis)&1))
        if index:
            return 0
        if device == 1:
            self.polls += 1
            if key == 256:
                return self.mask & 0xffff
            return int(key < 16 and (self.mask >> key) & 1)
        if device == 6 and self.pointer and key < 4:
            x, y = self.pointer
            offset = x / 2 - 180 if getattr(self.args, "stereo", None) is not None else x - 160
            return (round(offset * 32767 / 200), round(y * 32767 / 240), 1, 1)[key]
        return 0

    def audio(self, data, count):
        if self.args.capture_pcm and count and self.first is not None:
            self.audio_offsets.append((self.tick - self.first, len(self.recording)//4))
            self.recording.extend(ct.string_at(data, count * 4))
        if count and any(ct.string_at(data, count * 4)):
            self.audible += count
            if self.first is not None:
                self.audio_seconds.add((self.tick - self.first) // 60)
        return count

    def video(self, data, width, height, pitch):
        if data:
            require((width, height) == (400, 480), f"Unexpected frame {width}x{height}")
        if self.first is None:
            if not data or self.gl.pixels().convert("L").getextrema()[1] < 32:
                return
            self.first = self.tick
        frame = self.tick - self.first
        if frame not in self.args.shots or frame in self.shots:
            return
        image = self.gl.pixels()
        prefix = self.folder / f"frame_{frame:05d}"
        image.save(prefix.with_suffix(".png"))
        self.shots[frame] = {}
        boxes = [("top", (0, 0, 400, 240)), ("bottom", (40, 240, 360, 480))]
        if getattr(self.args, "stereo", None) is not None:
            # Native libretro layout packs two half-width views into the usual LCD pair.
            boxes = [("top", (0, 0, 200, 240)), ("bottom", (20, 240, 180, 480)),
                     ("right", (200, 0, 400, 240)), ("bottom_right", (220, 240, 380, 480))]
        for name, box in boxes:
            lcd = image.crop(box)
            lcd.save(f"{prefix}_{name}.png")
            self.shots[frame][name] = hashlib.sha256(lcd.tobytes()).hexdigest()
        print(f"Captured LCDs at {frame}", flush=True)

    def execute(self):
        core = self.core
        game = Game(self.args.app.as_posix().encode(), None, 0, None)
        fn(core, "retro_init", None)()
        require(fn(core, "retro_load_game", Flag, Ptr)(ct.byref(game)), "Load failed")
        model = OPTIONS[b"citra_is_new_3ds"].decode()
        require(self.options.get("citra_is_new_3ds") == model and self.reset,
                f"Core did not select {model} and hardware rendering")
        self.reset()
        run = fn(core, "retro_run", None)
        limit = max([*self.args.shots, *(end for _, end, _, _ in self.args.events)])
        for self.tick in range(1800 + limit + 360):
            frame = self.tick - self.first if self.first is not None else -1
            if frame in self.args.slider:
                OPTIONS[b"citra_factor_3d"] = self.args.slider[frame]
                self.options_dirty = True
            self.mask, self.pointer = 0, None
            for start, end, mask, pos in self.args.events:
                if start <= frame < end:
                    self.mask |= mask
                    if pos:
                        self.pointer = pos
            run()
            if self.stop or self.messages or self.faults or self.first is None and self.tick >= 1800:
                break
            if frame >= limit + (350 if self.args.expect_exit else 0):
                break
        fn(core, "retro_unload_game", None)()
        fn(core, "retro_deinit", None)()
        self.log.close()
        if self.args.capture_pcm:
            (self.folder/'mix.pcm').write_bytes(self.recording)
            (self.folder/'mix.json').write_text(json.dumps(self.audio_offsets))
        self.gl.close()
        with self.args.app.open("rb") as inp:
            digest = hashlib.file_digest(inp, "sha256").hexdigest()
        text = (self.folder / "azahar.log").read_text(encoding="utf-8", errors="replace")
        exited = bool(re.search(r"Process \d+ exiting", text))
        events = re.findall(r"\bPGSD [^\n]+", text)
        report = dict(app=self.args.app.name, sha256=digest, gl=self.gl.version, settings=self.options,
                      first_visible=self.first, run_calls=self.tick + 1, input_queries=self.polls,
                      inputs=self.args.events, frames=self.shots, audible_batch_samples=self.audible,
                      audible_seconds=sorted(self.audio_seconds),
                      memory_faults=len(self.faults), first_fault=self.faults[:1], exited=exited,
                      shutdown=self.stop, messages=self.messages, events=events)
        (self.folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
        require(not self.faults, self.faults[:1])
        require(self.polls and set(self.shots) == set(self.args.shots), "Missing inputs or captures")
        # This Azahar build reports code 16 after homebrew requests process exit.
        require(all(exited and "(16)" in msg for msg in self.messages), self.messages)
        if self.args.expect_exit:
            require(exited and (self.messages or self.stop), "Guest exit missing")
        if self.args.expect_change:
            require(len({tuple(pair.values()) for pair in self.shots.values()}) > 1, "LCDs never changed")
        if self.args.expect_black_bottom:
            blank = hashlib.sha256(bytes(160 * 240 * 3)).hexdigest() if self.args.stereo is not None else BLACK_LCD
            active = [t for t, pair in self.shots.items() if pair["bottom"] != blank]
            require(not active, f"Unexpected content on bottom LCD at ticks {active}")
        if self.args.expect_audio:
            require(self.audible > 0, "No nonzero audio samples")
        if self.args.no_dsp:
            require(self.audible == 0, "Expected silence with no DSP available")
        if self.args.rounds:
            check_rounds(events, self.shots)
        if self.args.soak:
            check_soak(events, self.audio_seconds)
        print(f"PASS. {self.tick + 1} ticks, {len(self.shots)} captures, guest exit {exited}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=BUILD / "PGSD_3DS.3dsx")
    parser.add_argument("--new-3ds", action="store_true", help="Use New 3DS with the right analog mapped to C-Stick")
    parser.add_argument("--rounds", action="store_true", help="Exercise and verify both rounds on the test build")
    parser.add_argument("--soak", action="store_true", help="Run 100 deals on the test build with DSP")
    parser.add_argument("--shots", metavar="TICK,TICK,...")
    parser.add_argument("--press", action="append", default=[], metavar="TICK:KEY[:HOLD]")
    parser.add_argument("--tap", action="append", default=[], metavar="TICK:X:Y[:HOLD]")
    parser.add_argument("--import-save", type=Path, metavar="DIR",
                        help="Seed this private SD from DIR/pgsd0.sav and/or DIR/pgsd1.sav")
    parser.add_argument("--import-settings", type=Path, metavar="DIR", help="Copy confirmed preferences into a private emulator profile")
    parser.add_argument("--import-story", type=Path, metavar="DIR",
                        help="Seed this private SD from DIR/story[01].sav or DIR/challenge[01].sav")
    parser.add_argument("--assets", type=Path, default=os.getenv("PGSD_ASSET_DIR"),
                        help="Expose a converted full asset tree on the private emulated SD")
    parser.add_argument("--expect-exit", action="store_true")
    parser.add_argument("--expect-change", action="store_true")
    parser.add_argument("--expect-black-bottom", action="store_true", help="Require every bottom LCD capture to be black")
    parser.add_argument("--expect-audio", action="store_true")
    parser.add_argument("--capture-pcm", action="store_true")
    parser.add_argument("--no-dsp", action="store_true", help="Omit the emulated DSP marker")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--stereo", type=int, metavar="PERCENT", help="Capture both eyes with the 3D slider at 0..100")
    parser.add_argument("--slider", action="append", default=[], metavar="TICK:PERCENT")
    args = parser.parse_args()
    if args.new_3ds:
        OPTIONS.update({b"citra_is_new_3ds": b"New 3DS", b"citra_analog_function": b"c_stick"})
    if args.slider and args.stereo is None:
        parser.error("--slider requires --stereo")
    args.slider = {int(t): v.encode() for t, v in (spec.split(":") for spec in args.slider)}
    if args.stereo is not None:
        if any(v not in range(0, 101, 10) for v in [args.stereo, *map(int, args.slider.values())]):
            parser.error("3D slider must be in 10% steps from 0 to 100")
        OPTIONS.update({b"citra_render_3d": b"side-by-side",
                        b"citra_factor_3d": str(args.stereo).encode()})
    args.app = args.app.resolve(strict=True)
    assets = args.assets.resolve(strict=True) if args.assets else None
    saves = []
    if args.import_save:
        source = args.import_save.resolve(strict=True)
        saves = [source / name for name in SAVE_NAMES if (source / name).is_file()]
        if not saves:
            parser.error(f"no PGSD saves in {source}")
    if args.import_settings:
        source = args.import_settings.resolve(strict=True)
        slots = [source / name for name in ("settings0.bin", "settings1.bin") if (source / name).is_file()]
        if not slots or any(path.is_symlink() or path.stat().st_size != 52 for path in slots):
            parser.error("expected regular 52-byte settings files")
        saves.extend(slots)
    if args.import_story:
        source = args.import_story.resolve(strict=True)
        names = ("story0.sav", "story1.sav", "challenge0.sav", "challenge1.sav")
        checkpoints = [source / name for name in names if (source / name).is_file()]
        if not checkpoints:
            parser.error(f"no story checkpoints in {source}")
        for path in checkpoints:
            if path.is_symlink() or path.stat().st_size not in (64, 72, 88, 96):
                parser.error(f"expected a regular V1–V4 story checkpoint at {path}")
        saves.extend(checkpoints)
    if args.soak:
        if args.rounds or args.shots or args.press or args.tap or args.no_dsp:
            parser.error("--soak defines its own inputs, captures and audio")
        soak_scenario(args)
    if args.rounds:
        if args.shots or args.press or args.tap:
            parser.error("--rounds defines its own inputs and captures")
        round_scenario(args)
    if args.tap:
        # Drive the libretro pointer directly, independent of mouse settings.
        OPTIONS.update({b"citra_enable_touch_touchscreen": b"enabled",
                        b"citra_enable_mouse_touchscreen": b"disabled"})
    args.shots = [int(t) for t in (args.shots or "30,120,240").split(",")]
    require(min(args.shots) >= 0, "Shots must be nonnegative")
    args.events = []
    for spec in args.press:
        start, key, *length = spec.split(":")
        t = int(start)
        args.events.append((t, t + int(length[0] if length else 8), 1 << BUTTONS.index(key.upper()), None))
    for spec in args.tap:
        t, x, y, *length = map(int, spec.split(":"))
        require(0 <= x < 320 and 0 <= y < 240, "Tap outside lower screen")
        args.events.append((t, t + (length[0] if length else 8), 0, (x, y)))
    require(all(0 < t < end for t, end, _, _ in args.events), "Input must start after tick 0")
    base = BUILD / "checks"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="azahar_", dir=base))
    print("Run folder", folder, flush=True)
    os.chdir(folder)
    for var in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "HOME", "USERPROFILE"):
        os.environ[var] = str(folder)
    os.environ["__GL_SHADER_DISK_CACHE"] = "0"
    card = folder / "Azahar/sdmc/3ds"
    card.mkdir(parents=True)
    if assets:
        profile = folder / PROFILE_DIR
        profile.mkdir(exist_ok=True)
        link = profile / "assets"
        # A local directory junction avoids recopying the full art/audio tree
        # into each isolated regression SD. The game opens these files read-only.
        junction_env=dict(os.environ,PGSD_LINK_PATH=str(link),PGSD_LINK_TARGET=str(assets))
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "New-Item -ItemType Junction -Path $env:PGSD_LINK_PATH -Target $env:PGSD_LINK_TARGET | Out-Null"],
                       env=junction_env,check=True,stdout=subprocess.DEVNULL)
    if saves:
        profile = folder / PROFILE_DIR
        profile.mkdir(exist_ok=True)
        for save in saves:
            shutil.copyfile(save, profile / save.name)
    if not args.no_dsp:
        (card / "dspfirm.cdc").touch()  # Emulator-only HLE marker.

    def abort(error):
        traceback.print_exception(error, file=sys.stderr)
        sys.stderr.flush()
        os._exit(1)  # Avoid callbacks into a partially destroyed interpreter.

    sys.unraisablehook = lambda event: abort(event.exc_value)
    timer = threading.Timer(args.timeout, abort, (TimeoutError("Azahar timed out"),))
    timer.daemon = True
    timer.start()
    try:
        Run(folder, args).execute()
    except BaseException as error:
        abort(error)
    timer.cancel()


if __name__ == "__main__":
    main()
