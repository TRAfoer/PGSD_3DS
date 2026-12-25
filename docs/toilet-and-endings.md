# 厕所演出与结局条件核对

依据工作区的原作事件、关卡序列、中文文本、规则表和 Compact512 的回读资源。没有原作这段实录。下文将脚本明确执行的动作与注释中的设计值分开。含结局剧透。

## 败北后进入厕所

仍有蜡烛时，`CS_Battle_Lose` 暗转并进入败北探索。新进入与继续存档走不同流程。[CS_Search_StartFromLose](../.local/original-full/events/scripts/7e2474c6b71b6261.json) 要求新进入时撤下对战灯光和雾，切到探索照明，等待 0.3 秒，再播放 [LS_PukePlayer](../.local/original-full/properties/8f0c6b4e83d21b7d.json)。该序列含相机变换、手持抖动、淡出、音轨和事件轨。按每秒 24000 个时间单位换算如下。

| 相对序列开始 | 演出 |
|---|---|
| 0–0.50 秒 | 从黑场亮起，镜头朝下约 46°。 |
| 2.00–2.37 秒 | 镜头向前俯冲，下降约 87.5 厘米，俯角增至约 66°。 |
| 2.067–6.15 秒 | 播放独立音效 `PlayerVomit_Toilet`。 |
| 2.067–2.333 秒 | 快速转黑，至 5.033 秒保持全黑。 |
| 4.50–6.00 秒 | 镜头抬至仰角 20°，5.033–6.033 秒画面重新亮起。 |
| 6.35 秒 | 触发一次 `SequenceEvent`。脚本提到骷髅和蜡烛熄灭，尚未核实回调体，不将此时刻直接认定为灭烛帧。 |
| 9–10 秒 | 转黑，结束后显示成长页。确认后加载败北探索雾，0.5 秒亮起。 |

从探索存档继续时跳过序列、音效及成长页，由 `CS_Search_Continue` 负责一次淡入，不再次扣命。

1.0.5 已接入上述序列、音效、剩余蜡烛和成长页。灭烛暂设在 6.35 秒，镜头抖动用 3DS 端近似。新败北与读档分别测试，读档不会重播或再扣命。

1.0.6 修正了厕所里重叠的两排骷髅。原先默认加载的 Light_Search 与脚本要求的 Light_Search_Backup 各含三颗 Bone_1，纵向相差 20 厘米。新进入与继续存档均只启用后一组。按蜡烛芯位置校正火焰精灵的支点，扣除的那一支在第 6.35 秒开始播放 PF_FIRE_A_TYPEB_OUT，27 帧以 24 fps 播放，剩余火焰保持循环。

## 从厕所回酒吧

[CS_Search_DoorToBar](../.local/original-full/events/scripts/226303470e30ef0b.json) 先开门并暗转 0.5 秒。普通上楼片为 139 帧、30 fps，约 4.63 秒。失足时改播 270 帧、30 fps 的 9 秒影片。两段都是独立的画面和音效，原作把音效延后 0.2 秒以等首帧。普通分支在影片启动约 3.1 秒时起音乐，约 4.2 秒时传送，约 5.2 秒时开酒吧门，再按扣命后的剩余蜡烛数播放梵的欢迎台词。

1.0.5 在 400×225 的影片区域显示两段视频。影片位于场景黑幕前，首帧预留 0.2 秒，播完立即释放视频层。失足后红字等待确认，随后梵的两句台词在黑幕上显示。普通上楼回到酒吧，失足路线进入结局 5。

## 全部结局

编号取自 `AchieveEnding`，名称取自 [简体中文表](../.local/original-full/events/text-zh-hans.json)。1.0.5 的事件脚本测试覆盖以下 11 个结局。测试使用独立存档和指定的战斗结果，画面和声音另行验证。

