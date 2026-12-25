# 原作素材接入与完整模式

2026-12-16 的任务范围已扩展为原作全部美术与声音。当前完整转换结果位于 `.local/original-full/`，完整构建位于 `build/full/`；实现状态和明确缺项见[全部美术与声音还原](full-restoration.md)。本文后半保留早期少量素材试验的复现说明，该试验不代表当前任务已完成。所有产物仅在本地生成和打包，发布按授权状态另行决定；不修改原作安装文件。

## 上屏兼容模式

仅使用上屏，场景和影片占 400×225，下屏保持黑色。所有操作使用实体按键。片头可按 A 或 B 跳过。标题页用方向键上下选择、A 确认，X 进入声音设置，Y 切换静音。菜单保留原控件的图案与文案，目前只实现了部分输入与数据绑定。

漫游时圆盘移动，方向键左右转向，L 和 R 抬头或低头。站在吧台前按 A 进入对局。第一阶段按 A 接受，X 换组。选杯时左右切换，X 查看状态，B 返回，A 确认，Y 沿用框架的查看动作。START 暂停，暂停时 A 或 B 返回，X 退出。完整模式不在原作界面上另画框架按键说明。基础原型的工坊功能仍可通过基础版使用。

## 当前完整模式

```powershell
.\rebuild-full.ps1 -Convert -Package
```

完整模式独立于下述 `build/custom/` 小规模试验。已有完整转换结果时可省略 `-Convert`。旧版缓存需要单独升级立绘时可使用 `-RefreshPortraits`，从相同的源影片与本地高清精灵重新生成。`-RunEmulator` 运行完整模式的模拟器检查；模拟器通过不能替代真机验证，也不能证明全部 UE 材质与 Blueprint 行为已等价恢复。

本地 SD 包为 `build/full/PGSD_3DS_Full_SD.zip`。解压至 SD 根目录后，程序位于 `3ds/PGSD_3DS/PGSD_3DS.3dsx`，流式素材位于同目录的 `assets/`；只复制程序无法加载完整场景和声音。`build/full/asset-manifest.json` 记录包内每项大小与 SHA-256，打包时逐项读回验证。当前不执行上传或发布。

UI、字体、贴图和环境的主要来源报告：

| 路径（相对 `.local/original-full/`） | 当前覆盖及用途 |
| --- | --- |
| `catalog.json` | 原项目 993 张贴图及 34 张 Fab 依赖、9 个数组、527 个精灵、74 个动画；扩展清单另列 15 个未解码 Engine 支持资源 |
| `ui/manifest.json` | 177 张原 UI/卡片/物件图、9 页图集；常用页常驻，其余按需缓存 |
| `ui/widgets/layouts.json` | 100 个原 UMG 静态模板，保留锚点、原矩形、文字和缺项 |
| `ui/runtime/layouts.json` | 实际加载的控件、简体中文、Slot 布局和状态层 |
| `ui/board/layout.json` | 场景中计分板的原始字体、三维挂点和计数行 |
| `ui/images/manifest.json` | 1554 个源资源身份、1027 个按需加载 GPU 图像；精灵别名保留共同源画布 |
| `ui/font-manifest.json` | 原 MiSans 与原字体后备、1361 个代码点的来源与哈希 |
| `scene/materials.json` | 原材质父链、开关、纹理、线性颜色、混合、UV 参数及未转换功能 |
| `scene/shader-evidence/` | 黑色轮廓、遮罩、Engine 黑材质和手术器械灰色等原编译指令证据 |
| `environment/catalog.json` | 4 个原雾预设、80 个灯光组件、5 个项目 Niagara 加 1 个依赖的原参数和编译数据 |
| `lighting/audit.json` | 原配置关闭静态光照；全量导出中没有可归属到游戏实例的烘焙 Lightmap，保留检查范围与证据 |
| `player/catalog.json` | 原玩家 UMG 动画的 6 个数组、149 项源帧映射、35 张透明切片、源定时器与色键指令证据；GPU 缓存 256 KiB |

运行界面已使用原按钮、边框、对白、杯子、数字与原中文字体。源控件布局解析不等于执行所有 UMG Blueprint：静态编译仍有 8 处材质 Brush 使用缺项，涉及 `M_UI_BurnFireField`、`MI_Boot_Fam_ChromaKey`、`BaseM_T2DArrayAnimation` 和 `M_EventScript`；这些需要粒子、数组或影片运行层。实际动态 HUD 与剧情表现由对应运行模块组合，未实现项保留在报告中。

