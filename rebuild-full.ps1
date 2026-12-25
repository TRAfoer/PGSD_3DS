param([string]$OriginalGame = 'C:\Program Files (x86)\Steam\steamapps\common\PUKEY_GODDESS_SHOT_TRICK',
      [switch]$Convert, [switch]$RefreshPortraits, [switch]$RunEmulator, [switch]$Package,
      [switch]$DualMenu)
$ErrorActionPreference='Stop'
function Invoke-FullStep {
    param([string]$Program,[string[]]$Parameters)
    & $Program @Parameters
    if ($LASTEXITCODE) { throw "Full build failed: $Program $Parameters" }
}
$oldFull,$oldAssets,$oldFont=$env:PGSD_FULL,$env:PGSD_ASSET_DIR,$env:PGSD_FONT
Push-Location -LiteralPath $PSScriptRoot
try {
    $assets=Join-Path $PSScriptRoot '.local/original-full'
    New-Item -ItemType Directory -Force -Path 'build/full/arm','build/full/ui','build/full/checks','build/full/tmp' | Out-Null
    $env:PGSD_FULL='1'
    $env:PGSD_ASSET_DIR=$assets
    if ($Convert) {
        Invoke-FullStep python @('-B','tools/asset-converters/original_mappings.py',$OriginalGame)
        Invoke-FullStep python @('-B','tools/asset-converters/original_catalog.py',$OriginalGame,'--out',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_audio.py',$OriginalGame,'--all','--out',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_media.py',$OriginalGame,'--out',"$assets/media")
        Invoke-FullStep python @('-B','tools/asset-converters/export_properties.py',$OriginalGame,'--out',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_shaders.py',$OriginalGame,'--assets',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_scene.py',$OriginalGame,'--out',"$assets/scene")
        Invoke-FullStep python @('-B','tools/asset-converters/original_lods.py','--out',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_icon.py',$OriginalGame,'--out',$assets)
    }
    if ($RefreshPortraits -and !$Convert) {
        Invoke-FullStep python @('-B','tools/asset-converters/original_media.py',$OriginalGame,'--out',"$assets/media",'--portraits-only')
        Invoke-FullStep python @('-B','tools/asset-converters/original_sprites.py','--assets',$assets)
    }
    Invoke-FullStep python @('-B','tools/asset-converters/original_ui.py','--catalog',$assets,'--out',"$assets/ui")
    if ($Convert) {
        Invoke-FullStep python @('-B','tools/asset-converters/original_widgets.py','--catalog',$assets,'--out',"$assets/ui/widgets")
        Invoke-FullStep python @('-B','tools/asset-converters/original_sprites.py','--assets',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_drinks.py','--assets',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_player.py','--assets',$assets,'--game',$OriginalGame)
        Invoke-FullStep python @('-B','tools/asset-converters/original_events.py',$OriginalGame,'--out',$assets)
        Invoke-FullStep python @('-B','tools/asset-converters/original_environment.py','--assets',$assets,'--game',$OriginalGame)
        Invoke-FullStep python @('-B','tools/asset-converters/original_lighting.py','--assets',$assets,'--game',$OriginalGame)
    }
    $env:PGSD_FONT=Join-Path $assets 'fonts/MiSans-Demibold.ttf'
    Invoke-FullStep python @('-B','tools/create_ui.py','--assets',$assets,'--static-only','--output','build/full/ui')
    Invoke-FullStep python @('-B','tools/asset-converters/scene_pack.py','--assets',$assets)
    if ($Convert -or !(Test-Path -LiteralPath 'source/fam_data.inc')) {
        Invoke-FullStep python @('-B','tools/fam_rules.py')
    }
    if ($Convert -or !(Test-Path -LiteralPath 'source/lounge_walkmap.inc')) {
        Invoke-FullStep python @('-B','tools/walkmap.py','source/lounge_walkmap.inc')
    }
    if ($Convert -or !(Test-Path -LiteralPath 'source/scene_occlusion.inc')) {
        Invoke-FullStep python @('-B','tools/scene_occlusion.py')
    }
    Invoke-FullStep python @('-B','tools/asset-converters/original_outlines.py','--assets',$assets)
    Invoke-FullStep python @('-B','tools/asset-converters/original_board.py','--assets',$assets)
    Invoke-FullStep python @('-B','tools/asset-converters/runtime_widgets.py','--assets',$assets)
    $buildArguments=@('-d','Ubuntu','-e','bash','build.sh','full')
    if ($DualMenu) { $buildArguments+='dual' }
    Invoke-FullStep wsl.exe $buildArguments
    if ($RunEmulator -and $DualMenu) {
        Invoke-FullStep python @('-B','tests/dual_menu.py')
        Invoke-FullStep python @('-B','tests/dual_menu.py','--hold-r')
        Invoke-FullStep python @('-B','tests/home_exit.py','--dual-menu')
    } elseif ($RunEmulator) {
        Invoke-FullStep python @('-B','tests/story_flow_test.py')
        Invoke-FullStep python @('-B','tests/story_save_test.py')
        Invoke-FullStep python @('-B','tests/story_drinks_test.py')
        Invoke-FullStep python @('-B','tests/original_cups_runtime_test.py','--shuffle')
        Invoke-FullStep python @('-B','tests/hand_motion_test.py')
        Invoke-FullStep python @('-B','tests/challenge_flow.py')
        Invoke-FullStep python @('-B','tests/animation_flow.py')
        Invoke-FullStep python @('-B','tests/menu_flow.py')
        Invoke-FullStep python @('-B','tests/full_art_flow.py')
        Invoke-FullStep python @('-B','tests/home_exit.py')
        Invoke-FullStep python @('-B','tests/video_orientation.py')
        Invoke-FullStep python @('-B','tests/scene_pack_test.py','--assets',"$assets/scene")
        Invoke-FullStep python @('-B','tests/scene_uv_probe.py')
        Invoke-FullStep python @('-B','tests/scene_uv_probe.py','--lighting')
        Invoke-FullStep python @('-B','tests/scene_uv_probe.py','--billboard')
        Invoke-FullStep python @('-B','tests/bloom_probe.py')
        Invoke-FullStep python @('-B','tests/lighting_views.py')
        Invoke-FullStep python @('-B','tests/gallery_views.py')
        Invoke-FullStep python @('-B','tests/outline_views.py')
    }
    if ($Package) {
        $packageArguments=@('-B','tools/package_full.py','--assets',$assets)
        if ($DualMenu) { $packageArguments+='--dual-menu' }
        Invoke-FullStep python $packageArguments
    }
} finally {
    $env:PGSD_FULL,$env:PGSD_ASSET_DIR,$env:PGSD_FONT=$oldFull,$oldAssets,$oldFont
    Pop-Location
}
