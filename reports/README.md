# CAD Design 研究报告

[返回项目首页](../README.md) · [当前文档与验收计划](../docs/README.md) · [实测与研究记录](../docs/evidence/)

这里保存各阶段交付的原始报告。早期方案反映当时的判断，当前决定与实现进度见[项目状态](../docs/STATUS.md)。报告版本号和文档快照版本号各自沿用原始编号。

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