完整贴图和图像清单不要求全部同时进入 3DS 内存。通用图片仅缓存两张，静态 UMG 页面仅缓存两页；原文件与来源证据不跟随运行时资源白名单顺带打包。完整效果仍受固定管线材质、雾的高度近似、Niagara 未执行和真机未测等明确限制，详见完整还原文档。

## 早期少量素材试验的构建与运行

本机已具备转换依赖和解码工具。在项目根目录运行：

```powershell
.\rebuild.ps1 -OriginalGame 'C:\Program Files (x86)\Steam\steamapps\common\PUKEY_GODDESS_SHOT_TRICK' -AssetSlice -RunEmulator
```

转换后的 PNG、音频及来源报告在 `.local/original-assets/`；可运行程序在 `build/custom/PGSD_3DS.3dsx`，SD 卡包在 `build/custom/PGSD_3DS_SD.zip`。模拟器直接打开前者即可，进入大厅后按 A 开局。

素材转换完成后，可以使用 `.\rebuild.ps1 -AssetDir .local/original-assets -RunEmulator` 复用结果。运行 `.\rebuild.ps1` 构建独立的默认占位素材版。两个版本共用原型的存档格式与 SD 路径。

新机器需要 Python、Pillow、NumPy、texture2ddecoder、blake3、FFmpeg、vgmstream 和本机 Kraken 解码库；版本和准备方式见[本机分析工具](../tools/inspection/README.md)。默认占位构建无需原作、容器解析依赖或解码器。

## 早期试验已接入内容

| 内容 | 来源与转换 | 运行方式 |
| --- | --- | --- |
| 待机 | `T_FAM_STANDBY_A_TYPEA_01`，24 帧 | 循环播放 |
| 举杯 | `T_FAM_CHEERS_A_TYPEA`，12 帧 | 揭晓时从第一帧播放，末帧保持 |
| 梵获胜 | `T_FAM_WIN_A_TYPEB`，6 帧 | 玩家失败时播放 |
| 梵结算反应 | `T_FAM_RESULT_A_TYPEA_02`，7 帧 | 玩家胜利或平局时播放 |
| 音效 | FocusButton、ClickButton、BottleChange、TrickCardServe、CheersReaction、GainCoins、LoseCoins、CancelSelected、Error | 映射到现有九个操作提示 |
| 音乐 | `bgm020-1` 的 32 秒节选 | 0.25 秒交叉淡化，循环播放 |
| 启动图标 | `Bacchus_GUI_10_CoinFlip_coin_back` | 保持比例缩至 48×48 |

角色影片先转为 640×360、12 fps，再去绿幕和边缘溢色。所有片段使用共同裁切框，等比缩放到 120×108 的透明画布，避免切换动作时缩放跳变。49 张帧图与中文界面一起编成图集；运行时只切换精灵，不解码 MP4、不逐帧读卡。暂停冻结动作计时，跳过揭晓仍由原有回合逻辑决定结算。

音频库为 1,735,512 字节，采用现有 22050 Hz 单声道 PCM16 格式。音乐为短循环实验，并非整曲移植。音效和动作按名称映射到原型状态，尚未校准原作的精确触发顺序。

本次保留原型的咖啡馆几何、杯子、数字界面、对白与临时规则。原作场景网格、完整影片、配音、口型与剧情脚本仍待后续接入。

## 来源与校验

`character-report.json`、`audio-report.json` 和 `texture-report.json` 保存源资源路径、容器或块校验值、转换参数与输出 SHA-256。读取 Pak 数据时核对存储 SHA-1，IoStore 读取时核对块 BLAKE3。转换器直接读取安装目录，无需先生成分析报告。

实际素材位于已忽略的 `.local/` 和 `build/custom/`。RomFS 仅嵌入生成的 `ui.t3x` 与 `audio/lounge.bin`，来源报告、原始 MP4、容器和解码器不会被顺带装入程序。`build/custom/manifest.json` 记录最终程序和压缩包的大小及 SHA-256。

## 本机验证

主机端回合、漫游、存档测试和 30 项素材测试通过。旧款 3DS 配置的 Azahar 已通过两轮操作、DSP 不可用、四轮整局、暂停与静音、暂离与恢复、升级及存档恢复测试。额外的 `tests/original_flow.py` 对渲染截图确认待机与举杯确实换帧、暂停期间角色区域不变、终局切换结算反应。

原作素材版的固定种子测试在开始和 10 秒采样时均剩余 25,081,984 字节线性内存、5,254,656 字节显存，未记录访存故障。尚未进行真机测试，模拟器结果不能作为真机帧率或音频连续性的结论。
