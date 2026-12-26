# 酒鬼女神的酒诡 · PGSD_3DS（非官方移植）

[原作](https://store.steampowered.com/app/4150720/?l=schinese)由 Alliance Arts 和 WHO YOU 开发，Alliance Arts 发行。原作版权 © Alliance Arts Inc.。标题页点下方「周边与制作人员」或按 SELECT，可扫码查看[发行方的周边与联动清单](https://alliance-arts.co.jp/news-detail/3383/)。活动和销售状态以该页面为准。

标题与暂停菜单的设置页可以触摸标签或按 L / R 切换。常规页可调镜头灵敏度、上下反转、移动速度、特殊特效。语言页可同时切换界面和字幕，绿色下划线表示待应用的语言。标题使用解包中的简中、日文或英文 Logo，繁中沿用简中图，其余语言沿用英文图。原作 UI 文字来自游戏语言表，3DS 新增条目由移植版补译。日语配音、视频内嵌字幕和原画中的文字保留原样。选择「确定」一并保存所有标签，B 或「返回」撤销。设置独立保存在 SD 卡的 `/3ds/PGSD_3DS/settings0.bin` 和 `settings1.bin`，交替写入。

## 512 MB 以内的独立版

**从 v1.0.21 测试版升级前，请先撤回测试补丁。** 在 Universal-Updater 的 PGSD HOME Test 商店按已安装版本选择「3 Remove test.1」或「2 Remove test.2」。手动安装时，只移走 `/luma/titles/000400000D7A5100/` 中属于旧测试版的 `code.bps` 或 `exheader.bin`。安装新版前请备份 `/3ds/PGSD_3DS/`。

本地构建输出 `build/full/checks/dual-touch/cia/compact512/PGSD_3DS_Compact512.cia`。[项目 v1.0.22 发布包](https://github.com/TRAfoer/PGSD_3DS/releases/tag/v1.0.22) 解出的是 `酒鬼v22.cia`，内部 TitleVersion 为 `1.0.6 (1030)`。沿用原有 Title ID 和存档位置。构建时校验成品不超过 512,000,000 字节。

New 3DS 系列使用 124 MB 应用内存、804 MHz 主频和 L2 缓存，老款机型保留 64 MB 应用内存。按 HOME 或合盖时会停用陀螺仪。打包后可运行 `python -B tests/cia_modes.py` 核对成品启动配置，运行 `python -B tests/exit_resources.py` 检查模拟挂起、恢复和退出时的资源释放。跨游戏切换仍需实机验证。

自由探索时用左圆盘移动，十字键转动视角。New 3DS 系列也可以用右侧 C 摇杆控制视角，轻推微调，推到底与十字键同速。也可以在下屏空白处拖动视角。三种转向方式共用镜头灵敏度和上下反转设置。陀螺仪只提供小幅自动回正的画面偏移，关闭「特殊特效」可停用。

梵提出梵诡时，按 B、十字键上或点下屏「B 手牌」可查看当前手牌。点牌或用左右键切换上屏说明，按 B 或点「返回」回到原提议。查看期间不会出牌、接受或更改规则。提议、手牌和选杯时，按住 L 或下屏「查看状态」，上屏保留酒量牌，下屏显示当前手牌。点牌或用十字键上下切换说明，松开恢复原选择。选杯时左右键仍可查看各杯。

对战待机、选酒和换酒、洗杯、弃牌、道具演出、拿杯、饮酒和结算期间也可以按住 L 查看手牌。上屏演出继续，松开 L 恢复当时的操作界面。新牌在翻面时加入预览。

战斗时轻点选酒、出牌和选杯。按住可用牌看说明，滑出牌面取消。滑动选杯条只预览，松开后仍可按 A 确认。剧情模式每回合首次换酒免费，之后按关卡基础价和付费次数计算，灵魂的额外免费次数与梵诡倍率仍有效。四关基础价依次为 10、20、30、40 枚。

手牌超限时，触摸卡面或用十字键左右移动后按 A 勾选，再次选择可撤销。B 清空选择。选够超出的张数后按 X 或点右下角「弃牌」，一次结算。翻页和暂停保留勾选。梵诡效果按原顺序结算，弃牌完成后才显示酒架并开始选酒。

使用下方精简版的构建环境和发布清单。在项目根目录运行以下命令。

```powershell
wsl.exe -d Ubuntu -e bash build.sh full touch compact512
python -B tools/cia/compact_audio.py
python -B tools/cia/standalone.py --compact512
```

渲染线程按需将 UI 和精灵的分块 LZ4 数据解压到原纹理中，共用 32 KiB 输入缓冲区。模拟器测试使用下文的命令，将 `$base` 改为 `build/full/checks/dual-touch/cia/compact512`。如需用运行时解码器逐张比对同一批资源的两个版本，保留各自的构建目录，在 WSL Ubuntu 项目根目录执行以下命令。

```bash
base=build/full/checks/dual-touch/cia
gcc -std=c11 -Wall -Wextra -Werror -DPGSD_TEXTURE_LZ4 -Isource \
    -I/mnt/c/devkitPro/3ds/wsl/portlibs/3ds/include tests/texture_blocks.c \
    source/texture_blocks.c -l:liblz4.so.1 -o build/tmp/check-textures
tree_path() {
    stage=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stage"])' "$base/$1/verified.json")
    echo "$base/$1/$stage/romfs"
}
build/tmp/check-textures "$(tree_path compact)" "$(tree_path compact512)"
```

## 精简独立版

安装 `build/full/checks/dual-touch/cia/compact/PGSD_3DS_Compact.cia` 即可。版本号为 1.0.2，与下方独立版共用 Title ID 和存档路径，安装后会更新同一图标。请保留存档备份。

精简版保留中文开场，省去英语和日语开场。背景音乐和语音使用有损 DSP ADPCM，保持 24 kHz 采样率和各自的声道数。短音效和过场音轨沿用 PCM。立绘沿用原尺寸和帧序，构建时逐帧解码并核对哈希，再移除备用视频。音频解码在工作线程执行，场景和立绘按需读取。

先完成下方独立版构建的前两步。另需 Windows x64 GCC、本地 CIA 工具目录下的 `audio/grok.c` 和 Python 的 `lz4` 模块。

```powershell
wsl.exe -d Ubuntu -e bash build.sh full touch compact
python -B tools/cia/compact_audio.py
python -B tools/cia/standalone.py --compact
```

采用下方模拟器测试命令时，将 `$base` 改为 `build/full/checks/dual-touch/cia/compact`。可额外运行 `python -B tests/gallery_cycle.py` 遍历全部立绘。

## 独立版

使用 `build/full/checks/dual-touch/cia/standalone/PGSD_3DS_Standalone.cia`。只需安装这一个文件。资源由程序按需从 RomFS 读取，外部素材目录不参与加载。游戏存档仍在 `/3ds/PGSD_3DS/`，与双屏 3DSX 版共用。Title ID 为 `000400000D7A5100`，和之前的小包相同，版本号为 1.0.1。

在 Windows PowerShell 的项目根目录执行以下命令。前两行准备匹配版本的索引、生成头文件和资源校验清单。如果双屏触控发布构建及资源清单已是最新版本，可以从第三行开始。

```powershell
wsl.exe -d Ubuntu -e bash build.sh full touch
python -B tools/package_full.py --battle-touch
wsl.exe -d Ubuntu -e bash build.sh full touch embedded
python -B tools/cia/standalone.py
```

构建成功后，`verified.json` 记录 CIA 校验值和测试目录。以下测试使用包内的 CXI，不会挂载外置资源。

```powershell
$base = "build/full/checks/dual-touch/cia/standalone"
$stage = (Get-Content -Raw "$base/verified.json" | ConvertFrom-Json).stage
$env:PGSD_STANDALONE_CXI = (Resolve-Path "$base/$stage/game.cxi").Path
try {
    python -B tests/gallery_touch.py
    python -B tests/battle_touch.py
    python -B tests/menu_touch.py
} finally {
    Remove-Item Env:PGSD_STANDALONE_CXI
}
```

## 旧版外置资源包

在项目根目录使用 Windows PowerShell。需要已配置的 3DS 工具集、WSL Ubuntu 和本项目的完整双屏触控发布构建。生成 CIA 前先完成相同版本的 SD 资源打包。

```powershell
python -B tools/package_full.py --battle-touch
python -B tools/cia/build.py
python -B tools/cia/package.py
```

输出目录为 `build/full/checks/dual-touch/cia/`。保留 `000400000D7A5100` 作为本项目的本地 Title ID。若设备上此 ID 已被另一个应用占用，请勿覆盖。安装包使用自制软件测试签名，仅适用于已支持此类应用的设备。

- 已安装匹配的鉴赏版资源时，只需要 `PGSD_3DS.cia`。
- 首次安装时，将 `PGSD_3DS_CIA_SD.zip` 解压到 SD 卡根目录，保留目录结构，再安装 `cias/PGSD_3DS.cia`。
- 程序从 `/3ds/PGSD_3DS/assets/` 读取素材。请保留整个资源目录。两个程序版本共用 `/3ds/PGSD_3DS/` 中的存档。压缩包不包含存档。

打包脚本对照 ELF、RomFS、图标与横幅检查导出的内容，并对照 3DSX 发布清单逐个校验 ZIP 内的资源。ctrtool 会将非官方 Ticket、TMD 和 AccessDescriptor 签名报告为无效。可用以下命令测试最近构建的 CIA 内的可执行程序，安装和 HOME 菜单渲染需单独验证。

```powershell
$base = "build/full/checks/dual-touch/cia"
$stage = Get-Content -Raw "$base/stage.txt"
python -B tests/battle_touch.py --app "$base/$stage/game.cxi"
```
