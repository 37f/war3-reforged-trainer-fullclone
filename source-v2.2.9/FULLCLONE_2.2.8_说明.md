# 魔兽争霸 III 修改器 v2.2.8 FullClone R37

将上一版 R36 的累计功能迁到原作者 v2.2.8 源码，支持经典版 1.29.2.9231 和重制版 3.0+。连接时检测当前游戏版本，选错版本会提示并自动切换，检测到其他版本会显示「游戏不支持」。

## 作者 v2.2.8 更新

- 「3.0 扩展 → 补齐战役／地图背包定义」增加「补齐背包，并给旧装备随机分配部位」。同一处理副本里的同一装备 ID 各章共用一个部位。处理会跳过识别出的任务物品、消耗品、脚本引用物品，并记录分配及跳过结果。
- 新增「秒杀选中单位」全局快捷键 Ctrl+Shift+K，默认不勾选。原作者 69 项快捷键与扩展 9 项在重制版供同一面板使用。

## FullClone 累计功能

- 经典版也可在「大象 → 全局快捷键 → 单位与战斗」启用 Ctrl+Shift+K「秒杀选中单位」。该项默认关闭，游戏内按键需同时开启全局快捷键总开关。
- 经典版包括大象功能、队伍与玩家、选区读取和批量操作、复制与替换、资源和单位属性，以及对应的快捷键。经典版界面自动隐藏 3.0 专属栏目。
- 两版支持按当前地图读取自定义地图数据和任务。自定义物品、技能、单位、科技可从详情页直接操作。任务分析支持 JASS 和 Lua。经典版任务目前读取地图脚本中的任务说明和条件。
- 队伍和玩家名、目标下拉框及选中玩家队伍读取沿用同一地图的信息。在大象功能开启每秒监视后，切走页面暂停，回到页面恢复上次勾选状态。
- 保留外交模板拖放及恢复、操作历史和撤销、英雄技能交换与恢复、仅本方的实验性 AI 托管，以及旧版界面和 1.0.19 布局切换。
- 前一版的具体功能和操作说明见 [R36 使用说明](FULLCLONE_2.2.7_说明.md) 和 [R36 更新记录](R36_CHANGELOG_ZH.md)。

## 构建

需要 Windows x64、Python 3.12 和 Node.js 22。源码包含构建好的前端及 FullClone 桥接组件。将 --from-file 后面的原版 EXE 路径换成本地实际位置。修改过前端时，在打包前运行 `npm ci --prefix frontend` 和 `npm run build --prefix frontend`。

```powershell
python -m pip install -r requirements-build.txt
python tools/prepare_build_baseline_228.py --from-file 'War3ReforgedTrainer-v2.2.8-697CB3DF0705.exe'
python tools/build_fullclone_release_228.py --bridge-image tools/war3_bridge_24268.dll
python tools/build_fullclone_release_228.py --verify-only
```

构建结果位于 `dist-2.2.8-fullclone-r37-verified`。
