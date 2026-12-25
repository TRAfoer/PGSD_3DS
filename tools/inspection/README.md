# 本机发行包分析

这些脚本用于复核[3DS 转换设计稿](../../docs/3ds-conversion.md)的证据。它们只读访问用户指定的 Steam 安装目录，面向本机 Windows Build 27263398，未做通用 UE 版本适配。遇到版本、布局、压缩方法或校验不符，应先检查输入。请不要把其他来源的不可信容器交给本机原生解码器。

## 复跑

从项目根目录运行以下 PowerShell 命令。本机已准备依赖，重跑会更新 `.local` 中的分析报告。音频检查在项目内使用临时目录，逐条创建临时 UEBA 输入，解码到管道后清除。不会修改 Steam 文件或启动游戏。

```powershell
$game = 'C:\Program Files (x86)\Steam\steamapps\common\PUKEY_GODDESS_SHOT_TRICK'
foreach ($stage in 'pak_inventory','zen_inventory','content_checks','audio_probe','movie_metrics') {
    $extra = @()
    if ($stage -eq 'movie_metrics') { $extra = @('--temporal') }
    & python -B "tools/inspection/$stage.py" $game @extra
    if ($LASTEXITCODE) { throw "Failed at $stage" }
}
```

## 报告索引

| 路径，相对项目根目录 | 用途 |
| --- | --- |
| `.local/pak/summary.json` | 配置、脚本分类、启用数、音视频参数和资产注册表摘要 |
| `.local/pak/files.tsv`、`movies.tsv`、`registry.tsv` | 包内条目、影片属性、资产标签。影视文件用 FilePath 关联，Url 可能指向开发方的构建路径 |
| `.local/zen/summary.json` | 五个容器的 SHA-256、块类型和逻辑大小 |
| `.local/zen/packages.json`、`inventory.csv` | 包名、类、导出对象、名称表、导入列表和体积。包的主要类型只计一次 |
| `.local/zen/checks.json` | 纹理核查、各语言列与文本键统计、同名语音候选、事件对象类和状态包引用 |
| `.local/zen/textures.csv`、`dependencies.csv` | 注册尺寸与实际尺寸对照、依赖关系。import 为导入表项，name_only 仅说明名称表含有这个包路径 |
| `.local/metrics/summary.json`、`movies.tsv` | 影片角落色彩、全轨音量和帧差。只有加上 `--temporal` 时才分析 Fam 全帧 |
| `.local/audio-test/summary.json`、`streams.tsv` | 每个音频对象的实际解码格式、长度和非零样本检查 |

注册表的对象数与包数会不同。例如一个包可以同时包含两个 SoundWave，地图也能同时导出 World 和关卡蓝图。文本、影片和声音统计只表明包内存在这些内容，不证明全部在正式流程可达。报告保存在已忽略的 `.local/`，请勿发布其中的文件或第三方工具。

## 在其他机器上准备环境

本机使用 64 位 Windows、Python 3.12、MinGW-w64 g++ 16.2.0、FFmpeg 与 ffprobe 9.0.2，以及共享 SDK 中的 vgmstream CLI r2168。音频脚本默认从 `C:\devkitPro\3ds\cia-tools\audio\vgmstream-win64.zip` 读取工具，也可用 `--vgmstream` 指定可信的 CLI 压缩包。

- Python 依赖为 `blake3==1.0.12`、`numpy==2.3.5`、`texture2ddecoder==1.0.6`。脚本可从项目根目录下的 `.local/py` 读取 blake3，其他依赖可装在同一 Python 虚拟环境中。
- 本机使用 [kraken-decompressor 0.2.1 的源代码包](https://pypi.org/project/kraken-decompressor/0.2.1/#files)构建本地解码库。源码压缩包的 SHA-256 为 `5f2d289b2c26b7a86439221718d58c732e4a84729a2c0d0ca34c77133b5ff324`。将校验后的源码展开至 `.local/thirdparty/kraken_decompressor-0.2.1/`，确保能直接找到 `kraken.cpp` 和 `kraken.h`。在项目根目录执行 `python -B tools/inspection/local_kraken.py`，生成 `.local/kraken_local.dll`。
- 批量解码时预编译 Python 扩展曾在本机异常退出。现有脚本直接调用单独构建的本地库，并按该版本源文件的 SAFE_SPACE 约定为输出额外预留 64 字节。分析流程不导入同名预编译扩展。
- 第三方源码、动态库及其许可证保留在本地，遵循各自条款。这组分析脚本与未来公开的[素材转换工具](../asset-converters/)分目录维护。
