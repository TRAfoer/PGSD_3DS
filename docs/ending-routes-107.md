# 3DS 1.0.7 全结局路线核对

按原作 AchieveEnding 编号排列。时间取自《酒鬼女神的酒诡》全结局攻略与完整展示，指相关讲解或画面附近。攻略里的「坏结局 2」等序号按视频顺序排列，与游戏内部编号不同。视频作者的攻略文字用来定位条件，解说、表情包、水印、剪辑与代录内容不作为脚本判定依据。

## 可达性结论

11 个结局、13 条路径全部从空存档走到结局并成功读回对应记录。「心生地狱」和「为地狱干杯」各走了两条路径。不同路径使用独立存档，不能据此推断一个周目能集齐全部结局。

| ID | 结局与本机日志 | 攻略位置 | 3DS 版达成方式 |
|---|---|---|---|
| 1 | [永劫沉沦](../build/full/checks/ending-routes/01.log) | 00:10 | 进入败北判定前，蜡烛已为 0。初始三支蜡烛且未补充时，第 4 次败北触发。 |
| 2 | [为你沉醉](../build/full/checks/ending-routes/02.log) | 02:40 | 剧情等级 3 起，玩家未醉倒，梵达到上限加 10 并败北。到吧台后的铁门选「进入房间」，同周目第 3 次触发。同周目不重复。 |
| 3 | [重见繁星](../build/full/checks/ending-routes/03.log) | 06:10 | 等级 3 第 3 胜归还双钥匙，坐下选「想开门」，受诅咒之魂不足三种。 |
| 4 | [极寒冰狱](../build/full/checks/ending-routes/04.log) | 04:45 | 分三次败北到达厕所，在镜子处依次交易受诅咒之魂Ⅰ、Ⅱ、Ⅲ。持双钥匙选「想开门」。单纯败北三次不够。 |
| 5 | [甜心已死](../build/full/checks/ending-routes/05.log) | 01:04 | 仍有蜡烛，玩家超醉败北。进厕所时决定是否失足，从厕所开门回酒吧时播放。读档沿用本次结果。 |
| 6 | [自我亵渎](../build/full/checks/ending-routes/06.log) | 02:08 | 同一场对战累计使用「冷静」3 次，第三次生效后进入选杯时触发。取消不计。测试中上限依次为 13、10、7，随后酒牌演出显示 0 / 0。 |
| 7 | [潘多拉魔盒](../build/full/checks/ending-routes/07.log) | 03:20–04:00 | 在第 1 或第 2 次过夜后的早晨查看房内画作，败北后查看厕所画作，再在酒吧盔甲旁查看第三幅并确认。只在非挑战模式且存档尚未达成该结局时触发。 |
| 8 | [心生地狱，无碎片](../build/full/checks/ending-routes/08.log) · [有碎片](../build/full/checks/ending-routes/12.log) | 08:04、09:18 | 持双钥匙选「想封闭地狱」。没有女神碎片时要曾经达成 3 且本周目尚未达成 8，测试用「重见繁星」后继续。持有碎片时选「畏惧现实的痛苦」。 |
| 9 | [女神重临](../build/full/checks/ending-routes/09.log) | 09:26、10:58 | 持有双钥匙和女神碎片，选「想封闭地狱」及「吞下现实的痛苦」。等级 4 第 3 胜选左杯「封闭地狱」并确认。 |
| 10 | [失乐园](../build/full/checks/ending-routes/10.log) | 11:52 | 同 9，最终选右杯「继续干杯」并确认。 |
| 11 | [为地狱干杯，金币跳关](../build/full/checks/ending-routes/11.log) · [全程不跳关](../build/full/checks/ending-routes/13.log) | 12:49–13:35 | 在「地狱的99场对决」赢下第 99 场。测试分别完成 24 胜加 75 次跳过、99 胜且不跳过，末场都实际结算获胜。 |

## 容易遗漏的前置条件

- 等级 1、2 各取得三胜后，分别在固定探索点取得银钥匙和金钥匙，再回吧台推进。进入等级 3 后会暂时失去双钥匙，直到该等级第三胜。开门分支检查本周目是否已达成对应的 3 或 4。
- 第一次过夜会解锁色欲之魂的出现资格。通过酒馆灵魂交易获得「色欲之魂Ⅰ」，喝到对应的特殊酒后拿到「呕吐之吻」，达到使用要求后出牌，赢下该场并拾取女神碎片。原作胜利脚本明确不要求吻是致胜一击，也不要求这次胜利是超醉。攻略把碎片俗称为第三把钥匙。
- 攻略先达成「失乐园」才出现挑战入口。3DS 版依照项目约定从标题直接开放 99 场，使用独立存档。未改这个差异。

## 证据和不确定性

- [解包规则 DA_MainGameRule](../.local/original-full/properties/de8e15cc907f7028.json) 明列 EscapeSpecialSouls 的三个 ID、SelfDestructTrick 对应的 0003 和 SelfDestructUseCount 的 3。[选杯脚本](../.local/original-full/events/scripts/42886f74982119f8.json) 检查 TrickOveruse。[房间脚本](../.local/original-full/events/scripts/06803150cfe3fba9.json) 在 RecordOneNight 前检查 OneNightEnding，并记录 LustSoul 资格。
- [胜利脚本](../.local/original-full/events/scripts/d5c7383501ef7b81.json) 的旧注释还提过用吻终结对战才能回房。[房门脚本](../.local/original-full/events/scripts/04ef8029d12e7dce.json) 则说明等级 3 起超醉胜利就可进房。强制先用吻会和首次过夜才解锁色欲之魂形成循环。3DS 采用后者。解包蓝图函数表、条件节点和数据资产未完整暴露原生判定函数及全部默认值。
- [厕所返回脚本](../.local/original-full/events/scripts/226303470e30ef0b.json) 注释给出的首次失足概率为 50%，达成后为 5%。视频确认首次约一半且之后降低。3DS 玩家超醉门槛采用上限加 10，仍无法凭蓝图确认原生比较式和 5% 的实际默认值。
- [双钥匙脚本](../.local/original-full/events/scripts/b67f734e00e31534.json) 决定哪些选项出现。[回忆](../.local/original-full/events/scripts/f31402592c7f6d90.json) 与[等级推进](../.local/original-full/events/scripts/4d59bedc6a1e3de9.json) 决定是否进入等级 4。最终[双杯脚本](../.local/original-full/events/scripts/56bb6bfeed390f2c.json) 左右对应酒 ID 30、40。

## 复测方法

运行 `python -B tests/story_flow_test.py --routes`。每条路线在独立临时目录启动，测试序号 12 和 13 分别为 8 和 11 的第二种走法。日志写入 `build/full/checks/ending-routes`。

[测试驱动](../tests/ending_routes.inc) 固定初始随机种子，以正式事件脚本、发牌、出牌、酒杯结算、交易和存档代码推进。选杯策略读取隐藏杯位，并在回合副本上预测梵会选哪一杯。它只对实际回合提交游戏允许的操作。测试直接调用探索交互，模拟离开房间和菜单确认，不模拟每步走位、触摸命中或 GPU 渲染。覆盖路线可达性，不衡量难度或随机概率。另有 [Azahar 房门验证](../tests/ending_room.py) 覆盖从吧台走到房门、按键和触屏跳过。
