# CAD Design

面向日常使用三维软件的机械设计工程师。工作流从功能需求和边界零件开始，必须保留用户的硬点、制造条件和已采用版本。工程师能直接操纵数模，委托 AI 试算，复核实际性能，再把可编辑成果交接给下一位。

## Platform

本地网页工作台。Windows 开发，服务面向 Linux。V0.6 沿用单机受控样件，在[两规格换型座](docs/SUPPORT.md)中试验[检测头改版](docs/BOUNDARY.md)和[取轴绕让](docs/ROUTE.md)。在[轴向尺寸链](docs/AXIAL.md)中对照公称和最不利状态，把缺口追到责任来源。允许比较改变动作、调整定位方式和收紧公差对设计的影响。在[端面止挡](docs/STOP.md)中由定位基准推回可编辑零件，用同位姿对照检查静态接触和取轴滑擦，保留未落实的紧固与驱动条件。缺少输入时显示可分配余量，调整其他部门的要求须由责任人确认。工程师应能区分上游已发布、本工程已采用和装卸能否继续，保留手改与硬点。上下文与权限随工程保存。

## Stack

前端选型由发起人委托。工作台采用 React、TypeScript 与 Three.js。Python 工程服务承接 SolidCraft 原生改型、OCCT 独立校核、PostgreSQL 与私有 S3。DeepSeek Harness 的真实服务须明确启用。工具回放和本地命令需如实标识。

[产品蓝图](docs/product/BLUEPRINT.md) · [工作台规格](docs/specs/SPEC-0020.md) · [当前实施范围](docs/changes/CHG-0026.md)
