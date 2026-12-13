# CAD Design 研究报告

[返回项目首页](../README.md) · [当前文档与验收计划](../docs/README.md) · [实测与研究记录](../docs/evidence/)

这里保存各阶段交付的原始报告。早期方案反映当时的判断，当前决定与实现进度见[项目状态](../docs/STATUS.md)。报告版本号和文档快照版本号各自沿用原始编号。

## 工作台与平台方案

[工作台、Agent 选型与工程存储 v0.25](CAD-Design-Platform-v0.25.pdf) · [蓝图 V1.1](../docs/product/BLUEPRINT.md) · [取舍与重审条件](../docs/decisions/ADR-0017.md) · [新增验证](../docs/validation/TEST-0021.md)。本次增补更新平台建议。历史 PDF 保留当时内容。

## 产品总体设计

[CAD Design 产品总体设计蓝图 V1.0](CAD-Design-Blueprint-V1.0.pdf) · [详细设计](../docs/product/BLUEPRINT.md) · [历史审计](../docs/evidence/EV-0034.md) · [首轮原型验证](../docs/validation/TEST-0020.md)。文档快照 v0.24。蓝图为拟议设计，尚无对应的软件版本。

## 设计中的工程知识

[AI 怎么知道还漏查了什么 v0.23](CAD-Design-Knowledge-Use-v0.23.pdf) · [来源](../docs/evidence/EV-0031.md) · [轴承换批](../docs/evidence/EV-0032.md) · [检索与经验反例](../docs/evidence/EV-0033.md) · [产品规格](../docs/specs/SPEC-0019.md) · [验证计划](../docs/validation/TEST-0019.md)。研究包含公开原表核对、区间试算与人工语料对照。未测试真实 Agent 和实物。

## 自主机械设计推理

[AI 什么时候应该推翻自己的方案 v0.22](CAD-Design-Reasoning-v0.22.pdf) · [研究依据](../docs/evidence/EV-0028.md) · [检具与误差预算](../docs/evidence/EV-0029.md) · [反例与改案](../docs/evidence/EV-0030.md) · [产品规格](../docs/specs/SPEC-0018.md) · [评测设计](../docs/validation/TEST-0018.md)。研究包含文献核对、合成试验和验证设计。未测真实 AI 或检具。

## CAD Agent 核心技术架构

[跨月改版后，AI 怎样继续设计 v0.21](CAD-Design-Architecture-v0.21.pdf) · [能力依据](../docs/evidence/EV-0025.md) · [两套整机](../docs/evidence/EV-0026.md) · [恢复与学习试算](../docs/evidence/EV-0027.md) · [架构建议](../docs/decisions/ADR-0013.md) · [验证方案](../docs/validation/TEST-0017.md)。公开装配施加人为位移，长期事件采用模拟日期，均未验证产品或真实工程师使用效果。

## 专业细节与可维护性

[如何判断 AI 的机械设计是否专业 v0.20](CAD-Design-Detail-v0.20.pdf) · [公开输入](../docs/evidence/EV-0023.md) · [数模与尺寸链](../docs/evidence/EV-0024.md) · [方法](../docs/rules/RULE-0009.md) · [产品规格](../docs/specs/SPEC-0016.md) · [评测设计](../docs/validation/TEST-0016.md)。实测仅指读取公开数模。换件目标、区间和检具条件来自构造题，未经产品及实物验证。

## 从边界件出发构思结构

[AI 怎样从几个边界件构思新结构 v0.19](CAD-Design-Creation-v0.19.pdf) · [研究出处](../docs/evidence/EV-0021.md) · [计算方法](../docs/rules/RULE-0008.md) · [完整数据](../docs/evidence/EV-0022.md) · [产品设计](../docs/specs/SPEC-0015.md) · [验收题](../docs/validation/TEST-0015.md)。比较同一检测工位的支承、分块和连接，研究上游变更如何推翻原建议。仅为构造任务的数值研究。

## 陌生数模与机械空间认知

