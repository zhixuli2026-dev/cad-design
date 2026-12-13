# CAD Design

[研究报告与实测附件](reports/README.md) · [文档中心](docs/README.md) · [当前状态](docs/STATUS.md)

面向机械设计工程师的本地网页 CAD Agent。工程师用三维点选确定对象，用尺寸和约束表达精确关系，用自然语言说明目的。Agent 提出可编辑的方案，工程师在模型上复核后决定是否采用。

**自主机械设计推理 v0.22**　[打开评审稿](reports/CAD-Design-Reasoning-v0.22.pdf)或[阅读产品方案](docs/specs/SPEC-0018.md)。一件合格、一件超差，三组读数却完全相同。AI 应先查什么，又该怎样改案？参阅[检具计算](docs/evidence/EV-0029.md)、[反例与双头设备](docs/evidence/EV-0030.md)和[独立验证计划](docs/validation/TEST-0018.md)。研究只包含资料核对和合成试验。

**CAD Agent 核心架构 v0.21**　[打开评审稿](reports/CAD-Design-Architecture-v0.21.pdf)或[阅读产品规格](docs/specs/SPEC-0017.md)。同一处改件可能涉及 1、36 或 108 个位置。跨月重开时，哪些设计判断仍有效？参阅[两套装配实测](docs/evidence/EV-0026.md)、[中断与经验试算](docs/evidence/EV-0027.md)和[验证计划](docs/validation/TEST-0017.md)。产品未实现。

**机械设计细节与专业判断 v0.20**　[打开评审稿](reports/CAD-Design-Detail-v0.20.pdf)或[查看产品规格](docs/specs/SPEC-0016.md)。四孔都能穿过，为什么换件后未必能复位？参阅[数模核对与尺寸链](docs/evidence/EV-0024.md)、[独立任务](docs/validation/data/detail20/brief.md)及[同行评审方案](docs/validation/TEST-0016.md)。尚未完成产品和实物验证。

**从边界件构思结构 v0.19**　[打开评审稿](reports/CAD-Design-Creation-v0.19.pdf)或[查看产品方案](docs/specs/SPEC-0015.md)。为什么再加一条腿可能让检测头偏得更多？从[分段委托](docs/validation/data/creation19/brief.md)读起，或看[支架计算与反例](docs/evidence/EV-0022.md)。这是有限候选的离线探索，未验证产品自主设计能力。

**机械空间认知 v0.18**　[打开评审稿](reports/CAD-Design-Spatial-v0.18.pdf)或[查看产品方案](docs/specs/SPEC-0014.md)。同名手柄的网页与 STEP 孔内材料不同，界面锁定也未必说明机构已过死点。可查看[真实文件复测](docs/evidence/EV-0019.md)、[机构与载荷推演](docs/evidence/EV-0020.md)或[先独立读题](docs/validation/data/spatial18/brief.md)。结论不代表已实现自动识别。

**自主机械设计 v0.17**　[打开评审稿](reports/CAD-Design-Engine-v0.17.pdf)，或从[产品设计](docs/specs/SPEC-0013.md)读起。用[支架实测](docs/evidence/EV-0016.md)核对参数是否改到了目标，用[检测工位换型](docs/evidence/EV-0017.md)讨论何时改结构、换工艺或调整分工。实测仅覆盖 SolidCraft 组件，其余为离线研究和技术提案。

**工作台设计 v0.16**　[打开可点击评审稿](reports/CAD-Design-Workbench-v0.16.pdf)，从一项预取路径修改出发，看工程师怎样保留部分方案、直接接手、处理同事改版并交接。另有[完整规格](docs/specs/SPEC-0012.md)、[独立任务单](docs/validation/data/workbench16/brief.md)和[复算记录](docs/evidence/EV-0014.md)。当前为交互提案，尚未开发。

**两项长期必需能力**　[自主积累工程经验与自主设计判断](docs/specs/SPEC-0011.md)。AI 在获准使用的工程活动中主动总结和纠错。面对新问题，即使没有先例或旧经验不适用，也能依据当前工程作出判断。两种能力[分别验证](docs/validation/TEST-0011.md)。

**当前处于产品与技术规划阶段。** 仓库包含文档、验证样本和研究记录。产品程序、自动检查与发布流程尚未实现。首个贯穿示例采用双孔安装板，便于核对每项要求能否被验证。

**AI 怎样决定下一步**　[知识、经验与通用流程](docs/specs/SPEC-0010.md)说明同一装配上，尺寸查询、现场调查与局部改型可以从完全不同的地方开始。工程师确定方向与边界，AI 负责按当前情境分析和调整计划。案例仅用于评审。

**AI 怎样提出不同的机械方案**　从[跨工位移载任务](docs/specs/SPEC-0009.md)看何时改动作、换机构或反求尺寸。[研究依据](docs/evidence/EV-0010.md)与[离线复算](docs/evidence/EV-0011.md)分开记录。只想先独立构思，可直接打开[无答案题面](docs/validation/data/synthesis13/brief.md)。

