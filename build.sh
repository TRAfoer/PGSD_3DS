#!/usr/bin/env bash
# Run via ./rebuild.ps1. Source the installed 3DS toolchain inside WSL only.
set -euo pipefail
cd "$(dirname "$0")"
source "${CTR_SDK_ROOT:-/mnt/c/devkitPro/3ds}/env.sh"
out=build
ui_file="$PWD/romfs/ui.t3x"
audio_file="$PWD/romfs/audio/lounge.bin"
full_flags=()
link_flags=()
movie_libs=()
widget_flags=()
if [[ ${1:-} == custom ]]; then
    out=build/custom
    ui_file="$PWD/$out/ui.t3x"
    audio_file="$PWD/$out/audio/lounge.bin"
fi
if [[ ${1:-} == full ]]; then
    if [[ -f .local/original-full/ui/font-inputs.txt ]]; then
        (cd .local/original-full/ui && mapfile -t fonts < font-inputs.txt && mkbcfnt -s 14 -w font-codepoints.txt -o font.bcfnt "${fonts[@]}")
    fi
    out=build/full
    if [[ ${2:-} == dual || ${2:-} == touch ]]; then
        out=build/full/checks/dual-menu
        if [[ ${2:-} == touch ]]; then out=build/full/checks/dual-touch; fi
        mkdir -p "$out/ui"
        cp build/full/ui/* "$out/ui/"
        widget_flags=(--dual-menu)
    fi
    ui_file="$PWD/$out/ui.t3x"
    audio_file=""
    full_flags=(-DPGSD_FULL -DPGSD_PORTRAIT_STREAM)
    movie_libs=(-llz4)
    if [[ ${PGSD_FRAME_PROFILE:-0} == 1 ]]; then full_flags+=(-DPGSD_FRAME_PROFILE); fi
    if [[ ${2:-} == dual || ${2:-} == touch ]]; then full_flags+=(-DPGSD_DUAL_MENU -I"$out/widgets"); fi
    if [[ ${2:-} == touch ]]; then
        full_flags+=(-DPGSD_BATTLE_TOUCH -DPGSD_LOCALE)
        widget_flags+=(--battle-touch)
    fi
    link_flags=(-Wl,--wrap=gspSubmitGxCommand)
fi
# An embedded relink consumes the generated headers and RomFS indexes
# from the matching dual-touch build, leaving its SD release intact.
embedded=0
if [[ ${1:-} == full && ${2:-} == touch && ( ${3:-} == embedded || ${3:-} == compact || ${3:-} == compact512 ) ]]; then
    embedded=1
    test -s "$out/PGSD_3DS.3dsx"
    test -s "$out/widgets/gallery_data.h"
    full_flags+=(-DPGSD_EMBEDDED_ASSETS)
    if [[ $3 == compact || $3 == compact512 ]]; then full_flags+=(-DPGSD_COMPACT); fi
    if [[ $3 == compact512 ]]; then full_flags+=(-DPGSD_TEXTURE_LZ4); fi
fi
mkdir -p "$out/arm" "$out/checks" "$out/tmp"
export TMPDIR="$PWD/$out/tmp"
if (( !embedded )); then
if [[ ${1:-} != full ]]; then test -s "$audio_file"; fi
(cd "$out/ui" && tex3ds -i ui.t3s -H tex.h -o "$ui_file")
# Only these generated files may enter a prototype. Other local inputs stay out.
stage=$(mktemp -d "$out/tmp/romfs.XXXXXXXX")
cleanup_stage() {
    python3 - "$stage" "$PWD/$out/tmp" <<'PY'
import shutil,sys
from pathlib import Path
target,root=map(lambda p:Path(p).resolve(),sys.argv[1:])
assert target.parent==root and target.name.startswith('romfs.')
shutil.rmtree(target)
PY
}
trap cleanup_stage EXIT
mkdir "$stage/audio"
cp "$ui_file" "$stage/"
if [[ ${1:-} != full ]]; then cp "$audio_file" "$stage/audio/"; fi
if [[ ${1:-} == full ]]; then
    mkdir -p "$stage/media" "$stage/original/ui"
    python3 - "$stage/original/ui" <<'PY'
import hashlib,json,shutil,subprocess,sys
from pathlib import Path
folder=Path('.local/original-full/ui').resolve()
stage=Path(sys.argv[1])
count=json.loads((folder/'manifest.json').read_bytes())['pages']
compiler=Path(shutil.which('tex3ds'))
compiler_hash=hashlib.sha256(compiler.read_bytes()).digest()
compiled=0
for index in range(count):
    source=folder/f'page_{index:03d}.t3s'
    output=source.with_suffix('.t3x')
    stamp=source.with_suffix('.t3x.sha256')
    checksum=hashlib.sha256(compiler_hash+source.read_bytes())
    for line in source.read_text().splitlines():
        if line and not line.startswith(('-', '#')):
            checksum.update(line.encode());checksum.update((folder/line).read_bytes())
    signature=checksum.hexdigest()
    if not output.exists() or not stamp.exists() or stamp.read_text()!=signature:
        subprocess.run(['tex3ds','-i',source.name,'-o',output.name],cwd=folder,check=True)
        stamp.write_text(signature)
        compiled+=1
    shutil.copyfile(output,stage/output.name)
print(f'Original UI atlases: {count} staged, {compiled} rebuilt')
PY
    cp .local/original-full/audio/catalog.bin "$stage/audio/"
    cp .local/original-full/media/catalog.bin "$stage/media/"
    # Reuse the asset converter's Python environment for the RGB8 gallery wall.
    art_python=python3
    if command -v python.exe >/dev/null; then art_python=python.exe; fi
    lod_args=()
    if [[ ${2:-} == touch ]]; then lod_args+=(--lod); fi
    "$art_python" -B tools/scene_stream.py .local/original-full/scene "$stage/scene-stream.bin" --gallery-wall "${lod_args[@]}"
    "$art_python" -B tools/animation_cache.py .local/original-full "$out/arm"
    "$art_python" -B tools/portrait_stream.py .local/original-full/media "$stage/media/portrait.bin" "$out/arm/portrait_packets.h"
    mkdir "$stage/sprites"
    cp .local/original-full/sprites/sprites.bin "$stage/sprites/"
    cp .local/original-full/sprites/cups.bin "$stage/sprites/"
    mkdir -p "$stage/drinks" "$stage/original/environment"
    cp .local/original-full/drinks/drinks.bin "$stage/drinks/"
    cp .local/original-full/environment/environment.bin "$stage/original/environment/"
    mkdir "$stage/original/player"
    cp .local/original-full/player/player.bin "$stage/original/player/"
    mkdir -p "$stage/original/events"
    cp .local/original-full/events/index.bin .local/original-full/events/animations.bin "$stage/original/events/"
    cp .local/original-full/ui/index.bin "$stage/original/ui/"
    "$art_python" -B tools/asset-converters/original_board.py --assets .local/original-full --lcd-output "$out/board"
    cp "$out/board/board_liquid.h" "$out/arm/"
    (cd "$out/board" && tex3ds -i board.t3s -o board.t3x)
    cp "$out"/board/board.{bin,t3x} "$stage/original/ui/"
    if [[ -f .local/original-full/ui/font.bcfnt ]]; then cp .local/original-full/ui/font.bcfnt "$stage/original/ui/"; fi
    "$art_python" -B tools/asset-converters/pixel_font.py --assets .local/original-full --out "$stage/original/ui/font.pgf"
    # Bind full-build title states in the build tree, leaving the exported
    # template, original runtime cache and widget index untouched.
    "$art_python" -B tools/asset-converters/runtime_widgets.py --assets .local/original-full --challenge-output "$out/widgets" "${widget_flags[@]}"
    mkdir "$stage/original/ui/widgets"
    python3 - "$stage/original/ui/widgets" "$out/widgets" <<'PY'
from pathlib import Path
import hashlib,json,shutil,subprocess,sys
stage=Path(sys.argv[1])
source=Path(sys.argv[2])
compiler=hashlib.sha256(Path(shutil.which('tex3ds')).read_bytes()).digest()
for item in json.loads((source/'layouts.json').read_bytes())['layers'].values():
    png=source/item['file']
    spec=png.with_suffix('.t3s')
    stamp=png.with_suffix('.sha256')
    output=png.with_suffix('.t3x')
    digest=hashlib.sha256(compiler+spec.read_bytes()+png.read_bytes()).hexdigest()
    if not output.exists() or not stamp.exists() or stamp.read_text()!=digest:
        subprocess.run(['tex3ds','-i',spec.name,'-o',output.name],cwd=source,check=True)
        stamp.write_text(digest)
    shutil.copyfile(output,stage/output.name)
shutil.copyfile(source/'index.bin',stage/'index.bin')
PY
    if [[ -f .local/original-full/ui/images/index.bin ]]; then
        mkdir "$stage/original/ui/images"
        cp .local/original-full/ui/images/index.bin "$stage/original/ui/images/"
    fi
    if [[ ${2:-} == touch ]]; then
        python3 -B tools/split_runtime.py "$stage" .local/original-full/runtime
        "$art_python" -B tools/cia/game_locales.py "$stage/locale"
    fi
fi
picasso -o "$out/arm/scene.shbin" source/scene.v.pica
python3 -B - "$out/arm" <<'PY'
import sys
from pathlib import Path
arm = Path(sys.argv[1])
blob = (arm / "scene.shbin").read_bytes()
assert blob[:4] == b'DVLB'
(arm / "scene_shader.h").write_text(
    '#include <stdint.h>\nstatic const uint8_t scene_shader[] __attribute__((aligned(4))) = {' +
    ','.join(map(str,blob)) + '};\n')
PY
if [[ ${1:-} == full ]]; then
    # Compile the extra rim calculation only for highlighted meshes.
    for variant in original_scene original_surface; do
        defines=()
        if [[ $variant == original_surface ]]; then defines=(-DSEARCH_TINT); fi
        arm-none-eabi-gcc -E -P -x c "${defines[@]}" source/original_scene.v.pica -o "$out/arm/$variant.v.pica"
        picasso -o "$out/arm/$variant.shbin" "$out/arm/$variant.v.pica"
    done
    python3 - "$out/arm" <<'PY'
from pathlib import Path
import sys
arm=Path(sys.argv[1]);blob=(arm/'original_scene.shbin').read_bytes()
(arm/'original_scene_shader.h').write_text('#include <stdint.h>\nstatic const uint8_t original_scene_shader[] __attribute__((aligned(4)))={'+','.join(map(str,blob))+'};\n')
blob=(arm/'original_surface.shbin').read_bytes()
(arm/'original_surface_shader.h').write_text('#include <stdint.h>\nstatic const uint8_t original_surface_shader[] __attribute__((aligned(4)))={'+','.join(map(str,blob))+'};\n')
PY
    picasso -o "$out/arm/original_sprites.shbin" source/original_sprites.v.pica
    python3 - "$out/arm" <<'PY'
from pathlib import Path
import sys
arm=Path(sys.argv[1]);blob=(arm/'original_sprites.shbin').read_bytes()
(arm/'original_sprites_shader.h').write_text('#include <stdint.h>\nstatic const uint8_t original_sprites_shader[] __attribute__((aligned(4)))={'+','.join(map(str,blob))+'};\n')
PY
    picasso -o "$out/arm/original_drinks.shbin" source/original_drinks.v.pica
    picasso -o "$out/arm/original_post.shbin" source/original_post.v.pica
    picasso -o "$out/arm/original_outline.shbin" source/original_outline.v.pica
    python3 - "$out/arm" <<'PY'
from pathlib import Path
import sys
arm=Path(sys.argv[1]);blob=(arm/'original_drinks.shbin').read_bytes()
(arm/'original_drinks_shader.h').write_text('#include <stdint.h>\nstatic const uint8_t original_drinks_shader[] __attribute__((aligned(4)))={'+','.join(map(str,blob))+'};\n')
blob=(arm/'original_post.shbin').read_bytes()
(arm/'original_post_shader.h').write_text('#include <stdint.h>\nstatic const uint8_t original_post_shader[] __attribute__((aligned(4)))={'+','.join(map(str,blob))+'};\n')
blob=(arm/'original_outline.shbin').read_bytes()
(arm/'original_outline_shader.h').write_text('#include <stdint.h>\nstatic const uint8_t original_outline_shader[] __attribute__((aligned(4)))={'+','.join(map(str,blob))+'};\n')
PY
fi
fi # generate assets
if [[ ${1:-} == full && ${2:-} == touch ]]; then
    art_python=python3
    if command -v python.exe >/dev/null; then art_python=python.exe; fi
    "$art_python" -B tools/asset-converters/neutral_widgets.py "$out/widgets" "$out/neutral"
    (cd "$out/neutral" && for spec in *.t3s; do
        tex3ds -i "$spec" -o "${spec%.t3s}.t3x"
    done)
    if (( !embedded )); then cp "$out"/neutral/*.t3x "$stage/locale/"; fi
fi
arch=(-march=armv6k -mtune=mpcore -mfloat-abi=hard -mtp=soft)
cc=(arm-none-eabi-gcc "${arch[@]}" -std=gnu11 -O2 -g -Wall -Wextra -Werror
    -mword-relocations -ffunction-sections -fdata-sections -D__3DS__
    -I"$out/ui" -I"$out/arm" -Isource -isystem "$CTRULIB/include" -isystem "$PORTLIBS/include" "${full_flags[@]}")
objects=()
if [[ ${1:-} == full ]]; then
    python3 -B tools/story_visuals.py .local/original-full "$out/arm"
    python3 -B tests/pica_outputs.py "$out/arm"
    python3 -B tools/story_rules.py .local/original-full "$out/arm/story_rules.h"
    if [[ ${2:-} == touch ]]; then python3 -B tools/notebook.py .local/original-full "$out/arm/notebook_data.h"; fi
    python3 -B tools/glass_shuffle.py .local/original-full "$out/arm/glass_shuffle.h"
    python3 -B tools/hand_motion.py .local/original-full "$out/arm/hand_motion.h"
    "${cc[@]}" -fsyntax-only tests/pica_scene_stride.c tests/pica_post_copy.c
fi
units=(round audio scene hud lounge hub progress)
if [[ ${1:-} == full ]]; then units+=(media entry_trace story_flow story_save original_scene original_ui original_sprites original_events original_presentation original_hud original_cups original_drinks original_environment original_player original_board original_post original_glow original_search original_outlines); fi
if [[ ${1:-} == full && ${2:-} == touch ]]; then units+=(original_touch original_menu_touch); fi
objdir="$out/arm"
if (( embedded )); then
    objdir="$out/cia/standalone/arm"
    if [[ $3 == compact || $3 == compact512 ]]; then objdir="$out/cia/$3/arm"; fi
    if [[ $3 == compact512 ]]; then units+=(texture_blocks); fi
    mkdir -p "$objdir"
    # The base 3DSX can predate the battle atlas layout used by this ELF.
    "$art_python" -B tools/asset-converters/runtime_widgets.py --assets .local/original-full --draw-sheet "$objdir/draw_sources.png"
    tex3ds -f rgba4 -z lzss "$objdir/draw_sources.png" -o "$objdir/draw_sources.t3x"
fi
for unit in "${units[@]}"; do
    "${cc[@]}" -c "source/$unit.c" -o "$objdir/$unit.o"
    objects+=("$objdir/$unit.o")
done
if (( embedded )); then
    "${cc[@]}" -c source/main.c -o "$objdir/main.o"
    arm-none-eabi-gcc "${arch[@]}" -specs=3dsx.specs -Wl,--gc-sections "${link_flags[@]}" \
        -o "$objdir/standalone.elf" "$objdir/main.o" "${objects[@]}" \
        -L"$CTRULIB/lib" -L"$PORTLIBS/lib" -lcitro2d -lcitro3d -lctru "${movie_libs[@]}" -lz -lm
    arm-none-eabi-size "$objdir/standalone.elf"
    exit 0
fi

if [[ ${1:-} == full ]]; then
    metadata=('酒鬼女神的酒诡' '原作 Alliance Arts / WHO YOU' 'PGSD_3DS（非官方移植）')
else
    metadata=('PGSD 3DS' 'Three Cups - Prototype 0.2' 'PGSD_3DS')
fi
smdhtool --create "${metadata[@]}" "$out/ui/TILE_ICON.png" "$out/arm/app.smdh"
for version in release test; do
    target="$out/PGSD_3DS"
    flags=()
    if [[ $version == test ]]; then target="$out/checks/PGSD_Test"; flags=(-DPGSD_TEST); fi
    "${cc[@]}" "${flags[@]}" -c source/main.c -o "$out/arm/$version.o"
    arm-none-eabi-gcc "${arch[@]}" -specs=3dsx.specs -Wl,--gc-sections "${link_flags[@]}" -o "$target.elf" \
        "$out/arm/$version.o" "${objects[@]}" -L"$CTRULIB/lib" -L"$PORTLIBS/lib" -lcitro2d -lcitro3d -lctru "${movie_libs[@]}" -lz -lm
    arm-none-eabi-size "$target.elf"
    3dsxtool "$target.elf" "$target.3dsx" --smdh="$out/arm/app.smdh" --romfs="$stage"
    if [[ ${1:-} == full ]]; then python3 -B tests/pica_outputs.py --c2d "$target.3dsx"; fi
done
