# CAD Design

[产品总体设计蓝图 V1.1](docs/product/BLUEPRINT.md) · [工作台与平台选型](reports/CAD-Design-Platform-v0.25.pdf) · [总体设计原稿](reports/CAD-Design-Blueprint-V1.0.pdf) · [当前状态](docs/STATUS.md) · [文档中心](docs/README.md) · [历次研究与实测](reports/README.md)

面向机械设计工程师的浏览器 CAD Agent。工程师用三维选择说明对象，用尺寸和约束固定边界，用自然语言委托设计。Agent 自主提出、验证和修改候选。工程师能接手一个局部，换人后仍能继续设计。

**V0.4 在三维工位里试算取轴路径。** [打开路径设计](http://127.0.0.1:7310/?support=1&route=1) · [操作手册](docs/ROUTE.md) · [交接包](docs/evidence/data/v04/route-v04.zip)。先核对并采用检测头 B，输入“净空 1 mm，先查 Ø32 取轴绕让”。可拖动滑杆查看轴件位置，手改首抬和让位量，再比较四段公称扫掠、行程与余量。只查与采用分开。工位仍缺实际抓手、线缆与公差动态验证。

**先看检测头改版。** [打开边界件](http://127.0.0.1:7310/?support=1&head=1) · [按步骤试用](docs/BOUNDARY.md) · [演练包](docs/evidence/data/v03/boundary-v03.zip)。目前只识别本项目登记的两份合成 STEP。旧工位沿用原方盒，可先只查并采用 A，再与 B 比较。接收 B 后保留手改座，同时标明 Ø32 装卸受阻。

**试改两规格支承座。** [打开换型设计](http://127.0.0.1:7310/?support=1)或[阅读操作与边界](docs/SUPPORT.md)。保留 V0.1 的参数化支架、共享实例、拆出检查及独立截面试算。自然语言默认在本地解析。DeepSeek Harness 只做了隔离回放。通用设计、外部 CAD 接管、多人协作与整机交付仍是研发目标。蓝图 V1.1 对应文档基线 v0.25，38 项需求、227 组验收与测试。

## 先试一次改型

已配置的 Windows 工作区可双击 [Start-CAD.cmd](Start-CAD.cmd)，或打开运行中的[本地工作台](http://127.0.0.1:7310/)。新副本先按[开发说明](docs/DEVELOPMENT.md)安装依赖。客户端为 React、TypeScript 和 Three.js，工程服务使用 Python、FastAPI、PostgreSQL 与版本化 S3。原生模型由 SolidCraft 重建，OCCT 另外读取 STEP。

1. 打开 6 mm 的 L 形支架，点 **正对安装面查看**，点击底面并输入「加厚到 8 mm，安装面和两通孔不动」。
2. 对比原版与候选，展开 **几何复核**。采用后重开，分别从 8 试改 7 和 9。可导出原件、交换模型或完整交接包。
3. 从顶栏项目菜单进入[双支架装配](http://127.0.0.1:7310/#pair)、[拆出检查](http://127.0.0.1:7310/?withdraw=1#pair)或[工位截面试算](http://127.0.0.1:7310/?station=1)。退出时双击 [Stop-CAD.cmd](Stop-CAD.cmd)。

[使用手册](docs/WORKBENCH.md) · [环境与测试](docs/DEVELOPMENT.md) · [本轮实测及限制](docs/evidence/EV-0041.md) · [变更与回退](docs/changes/CHG-0028.md)

## 从性能目标推到支承几何

工位的轴高目标是 60 ± 0.10 mm。打开[换型支承座](http://127.0.0.1:7310/?support=1)，输入「偏差改为 ±0.032 mm，先查影响」。先看哪个规格超限，再分别试锁定共角和允许分角。允许分角时生成三维候选，检查小件是否保持原定义。可切换原版、取消、手改、采用和导出。

[截面过关的条件](docs/rules/RULE-0006.md)来自公开演练。模型里实际有安装底面、斜面、退刀槽和成对通孔，工件长度、底座与检测头采用合成边界。尚未验证实际复装精度、抓具与加工能力。

## 下一阶段要回答的问题

从两种轴件、一处检测头和有限的安装条件开始，能否做出总体方案，再把决定定位精度的一段交给另一位工程师继续设计？[阅读任务书](docs/validation/data/blueprint24/brief.md)或[查看主持人的复核方法](docs/validation/TEST-0020.md)。

- 原分组对照 23 份快照，覆盖当时的 35 项需求与 215 组验收及测试。先按风险选择 25 个用例，详见[依据与范围](docs/evidence/EV-0034.md)。
- [总体取舍](docs/decisions/ADR-0016.md)解释了主模型、工程版本、三维选择、手改保护和经验复用之间的分工。
- [两项长期能力](docs/specs/SPEC-0011.md)分别检验缺少先例时能否独立设计，以及能否从经过验证的经历中学习。

## 从手头的任务开始

| 想做什么 | 先读 | 应当得到的结果 |
|---|---|---|
| 接手项目 | [现状与未决问题](docs/STATUS.md) · [产品定义](docs/product/PRD-0001.md) | 分清已确认的方向、正在讨论的方案与已经验证的事实 |
| 提出或修改需求 | [文档驱动工作规范](docs/standards/STD-0001.md) · [模板选择](docs/templates/README.md) | 写清场景、边界、验收条件与影响范围 |
| 决定内核、渲染或 AI 接口 | [系统边界](docs/architecture/ARCH-0001.md) · [专业记录要求](docs/standards/STD-0002.md) | 找到当前决策、数据归属、替代方案与重新评估条件 |
| 评审一次变更 | [追溯矩阵](docs/TRACE.md) · [评审清单](docs/REVIEW.md) | 逐条查到验证结果和未覆盖部分 |
| 让 AI 接手一项工作 | [协作说明](AGENTS.md) | 只读本次任务相关的依据，交付可核查的变更记录 |

完整目录见[文档中心](docs/README.md)。文档目录与原始证据可离线阅读，第三方技术资料通过版本链接查阅。

## 用五分钟走完一个文档示例

> 新供应商把安装柱中心距从 50 mm 改为 52 mm。旧板还能用吗？如果要改，保持外形不变。

1. 先读[变更单](docs/changes/CHG-0002.md)，识别「先检查」和「再试改」是两次不同授权。
2. 打开[功能规格](docs/specs/SPEC-0001.md)，查看哪几个对象能改、什么必须锁定，以及如何撤销。
3. 对照[检查规则](docs/rules/RULE-0001.md)与[数据契约](docs/contracts/CON-0001.md)，确认结果绑定了正确版本。
4. 根据[验证计划](docs/validation/TEST-0001.md)重放样本，核对[实际测量](docs/evidence/EV-0001.md)。
5. 回到[追溯矩阵](docs/TRACE.md)。目前有引擎几何证据，仍缺网页交互、并发改版和撤销的产品证据。

![原版、替换安装柱、改孔后的左孔剖面](docs/evidence/data/fit/SolidCraft-fit.png)

这个例子刻意保留未验证项。日后任何人都可以看出，还差哪些工作才能称为完成。