**一次设计任务如何交给 AI**　[先从第 05 节选一条路径](docs/specs/SPEC-0008.md)，比较 AI 自主选择、用户锁定位置和交接动作再次变慢后的方案。再查看[六种输入的复算结果](docs/evidence/EV-0009.md)。案例为规划样本，产品尚未运行。

**从一项工程决定读懂知识系统**　[产品行为](docs/specs/SPEC-0007.md)第 03 至 04 节用供应商误差变更说明如何筛选支承位置、切换装配坐标和反求锁定点所需精度。另见[八条知识样例](docs/rules/data/design-knowledge.csv)、[技术方案](docs/decisions/ADR-0004.md)与[十五组复算记录](docs/evidence/EV-0008.md)。

**机械设计知识怎样积累**　[知识系统的产品定位](docs/decisions/ADR-0003.md)解释一项工程如何帮助下一项设计，以及怎样避免把临时决定当成通用规则。[从经验到 CAD 决策](docs/evidence/EV-0006.md)展示 AI 如何组合方案、反求支承区域和识别不适用的工况。复算见[支承点知识样例](docs/rules/RULE-0003.md)与[检索及计算记录](docs/evidence/EV-0007.md)。

**从总体方案开始**　阅读 [CATIA 设计逻辑调研](docs/evidence/EV-0005.md) 与[首次方案评审规格](docs/specs/SPEC-0006.md)，了解如何从功能需求、工件与周边件开始，比较结构、分配指标、核对接口，判断改型后哪些决定需要重审。

**新设备的参考路径**　[分析边界 → 比较方案 → 建立参数化骨架 → 详细建模](docs/specs/SPEC-0003.md)，可按当前情境更换起点、跳过或重开局部。工程师确定总体框架，AI 在允许范围内独立完善结构与参数。每个局部都可以[先定约束或边做结构边补约束](docs/specs/SPEC-0004.md)。

**装配和零件**　[装配坐标、实例定位与特征归属](docs/specs/SPEC-0005.md)说明如何在同一视图中测量、放置组件和编辑普通孔，以及如何判断共享零件的改动范围。

**产品功能设计**　查看[专业设计、运动仿真与工程检查](docs/specs/SPEC-0002.md)，了解工程师如何切换零件与夹具任务、在工程中保存运动工况和尺寸链、定位干涉并重查改版。分项能力见[检查目录](docs/rules/RULE-0002.md)。

## 从手头的任务开始

| 想做什么 | 先读 | 应当得到的结果 |
|---|---|---|
| 接手项目 | [现状与未决问题](docs/STATUS.md) · [产品定义](docs/product/PRD-0001.md) | 分清已确认的方向、正在讨论的方案与已经验证的事实 |
| 提出或修改需求 | [文档驱动工作规范](docs/standards/STD-0001.md) · [模板选择](docs/templates/README.md) | 写清场景、边界、验收条件与影响范围 |
| 决定内核、渲染或 AI 接口 | [系统边界](docs/architecture/ARCH-0001.md) · [专业记录要求](docs/standards/STD-0002.md) | 找到当前决策、数据归属、替代方案与重新评估条件 |
| 评审一次变更 | [追溯矩阵](docs/TRACE.md) · [评审清单](docs/REVIEW.md) | 逐条查到验证结果和未覆盖部分 |
| 让 AI 接手一项工作 | [协作说明](AGENTS.md) | 只读本次任务相关的依据，交付可核查的变更记录 |

完整目录见[文档中心](docs/README.md)。文档目录与原始证据可离线阅读，第三方技术资料通过版本链接查阅。

## 用五分钟走完一个例子

> 新供应商把安装柱中心距从 50 mm 改为 52 mm。旧板还能用吗？如果要改，保持外形不变。

1. 先读[变更单](docs/changes/CHG-0002.md)，识别「先检查」和「再试改」是两次不同授权。
2. 打开[功能规格](docs/specs/SPEC-0001.md)，查看哪几个对象能改、什么必须锁定，以及如何撤销。
3. 对照[检查规则](docs/rules/RULE-0001.md)与[数据契约](docs/contracts/CON-0001.md)，确认结果绑定了正确版本。
4. 根据[验证计划](docs/validation/TEST-0001.md)重放样本，核对[实际测量](docs/evidence/EV-0001.md)。
5. 回到[追溯矩阵](docs/TRACE.md)。目前有引擎几何证据，仍缺网页交互、并发改版和撤销的产品证据。

![原版、替换安装柱、改孔后的左孔剖面](docs/evidence/data/fit/SolidCraft-fit.png)

这个例子刻意保留未验证项。日后任何人都可以看出，还差哪些工作才能称为完成。
