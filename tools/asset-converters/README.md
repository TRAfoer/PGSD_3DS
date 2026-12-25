# 替换界面占位图

默认构建使用纯色占位图。要替换图片，请把自制或已获授权的 PNG 放在一个本机目录下，在项目根目录用 PowerShell 构建。下例的 `myfolder` 可以换成实际路径。

```powershell
.\rebuild.ps1 -AssetDir 'myfolder'
```

自定义构建输出到 `build/custom/`。不传 `-AssetDir` 即可重新构建默认版本。若素材不宜进入 Git，建议放在项目的 `.local/` 下。请根据素材授权范围决定能否分享生成的安装包。

本机原作全部素材的转换入口为 `rebuild-full.ps1 -Convert -RunEmulator -Package`，也可使用 `rebuild.ps1 -OriginalGame <安装目录> -RunEmulator`。场景、UI、声音、影片和来源报告见[完整还原状态](../../docs/full-restoration.md)。下述单图替换和 [original.py](original.py) 是早期少量素材试验，需显式 `-AssetSlice`；不能代表全部美术还原。转换代码复用 `tools/inspection/` 的本机容器读取器，依赖与解码器准备方式见该目录说明。

| 文件名 | 用途 | 输入尺寸（宽 × 高） |
| --- | --- | --- |
| `OPPONENT.png` | 通用对手图 | 最大 88 × 78 |
| `PORTRAIT_IDLE.png`、`PORTRAIT_ACTION.png`、`PORTRAIT_END.png` | 分别用于待机、动作和终局 | 最大 88 × 78 |
| `FACE.png`、`HIDDEN.png`、`ACTIVE.png` | 杯位的公开、隐藏和聚焦状态 | 最大 96 × 96 |
| `OWN.png`、`OTHER.png`、`UNUSED.png` | 玩家选中、对手选中和剩余的杯位 | 最大 96 × 96 |
| `ICON.png` | 启动图标 | 必须为 48 × 48 |

**所有图片均可单独替换。** 只放一张 `OPPONENT.png` 即可共用三个状态。再放入 `PORTRAIT_END.png` 时，只有终局使用它。未提供的状态先取通用对手图，缺少通用图时使用默认色。角色和杯位会缩放至表中的最大尺寸，建议按显示比例制作，必要时加透明留白。

每张图片须为单帧 PNG，大小不超过 1 MiB。加载器仅按[清单](slots.json)读取目录顶层的同名文件，保留透明度，忽略其他名称和子目录。遇到同名链接、格式损坏或尺寸不符时会报错。占位图默认是 16 × 16，图标为 48 × 48。

可选的 `animations.json` 使用版本 1，包含 `IDLE`、`CHEERS`、`WIN`、`LOSE` 四个片段。每个片段提供 `frame_ms`、`loop` 和 `frames` 文件名数组。帧名须为 `ANIM_状态_000.png` 形式，尺寸为 120×108。每段 1 至 32 帧，合计不超过 64 帧；整个图集还需能装入 1024×1024，过大的集合会在构建时拒绝。没有动画清单时沿用静态 PNG。

可选的 `audio/lounge.bin` 可替换整个音频库，格式为 `LOUNGE01`、22050 Hz 单声道 PCM16，依次为 `source/audio.h` 的九个音效和循环音乐。每条样本数须为 16 的倍数，整个库不超过 2,000,000 字节。构建时校验文件头、条目长度和总大小；没有该文件时使用合成音频。

在项目根目录运行 `python -B tests/slots_test.py -v` 可用纯色测试图检查加载与回退规则。加载器需要 Pillow。工具代码及配套说明采用 [MIT 许可证](LICENSE)，不授予输入图片的使用权。
