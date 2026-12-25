param([switch]$RunEmulator, [string]$AssetDir, [string]$OriginalGame, [switch]$AssetSlice)
$ErrorActionPreference = 'Stop'
function Invoke-BuildStep {
    param([string]$Program, [string[]]$Parameters)
    & $Program @Parameters
    if ($LASTEXITCODE -ne 0) {throw "Build step failed: $Program $Parameters"}
}
$oldTmp, $oldTemp, $oldCustom = $env:TMP, $env:TEMP, $env:PGSD_CUSTOM
if ($AssetDir -and $OriginalGame) { throw 'Use either -AssetDir or -OriginalGame.' }
if ($AssetDir) { $AssetDir = (Resolve-Path -LiteralPath $AssetDir).Path }
if ($OriginalGame) { $OriginalGame = (Resolve-Path -LiteralPath $OriginalGame).Path }
if ($OriginalGame -and -not $AssetSlice) {
    $full=@{OriginalGame=$OriginalGame;Convert=$true;Package=$true;RunEmulator=$RunEmulator}
    & (Join-Path $PSScriptRoot 'rebuild-full.ps1') @full
    if (-not $?) { throw 'Full original-art build failed.' }
    return
}
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($OriginalGame) {
        Invoke-BuildStep python @('-B','tools/asset-converters/original.py',$OriginalGame,'--out','.local/original-assets')
        $AssetDir = (Resolve-Path -LiteralPath '.local/original-assets').Path
    }
    $out = 'build'
    $mode = 'default'
    $env:PGSD_CUSTOM = '0'
    $ui = @('-B','tools/create_ui.py')
    if ($AssetDir) {
        $out = 'build/custom'
        $mode = 'custom'
        $env:PGSD_CUSTOM = '1'
        $ui += @('--assets', $AssetDir)
    }
    New-Item -ItemType Directory -Force -Path "$out/tmp", "$out/checks", romfs | Out-Null
    $env:TMP = $env:TEMP = (Resolve-Path "$out/tmp").Path
    foreach ($unit in @('round','lounge','progress')) {
        $test = "./$out/checks/${unit}_test.exe"
        Invoke-BuildStep gcc @('-std=c11','-O2','-Wall','-Wextra','-Werror','-Wpedantic','-Isource',
            "source/$unit.c","tests/${unit}_test.c",'-lm','-o',$test)
        if ($unit -eq 'progress') { Invoke-BuildStep $test @($env:TEMP) }
        else { Invoke-BuildStep $test @() }
    }
    Invoke-BuildStep python @('-B','tests/slots_test.py')
    Invoke-BuildStep python @('-B','tests/audio_bank_test.py')
    if ($OriginalGame) {
        foreach ($suite in @('original_character','original_audio','original_textures')) {
            Invoke-BuildStep python @('-B',"tests/${suite}_test.py")
        }
    }
    Invoke-BuildStep python $ui
    $audio = @('-B','tools/create_audio.py')
    if ($AssetDir) { $audio += @('--assets', $AssetDir) }
    Invoke-BuildStep python $audio
    Invoke-BuildStep wsl.exe @('-d','Ubuntu','-e','bash','build.sh',$mode)
    if ($RunEmulator) {
        Invoke-BuildStep python @('-B','tests/azahar.py','--rounds','--app',"$out/PGSD_3DS.3dsx",'--expect-audio')
        Invoke-BuildStep python @('-B','tests/azahar.py','--rounds','--app',"$out/checks/PGSD_Test.3dsx",'--no-dsp')
        Invoke-BuildStep python @('-B','tests/full_match.py')
        Invoke-BuildStep python @('-B','tests/lounge_flow.py')
        if ($OriginalGame) {
            Invoke-BuildStep python @('-B','tests/original_flow.py')
        }
    }
    Invoke-BuildStep python @('-B','tools/package.py')
} finally {
    $env:TMP, $env:TEMP, $env:PGSD_CUSTOM = $oldTmp, $oldTemp, $oldCustom
    Pop-Location
}
