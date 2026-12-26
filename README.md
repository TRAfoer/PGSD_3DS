# PGSD_3DS · 酒鬼女神的酒诡

[Steam 原作](https://store.steampowered.com/app/4150720/?l=schinese) · [下载与校验](https://github.com/TRAfoer/PGSD_3DS/releases/latest) · [操作与存档](tools/cia/README.md) · [还原进度与已知差异](docs/full-restoration.md)

《酒鬼女神的酒诡》的非官方 Nintendo 3DS 移植。双屏触控版在上屏显示场景和角色，下屏用于菜单、选酒和出牌。支持剧情模式和「地狱的99场对决」。

| 目标 | 从哪里开始 | 得到什么 |
| --- | --- | --- |
| 已有匹配的 Steam 原版，想直接安装 | [下载并验证发布包](#下载并验证发布包) | 包含运行资源的独立 CIA |
| 想自行提取素材、修改或编译 | [从原版构建](#从原版构建) | 双屏触控 3DSX 和可选的独立 CIA |
| 只想测试工具链 | [无原作素材的原型](#无原作素材的原型) | 使用占位图的上屏原型 |

## 下载并验证发布包

[3DS v1.0.22](https://github.com/TRAfoer/PGSD_3DS/releases/tag/v1.0.22) 是完整独立版。针对退出《酒鬼》后启动《怪物猎人 XX》等游戏可能报错的反馈，本版调整了 New 3DS 系列的启动配置，并在按 HOME 或合盖时提前停用陀螺仪。老款 3DS 仍使用 64 MB 应用内存。操作说明见[双屏操作](docs/dual-screen.md)。

**装过 v1.0.21 测试补丁的玩家请先撤回。** 在 Universal-Updater 的 PGSD HOME Test 商店中，装过 test.1 的选「3 Remove test.1」，装过 test.2 的选「2 Remove test.2」。手动安装的玩家请关机，只移走 SD 卡 `/luma/titles/000400000D7A5100/` 中属于测试补丁的 `code.bps` 或 `exheader.bin`。仅删除 PGSD Patch 安装器不会撤回补丁。未装过补丁可跳过此步。

本版使用 **Steam Windows 原版 v1.0.2（Build 27430232）** 的安装文件夹作为 VZ 解压钥匙，无需输入密码。使用[旧版发布包](https://github.com/TRAfoer/PGSD_3DS/releases)时，请按对应页面的文件名和校验值操作。

1. 在 Release 页面展开 **Assets**，下载 `dist.exe`。GitHub 自动生成的 `Source code` 压缩包仅供编译使用。
2. 在下载目录打开 PowerShell，运行 `Get-FileHash .\dist.exe -Algorithm SHA256`，与该 Release 列出的值比较。文件未签名，哈希仅用于比对文件内容。请在信任来源且校验一致后再运行。
3. 将 `dist.exe` 放进空文件夹后运行。在 Steam 库中右键原作，选择「管理 → 浏览本地文件」。回到上一级目录，将整个 `PUKEY_GODDESS_SHOT_TRICK` 文件夹拖进「验证与解压」窗口，点击「验证并解压」。VZ 会覆盖输出目录中的同名文件。
4. 在解压目录运行 `Get-FileHash -LiteralPath '.\酒鬼v22.cia' -Algorithm SHA256`，对照同一 Release 的 CIA 校验值。备份 SD 卡的 `/3ds/PGSD_3DS/` 后，用支持安装自制 CIA 的 3DS 环境安装该文件。独立版不需要另拷素材目录或安装测试补丁。

本次发布文件名为 `酒鬼v22.cia`，项目版本为 `v1.0.22`，CIA 内部 TitleVersion 为 `1.0.6 (1030)`。自行编译时，脚本仍输出 `PGSD_3DS_Compact512.cia`。

若验证失败，先检查目录层级和游戏版本。更新、缺失或修改原版文件都可能使钥匙失效。请使用与本机原版匹配的发布包，或在转换工具支持该版本时按下文自行构建。文件匹配只说明解压所需数据一致，不能验证 Steam 账户归属。

## 从原版构建

以下命令在 **Windows PowerShell** 中执行，Linux 步骤由 `wsl.exe -d Ubuntu` 调用。请按顺序运行，每一步成功后再继续。建议使用不含空格的工作路径，并预留足够空间存放转换缓存、打包副本和测试输出。

### 1. 准备源码和游戏目录

```powershell
git clone https://github.com/TRAfoer/PGSD_3DS.git
Set-Location PGSD_3DS
$game = 'C:\Program Files (x86)\Steam\steamapps\common\PUKEY_GODDESS_SHOT_TRICK'
$name = Split-Path $game -Leaf
Get-Item -LiteralPath "$game\$name.exe"
Get-ChildItem -LiteralPath "$game\$name\Content\Paks"
```

使用其他 Steam 库时只需调整 `$game`。正常情况下能看到外层游戏 EXE，以及内层同名目录下的 `.pak`、`.utoc`、`.ucas` 和 `global.utoc` 等文件。脚本按安装目录名拼接路径，请保留原目录结构。

### 2. 准备工具链

| 环境 | 必需组件 |
| --- | --- |
| Windows x64 | Git、Python 3.12 x64、MinGW-w64 的 `gcc` 和 `g++`、.NET 10 SDK、FFmpeg 和 ffprobe，均可从终端调用 |
| WSL Ubuntu | Python 3 与 Pillow、devkitARM、libctru、citro2d、citro3d、3DS 版 zlib 和 LZ4，以及下方检查的 3DS 工具 |
| 音频转换 | 将含 `vgmstream-cli.exe` 和配套 DLL 的压缩包放在 `C:\devkitPro\3ds\cia-tools\audio\vgmstream-win64.zip` |
| 独立 CIA 额外依赖 | 见第 5 步。仅构建 3DSX 时可跳过 |

在 Windows 配置 Python 依赖。以下操作从仓库根目录开始，后续请保持同一个 PowerShell 会话。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install numpy==2.3.5 blake3==1.0.12 texture2ddecoder==1.0.6 Pillow opencv-python fonttools pefile capstone==5.0.3 cryptography lz4
python -m pip install -r tools/asset-converters/lighting-requirements.txt
Get-Command git, python, gcc, g++, dotnet, ffmpeg, ffprobe
```

[`build.sh`](build.sh) 默认加载 WSL 的 `/mnt/c/devkitPro/3ds/env.sh`。这是本机 SDK 的初始化脚本，**仓库不附带**。它需要导出 `DEVKITPRO`、`DEVKITARM`、`CTRULIB` 和 `PORTLIBS`，并将工具加入 `PATH`。例如，若 WSL 工具链装在 `/opt/devkitpro`，可在上述位置创建以下 Bash 文件，并按实际路径调整。

```bash
export DEVKITPRO=/opt/devkitpro
export DEVKITARM="$DEVKITPRO/devkitARM"
export CTRULIB="$DEVKITPRO/libctru"
export PORTLIBS="$DEVKITPRO/portlibs/3ds"
export PATH="$DEVKITARM/bin:$DEVKITPRO/tools/bin:$PORTLIBS/bin:$PATH"
```

回到 PowerShell，检查 WSL 能否找到工具。部分转换步骤优先使用 WSL 可调用的 Windows `python.exe`，请确认它能导入刚安装的依赖。

```powershell
wsl.exe -d Ubuntu -e bash -c 'source /mnt/c/devkitPro/3ds/env.sh && command -v arm-none-eabi-gcc 3dsxtool smdhtool picasso tex3ds mkbcfnt python.exe'
wsl.exe -d Ubuntu -e python3 -c 'import PIL'
wsl.exe -d Ubuntu -e bash -c 'python.exe -c "import PIL, numpy, cv2, fontTools"'
```

### 3. 读取原版文件并建立索引

按[解码器准备说明](tools/inspection/README.md#在其他机器上准备环境)下载并核对 `kraken-decompressor 0.2.1` 源码。展开后，`.local/thirdparty/kraken_decompressor-0.2.1/` 下应直接包含 `kraken.cpp` 和 `kraken.h`。再准备 Marauder 和 ooz 源码，编译本地解码器并扫描游戏目录。

```powershell
git clone https://github.com/anantoni/marauder.git .local/thirdparty/marauder
git -C .local/thirdparty/marauder checkout --detach 02c95eb806f084802f75f3635660b3760dfcda98
git clone https://github.com/powzix/ooz.git .local/thirdparty/ooz
python -B tools/inspection/local_kraken.py
python -B tools/inspection/pak_inventory.py "$game"
python -B tools/inspection/zen_inventory.py "$game"
```

检查 `.local/pak/registry.tsv` 和 `.local/zen/packages.json` 是否生成。前者记录资源注册信息，后者供纹理、模型和事件转换器定位对象。此阶段只读原版目录，不会启动原游戏。首次转换还需联网获取脚本指定版本的 CUE4Parse、meshoptimizer 和 .NET 依赖。

### 4. 转换素材并编译双屏触控 3DSX

```powershell
.\rebuild-full.ps1 -Convert -OriginalGame "$game"
wsl.exe -d Ubuntu -e bash build.sh full touch
python -B tools/package_full.py --battle-touch
```

- 第一行运行[转换脚本](tools/asset-converters/)，从本机游戏生成属性映射，导出纹理、模型、音视频、界面、文本和事件，再烘焙光照、碰撞和遮挡数据，最后编译上屏兼容版。
- 第二行复用转换结果，编译双屏触控版。第三行制作 SD 卡包并逐项校验，同时生成独立 CIA 需要的 `asset-manifest.json`。
- **SD 卡包**为 `build/full/checks/dual-touch/PGSD_3DS_Dual_Touch_SD.zip`。将 ZIP 内容解压到 SD 卡根目录，保留 `3ds/PGSD_3DS/` 下的程序和 `assets/`，再从 Homebrew Launcher 启动。单独复制 3DSX 会缺少素材。

转换结果和来源报告保存在 `.local/original-full/`。素材未变时，第一行可改用 `.\rebuild-full.ps1` 复用缓存。更换原版版本时，请先备份并移走旧的 `.local/pak/`、`.local/zen/` 和 `.local/original-full/`，再重新生成索引并运行 `-Convert`。

### 5. 制作 512 MB 以内的独立 CIA（可选）

先完成第 4 步的全部命令。另行准备以下本机工具，默认根目录为 `C:\devkitPro\3ds\cia-tools\`。

| 相对路径 | 用途 |
| --- | --- |
| `makerom.exe`、`ctrtool` | Windows 下封装 CIA，WSL 下用可执行的 Linux 版 ctrtool 解包复核 |
| `pycgfx-main/main.py`、`pycgfx-main/cgfx/` | 生成 HOME 菜单横幅，Python 环境需能导入 `gltflib` |
| `audio/grok.c` | 编译 DSP ADPCM 音频编码器 |

```powershell
python -m pip install gltflib==1.0.13
wsl.exe -d Ubuntu -e bash build.sh full touch compact512
python -B tools/cia/compact_audio.py
python -B tools/cia/standalone.py --compact512
python -B tests/cia_modes.py
```

输出为 `build/full/checks/dual-touch/cia/compact512/PGSD_3DS_Compact512.cia`。脚本会核对资源清单、检查体积并读回验证。可用以下命令将成品与**这次构建**的 `verified.json` 比对。不同工具链生成的文件不保证与 Release 逐字节相同。

```powershell
$dir = 'build/full/checks/dual-touch/cia/compact512'
$report = Get-Content -Raw "$dir/verified.json" | ConvertFrom-Json
$cia = Get-Item "$dir/PGSD_3DS_Compact512.cia"
if ($cia.Length -ne $report.bytes -or (Get-FileHash $cia.FullName -Algorithm SHA256).Hash -ne $report.sha256) {
    throw 'CIA verification failed'
}
```

## 常见问题

| 现象 | 检查方法 |
| --- | --- |
| 找不到 `PGSD.usmap` 或属性导出失败 | 确认游戏版本、Marauder 提交和 .NET 10 SDK。查看 `.local/original-full/` 下的 `mappings-report.json`、`cuebuild.log` 和 `cuedump.log`。 |
| 缺少 `fam_data.inc`、`lounge_walkmap.inc` 或 `scene_occlusion.inc` | 三者都来自本地转换。首次请执行第 4 步的 `-Convert`，不要直接调用 `build.sh`。 |
| 独立版提示清单不匹配 | 从第 4 步重新生成同一版本的双屏触控程序和 SD 包，再完成第 5 步。 |
| 想检查转换或运行效果 | 参考[素材核对](tools/inspection/README.md)、[双屏说明](docs/dual-screen.md)和 [CIA 模拟器测试](tools/cia/README.md)。 |

## 无原作素材的原型

配置好基础 Python、GCC 和 3DS 工具链后，在仓库根目录执行 `.\rebuild.ps1`，生成 `build/PGSD_3DS_SD.zip`。原型仅使用上屏和按键，角色与牌面为纯色占位图。参见[原型操作与测试](docs/prototype.md)和[替换自制素材](tools/asset-converters/README.md)。

## 版权与许可

原作由 Alliance Arts 和 WHO YOU 开发，Alliance Arts 发行。PGSD_3DS 是用于学习与技术交流的非官方项目，与原作开发商及发行商无隶属关系。原作程序、美术、模型、音乐、音效和文本等权利归各自权利人所有。

Git 仓库保留源码、测试、文档和转换脚本，不收录原作文件、转换缓存或安装包。请自行准备合法取得且有权使用的原版游戏。请勿上传原版文件、转换素材或转发解压后的 CIA。

[`tools/asset-converters/`](tools/asset-converters/) 中本项目编写的转换代码及配套文档采用 [MIT 许可证](tools/asset-converters/LICENSE)。该许可不涵盖原作素材、转换产物及其他项目代码。第三方工具遵循各自的许可。