[AI 怎样读懂陌生数模和机构 v0.18](CAD-Design-Spatial-v0.18.pdf) · [公开研究](../docs/evidence/EV-0018.md) · [三种文件表达](../docs/evidence/EV-0019.md) · [机构与传力](../docs/evidence/EV-0020.md) · [产品设计](../docs/specs/SPEC-0014.md) · [分段验证](../docs/validation/TEST-0014.md)。公开夹具的用途已知，结果只用于检查方法和产品设计。

## 自主机械设计

[AI 怎样把设计要求变成可接手的机械结构 v0.17](CAD-Design-Engine-v0.17.pdf) · [公开研究](../docs/evidence/EV-0015.md) · [实测](../docs/evidence/EV-0016.md) · [工位算例](../docs/evidence/EV-0017.md) · [机制与取舍](../docs/decisions/ADR-0009.md) · [验收题](../docs/validation/TEST-0013.md)。包含外部工具观测和产品提案，尚无产品实测成绩。

## 工作台设计

[工程师与 AI 共用一个三维工作台 v0.16](CAD-Design-Workbench-v0.16.pdf) · [产品规格](../docs/specs/SPEC-0012.md) · [研究依据](../docs/evidence/EV-0013.md) · [走查任务](../docs/validation/data/workbench16/brief.md)。PDF 中的可点击路径用于评审交互设计，尚未运行真实 CAD。

## 接手数模与评估设计变更

- [三个孔没挪，原来的检测结论还能用吗？](CAD-Design-NIST-10.md)　对照 NIST 的两份 STEP AP242 公开样本，沿几何和标注引用核查孔组、位置度与基准。
- [CATIA 设计逻辑与 AI 原生机械设计](CAD-Design-CATIA-Research-v0.8.pdf)　PDF，20 页。另有[设计逻辑研究与首次方案评审](../docs/evidence/EV-0005.md)和[实例定位与坐标系调研](../docs/evidence/EV-0004.md)。
- [从边界零件到整机设计](CAD-Design-整机设计与边界条件-讨论01.md)　保留首次讨论稿，后续决定见[现行讨论记录](../docs/product/DISC-0001.md)。

## 机械设计知识与 Agent

| 报告 | 核心问题 | 可复核材料 |
|---|---|---|
| [机械设计知识 v0.9](CAD-Design-Mechanical-Knowledge-v0.9.pdf) | 工程经验如何影响方案取舍 | [知识研究](../docs/evidence/EV-0006.md) · [检索与复算](../docs/evidence/EV-0007.md) |
| [机械设计知识系统 v0.11](CAD-Design-Knowledge-System-v0.11.pdf) | 如何处理定位、装配坐标和误差 | [支承点布局复算](../docs/evidence/EV-0008.md) |
| [机械设计 Agent v0.12](CAD-Design-Agent-v0.12.pdf) | 工程师如何交出任务、接手和修改 | [六组条件对照](../docs/evidence/EV-0009.md) |
| [机械方案如何产生 v0.13](CAD-Design-Synthesis-v0.13.pdf) | 如何从功能要求得到可编辑的机构方案 | [研究依据](../docs/evidence/EV-0010.md) · [运动与时序复算](../docs/evidence/EV-0011.md) |
| [AI 如何做工程判断 v0.14](CAD-Design-Judgment-v0.14.pdf) | 哪些经验可以复用，何时需要重新判断 | [快换夹具反例](../docs/evidence/EV-0012.md) |
| [自主积累经验与独立设计判断 v0.15](CAD-Design-Learning-v0.15.pdf) | 怎样区分两项长期能力 | [产品规格](../docs/specs/SPEC-0011.md) · [验证计划](../docs/validation/TEST-0011.md) |

## 产品方向、交互与渲染

1. [产品方向与技术方案 v0.1](CAD-Design-产品方向与技术方案.md)
2. [知识驱动的通用 CAD Agent v0.2](CAD-Design-通用CAD-Agent产品定义-v0.2.md)
3. [工程师与三维模型的交互 v0.3](CAD-Design-工程师与3D模型的交互-v0.3.md)
4. [实时视图与渲染引擎选型 v0.4](CAD-Design-渲染引擎选型与实测-v0.4.md)

## SolidCraft 研究与实测附件

