# PGSD_3DS

[《酒鬼女神的酒诡》3DS 转换设计稿](docs/3ds-conversion.md) · [本机分析与复核方法](tools/inspection/README.md)

## 3DS 上屏兼容模式

默认兼容版仅在上屏绘制。下屏保持黑色，触摸输入停用。基础原型支持从 3D 咖啡馆进入牌桌、工坊或礼盒区，可用按键选杯、暂离对局、领取奖励和升级。星点、升级和胜场自动存档。角色和牌面使用纯色占位图，基础版本无需原游戏文件。

完整素材运行版输出到 `build/full/`，转换资源与来源报告保留在 `.local/original-full/`。剧情和「地狱的99场对决」使用独立的双槽存档。标题第三项可进入挑战。新开挑战时按住 L 确认可启用困难倍率。选酒时左右切换手势，A 确认，X 快速更改。详见[事件流程、操作及还原范围](docs/full-restoration.md#剧情和挑战)。

素材版按 START 暂停，十字键移动，A 确认，B 返回。详见[菜单和音量操作](docs/full-restoration.md#十字键菜单)。可选的[双屏菜单版](docs/dual-screen.md)把标题、暂停和设置放到下屏，菜单打开时压暗上屏。两个版本共用存档格式和实体按键。

在 Windows PowerShell 运行 `.\rebuild.ps1` 可生成 `build/PGSD_3DS_SD.zip`。详见[操作、构建与测试说明](docs/prototype.md)及[素材替换说明](tools/asset-converters/README.md)。

本机原作素材版可运行 `.\rebuild.ps1 -OriginalGame 'C:\Program Files (x86)\Steam\steamapps\common\PUKEY_GODDESS_SHOT_TRICK' -RunEmulator`。

已转换后使用 `.\rebuild-full.ps1 -RunEmulator -Package` 重建并验证本地完整素材包。旧版素材首次升级立绘可加 `-RefreshPortraits`，只重新转换角色影片与精灵。发布仍按授权状态决定。

## Git 与本机素材

仓库保留源码、测试、文档和[转换脚本](tools/asset-converters/)。请将游戏输入和提取结果放在 `.local/` 下。原作文件、转换产物、宣传图片和视频、安装包均不入库。提交前请用 `git diff --cached --stat` 检查暂存内容，尤其是导出的文本与数据表。

首次构建完整素材版时，按[本机分析与复核方法](tools/inspection/README.md)准备依赖，再运行 `.\rebuild-full.ps1 -Convert -OriginalGame '<游戏安装目录>'`。脚本使用本机素材生成 `source/fam_data.inc`、`source/lounge_walkmap.inc` 和 `source/scene_occlusion.inc`，这三份文件由 Git 忽略。生成地图还需 Python 的 NumPy 和 OpenCV。已有完整转换目录时，运行 `.\rebuild-full.ps1` 可补齐缺失的文件。

## 学习与交流声明

我们开发 PGSD_3DS 仅为学习 Nintendo 3DS 游戏开发技术，并与其他开发者分享素材格式转换、双屏显示和掌机性能优化方面的实践经验。

## 免责声明

PGSD_3DS 是独立开发的非官方项目。**我们不拥有原游戏的任何版权。** 原游戏的程序、美术、模型、音乐、音效、文本等内容的版权均归各自权利人所有。本项目不代表原游戏的开发商、发行商或其他权利人。

本项目不提供原游戏或其素材的下载。使用转换工具时，请自行准备合法取得且有权使用的素材。学习与交流的目的不能替代所需的授权。未经许可，请勿上传或分发原游戏素材，也请勿分享含有这些素材的转换文件或安装包。

## 素材转换工具的开源范围

我们将把自行编写的**全部素材转换代码**放在 [`tools/asset-converters/`](tools/asset-converters/) 目录下，并以 [MIT 许可证](tools/asset-converters/LICENSE) 在 GitHub 上公开。

该许可证仅适用于我们编写的素材转换代码及其配套文档。使用者可按许可证条款使用、修改和分发这些代码，包括用于商业用途。复制或分发全部代码或其实质性部分时，请保留版权声明和许可声明。

原游戏素材即使经过格式转换，也不在本项目的 MIT 授权范围内。本项目其他代码的授权另行说明，第三方组件遵循各自的许可证。