| ID | 结局 | 原作条件与关键入口 |
|---|---|---|
| 1 | 永劫沉沦 | 无剩余蜡烛时再次败北，死亡事件后运行 [GameOver](../.local/original-full/events/scripts/ffbb90fc798f8110.json)。 |
| 2 | 为你沉醉 | 剧情 LEVEL 3 及以上，梵超醉败退回房后选「进入房间」。[房间事件](../.local/original-full/events/scripts/06803150cfe3fba9.json) 注释写明首次为同周目第 3 次，计数前检查，同周目不重复。 |
| 3 | 重见繁星 | 双钥匙对话选「想开门」，受诅咒之魂Ⅰ、Ⅱ、Ⅲ没有集齐。[开门分支](../.local/original-full/events/scripts/fa5b7cd8d36db696.json) |
| 4 | 极寒冰狱 | 同一个「想开门」，集齐受诅咒之魂Ⅰ、Ⅱ、Ⅲ。规则表对应 `Ice01/02/03`。 |
| 5 | 甜心已死 | 玩家超醉败北后从厕所回酒吧，命中 `TripDeath` 时替换上楼片，显示死亡文字并进[失足结局](../.local/original-full/events/scripts/e163b85aa305c01d.json)。 |
| 6 | 自我亵渎 | 同一场对战使用 3 次「冷静」后，在[进入选杯时](../.local/original-full/events/scripts/42886f74982119f8.json)触发。规则表指定牌 0003。 |
| 7 | 潘多拉魔盒 | 非 99 场模式，依次查看[梵房间](../.local/original-full/events/scripts/588efb0364ed5367.json)、[厕所](../.local/original-full/events/scripts/97f30a1f53cff36e.json)、[酒吧盔甲旁](../.local/original-full/events/scripts/5115d4d98f2d939f.json)的画。存档未达成 ID 7 时，第三幅画的对话框按 OK。 |
| 8 | 心生地狱 | 选「想封闭地狱」。[回忆时](../.local/original-full/events/scripts/f31402592c7f6d90.json)没有女神碎片，或持有碎片但选择[「畏惧现实的痛苦」](../.local/original-full/events/scripts/4d59bedc6a1e3de9.json)。 |
| 9 | 女神重临 | LEVEL 4 第 3 胜后，[最终选杯](../.local/original-full/events/scripts/56bb6bfeed390f2c.json)选左杯「封闭地狱」并确认。内部酒 ID 30。 |
| 10 | 失乐园 | 同一处选右杯「继续干杯」并确认。内部酒 ID 40。两杯都隐藏酒种，取消确认可重选。 |
| 11 | 为地狱干杯 | LEVEL 5 挑战胜场进度达到 99，进入[挑战结局](../.local/original-full/events/scripts/15ad7e7a73bc27c2.json)。 |

### 主线的前置条件

- LEVEL 3 第 3 胜触发[归还金银钥匙](../.local/original-full/events/scripts/145da869680dad51.json)。之后在吧台凳对话检查两把钥匙，持有期间可再谈。进入 [EVE_120](../.local/original-full/events/scripts/b67f734e00e31534.json) 时会按本周目是否已达成即将前往的 ID 3 或 4 决定是否显示「想开门」。
- 有女神碎片就显示「想封闭地狱」。无碎片时须曾达成 ID 3 且本周目尚未达成 ID 8。持有碎片并选「吞下现实的痛苦」才会执行 `ApproveLevelAdvance`。随后的「我没事」和「是在硬撑」只改变台词。
- [胜利脚本](../.local/original-full/events/scripts/d5c7383501ef7b81.json)说明本场用过「呕吐之吻」并获胜即可触发[碎片掉落与拾取](../.local/original-full/events/scripts/a06f098605a88c52.json)，不要求最后一击或超醉。1.0.5 支持碎片拾取、双钥匙归还和 LEVEL 4 转场。旧档若已在 LEVEL 3 达到三胜却没有双钥匙，下一胜可补领。
- [房门脚本](../.local/original-full/events/scripts/04ef8029d12e7dce.json)和胜利脚本注明梵超醉为醉酒度达到上限加 10。楼梯失足的玩家判定由原生条件处理，不能直接据此断定玩家也用同一比较式。
- 回酒吧脚本注释给出的失足概率为首次达成前 50%、达成后 5%。结局脚本另写过暂定 1%。[游戏规则导出](../.local/original-full/properties/de8e15cc907f7028.json)未列出两个概率的运行时默认值，不能将注释当作已验证常量。过夜次数同样依据脚本注释。
- [离开房间脚本](../.local/original-full/events/scripts/e532633c519473a8.json)明确说明 ID 7 触发点已移到酒吧画作的确认框。旧资料脚本中的离开房间触发说明已过时。

## 移植取值与验证范围

- 失足暂用玩家醉酒度达到上限加 10 作为门槛，采纳回程脚本的 50% 和 5%。只在败北进入厕所时判定一次，写入探索检查点。继续读档时沿用判定，达成后清除待触发状态。过夜采用同周目第 3 次。以上取值仍待原版实测。
- 存档兼容 PGSTORY1 至 PGSTORY3，新增的本周目结局位和过夜计数由 PGSTORY4 保存。需要重试时，经标题的继续入口恢复相应检查点。旧档缺少的本周目历史无法回推。
- 梵喝到 4 点及以上触发强饮酒反应，结算时双方任一达到 4 点触发强反应。99 场内部等级 3 的强结算采用录像第 18 场观察到的反应，其他场次仍待核对。醉酒水波从 T_WaterNormal 取样，在 12×20 网格上近似，两眼使用同一个动画时钟。
- [剧情测试](../tests/story_flow_test.c)检查分支与存档。[楼梯测试](../tests/staircase_flow.py)使用隔离的厕所存档分别验证正常回程和已判定失足的路线，不能用于测量失足概率。片尾排版、受限于双屏的拾取和最终选择界面采用 3DS 布局。