[SolidCraft v0.62.0 技术调研与实测](SolidCraft-v0.62.0-report.html)为独立 HTML 报告，可下载后用浏览器打开。

| 实验 | 下载原始附件 | 在线查看 |
|---|---|---|
| 几何内核与 STEP 读回 | [91 组样例与复核记录](SolidCraft-v0.62.0-lab.zip) | [逐件结果](../docs/evidence/data/kernel/cases.csv) · [偏差说明](../docs/evidence/EV-0002.md) |
| 安装板改型与干涉 | [工程样例与修改记录](SolidCraft-engineering-case.zip) | [剖面对照](SolidCraft-fit.png) · [实验说明](../docs/evidence/EV-0001.md) |
| 渲染与拾取 | [CPU](CAD-Design-CPU-view.png) · [工程视图](CAD-Design-engineering-view.png) · [工作室视图](CAD-Design-studio-view.png) | [测试环境和局限](../docs/evidence/EV-0003.md) |

## 文档历史

每个链接打开一份完整快照。版本按原始交付顺序导入 Git，研究日期以文档内的记录为准。

| 文档快照 | 当时的主题 |
|---|---|
| [v0.15](https://github.com/zhixuli2026-dev/cad-design/tree/9b5fe3e31c9e1ed9d4da2b80d3b5c43341a6a05d) | 自主积累经验与独立设计判断 |
| [v0.14](https://github.com/zhixuli2026-dev/cad-design/tree/5cdad837d316edd9ca683acd22ec4043e4de651e) | 通用流程与工程判断 |
| [v0.13](https://github.com/zhixuli2026-dev/cad-design/tree/90b048d63015054d2e293ab891efeb970fb0a006) | 从功能要求到机构方案 |
| [v0.12](https://github.com/zhixuli2026-dev/cad-design/tree/a14ee553f33097a4d3f42eadb0762a85decc570d) | 机械设计 Agent 的委托与验证 |
| [v0.11](https://github.com/zhixuli2026-dev/cad-design/tree/4b330edf8676266c40cb3f1b929f695dad742aef) | 知识系统的工程应用与误差分析 |
| [v0.10](https://github.com/zhixuli2026-dev/cad-design/tree/291dc1bdb7f48282fc30cd8b45b4250d32eb10ff) | 知识系统定位与检索复算 |
| [v0.9](https://github.com/zhixuli2026-dev/cad-design/tree/5697b734d7b793679efc699fa1b67653aa47cbf0) | 机械知识研究与夹具支承分析 |
| [v0.8](https://github.com/zhixuli2026-dev/cad-design/tree/a3304ddb75e3fc0b8571cca29423071312f2d4a8) | CATIA 设计逻辑与首次方案评审 |
| [v0.7](https://github.com/zhixuli2026-dev/cad-design/tree/6435db8f47136521f05bbe8bb0b9efeaa0f48395) | 多级装配的坐标系与实例路径 |
| [v0.6](https://github.com/zhixuli2026-dev/cad-design/tree/72d9893cdef1e6d7803375b4fe2996eb7589ec65) | 装配实例定位与零件特征 |
| [v0.5](https://github.com/zhixuli2026-dev/cad-design/tree/749f6e8e1b257342e6dabc5af436f885260297e1) | 结构设计和约束的交替完善 |
| [v0.4](https://github.com/zhixuli2026-dev/cad-design/tree/07c46e6d409043ddccbd83405c708600f1766a50) | 手动修改保护与 AI 设计分工 |
| [v0.3](https://github.com/zhixuli2026-dev/cad-design/tree/3709853cdfa2cf60fbef1a3ac10a4a20288c9b7d) | 新设备设计起点与 AI 自主范围 |
| [v0.2](https://github.com/zhixuli2026-dev/cad-design/tree/a2d7a0bf30cd5dfc7ff0ae4da4e8cab654a4292a) | 领域设计、运动仿真与工程检查 |
| [v0.1](https://github.com/zhixuli2026-dev/cad-design/tree/1a10d3106cbfba981bcd8605b57e35d4ebf4db3f) | 产品定义、文档规范与 SolidCraft 试验基线 |
