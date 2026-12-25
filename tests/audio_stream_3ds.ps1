param([string]$AssetDir = '.local/original-full', [switch]$RunEmulator)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$assetRoot = (Resolve-Path -LiteralPath $AssetDir).Path
Push-Location -LiteralPath $taskRoot
try {
    $out = 'build/audio-stream-check'
    New-Item -ItemType Directory -Force -Path "$out/romfs/audio" | Out-Null
    foreach ($name in @('catalog.bin','0001.pcm','0091.pcm','0182.pcm')) {
        Copy-Item -LiteralPath (Join-Path $assetRoot "audio/$name") -Destination "$out/romfs/audio/$name" -Force
    }
    $script = @'
set -euo pipefail
source /mnt/c/devkitPro/3ds/env.sh
out=build/audio-stream-check
arch=(-march=armv6k -mtune=mpcore -mfloat-abi=hard -mtp=soft)
cc=(arm-none-eabi-gcc "${arch[@]}" -std=gnu11 -O2 -Wall -Wextra -Werror -mword-relocations -D__3DS__ -Isource -isystem "$CTRULIB/include")
"${cc[@]}" -c source/audio.c -o "$out/audio.o"
"${cc[@]}" -c tests/audio_stream_3ds.c -o "$out/main.o"
arm-none-eabi-gcc "${arch[@]}" -specs=3dsx.specs -o "$out/check.elf" "$out/main.o" "$out/audio.o" -L"$CTRULIB/lib" -lctru -lm
3dsxtool "$out/check.elf" "$out/check.3dsx" --smdh=build/arm/app.smdh --romfs="$out/romfs"
'@
    [IO.File]::WriteAllText((Join-Path $taskRoot "$out/build.sh"), $script.Replace("`r`n","`n"))
    & wsl.exe -d Ubuntu -e bash "$out/build.sh"
    if ($LASTEXITCODE) { throw 'Audio harness build failed' }
    if ($RunEmulator) {
        & python -B tests/azahar.py --app "$out/check.3dsx" --shots 15,2100,2450 --expect-exit --expect-change --expect-audio --timeout 180
        if ($LASTEXITCODE) { throw 'Audio harness emulator failed' }
    }
} finally { Pop-Location }
