# CAD Design · 机械 CAD 的实时视图与渲染引擎选型

**技术讨论稿 v0.4　·　2026 年 12 月 12 日**

**建议先保留 SolidCraft 的几何计算，比较它自带的网页视图与基于 Three.js 的自有视图。** 若现成编辑器能满足点选、剖切和 AI 标注要求，复用它能省下大量交互开发。若需要精细控制逐面高亮、旧版叠加和材质，优先验证 Three.js。若首批客户的核心任务是浏览超大装配和工程标注，引入 HOOPS Visualize Web 一起评估。

这份建议基于[上一轮交互研究](CAD-Design-工程师与3D模型的交互-v0.3.md)、官方资料与一套小装配的本机测试。尚未对多个引擎做同场景帧率测试。

## 1　看清模型和展示产品，分别优化

| 工程视图 | 材质与光照效果图 |
|---|---|
| ![GPU 工程视图，突出轮廓和面分界](CAD-Design-engineering-view.png) | ![GPU 路径追踪，蓝色板件与铜色安装柱](CAD-Design-studio-view.png) |
| 孔边、面分界、选中和遮挡关系优先 | 反射、接触阴影、颜色与粗糙度优先 |

两张图均来自本机 SolidCraft v0.62.0 原生程序，使用同一个安装板装配副本、同一视角和 960 × 544 分辨率。机器为 NVIDIA GeForce RTX 3060 12 GB，原生 GPU 探测选择 Vulkan。板件和两根安装柱分别赋予蓝色金属与铜的示例外观，未改变原模型几何或指定实际用料。左图为 GPU 视图快照，右图为四块面光源、768 次采样、最大深度 5 的 GPU 路径追踪输出。

右图柱底反射更自然，孔口附近的间隙却更难看清。建议默认工程视图保留抗锯齿轮廓、清晰的选中标记和轻微的接触阴影。材质评审时可一键隐藏轮廓、开启环境反射，同时保留当前视角、剖面和选择。出图时再调用本机的高质量渲染任务。两张静态图仅展示 SolidCraft 在本机的两条渲染路径，无法说明浏览器帧率。

### 三个值得直接体验的参考

- [Shapr3D 实时可视化](https://www.shapr3d.com/product/visualization) 展示建模与材质评审如何切换。值得借鉴其操作方式。
- [Three.js 汽车材质示例](https://threejs.org/examples/webgl_materials_car.html) 可在浏览器里看车漆、玻璃与环境反射。示例使用 WebGL，不能据此推断工业装配性能。
- [HOOPS CAD 装配流式加载演示](https://www.techsoft3d.com/developers/labs/cad-model-streaming/) 可从页面进入实时演示。值得检查装配树、选取与测量操作。

传统工作台的默认画风不代表整个产品线的画质上限。达索也提供 [CATIA Visual Experience Designer](https://3dswym.3dexperience.3ds.com/wiki/catia-user-community/catia-visual-experience-designer_uNamQC9yTMOXRBH2SKt8Vw)，支持在原生 CAD 数据上进行高质量可视化。CAD Design 的机会在于日常改图时就有良好的清晰度与反馈。

## 2　适合本地网页的几条路线

WebGPU 和 WebGL 2 是浏览器访问 GPU 的接口。引擎管理模型、相机、材质与绘制，CAD 几何内核负责精确曲面、约束与工程计算。三层可以分开选型。

| 路线 | 有什么可以直接利用 | 我们最需要验证什么 |
|---|---|---|
| **SolidCraft 自带视图** | v0.62.0 的[网页构建](https://github.com/tangency-labs/solidcraft/blob/v0.62.0/apps/solidcraft-web/Cargo.toml)采用 wgpu，支持 WebGPU 和 WebGL 2 回退。[浏览器接口](https://github.com/tangency-labs/solidcraft/blob/v0.62.0/docs/browser-api.md)支持嵌入编辑器 | 能否控制 AI 的逐面标记、修改前后叠加、选择和撤销。官方将[原生 GPU 路径追踪](https://github.com/tangency-labs/solidcraft/blob/v0.62.0/docs/render-path.md)列为开发中的集成，网页交互加速和原生出图能力要分别评估 |
| **Three.js** | [WebGPURenderer](https://threejs.org/docs/pages/WebGPURenderer.html)支持 WebGL 2 回退，有[物理材质](https://threejs.org/docs/pages/MeshStandardMaterial.html)、[重复零件实例化](https://threejs.org/docs/pages/InstancedMesh.html)和[批量绘制](https://threejs.org/docs/pages/BatchedMesh.html) | 自由度高。CAD 真实边线、剖切封口、重叠选取、工程尺寸和引用跟踪需要集成或自研。两个后端均需验证这些功能 |
| **Babylon.js** | 有 [WebGPU 支持](https://doc.babylonjs.com/setup/support/webGPU)、[PBR 材质](https://doc.babylonjs.com/features/featuresDeepDive/materials/using/introToPBR)和[GPU 拾取](https://doc.babylonjs.com/features/featuresDeepDive/mesh/interactions/picking_collisions) | 是通用引擎的备选。官方[轮廓层文档](https://doc.babylonjs.com/features/featuresDeepDive/mesh/selectionOutlineLayer/)注明，使用薄实例时该层不能只勾出其中一个。装配中单选一颗螺钉要验证替代实现 |
| **HOOPS Visualize Web** | [工程数据、流式加载与测量](https://docs.techsoft3d.com/hoops/visualize-web/overview/technical-overview.html)、[剖切封口](https://docs.techsoft3d.com/hoops/visualize-web/prog_guide/viewing/scene_attributes/cutting-planes.html)和[物理材质](https://docs.techsoft3d.com/hoops/visualize-web/prog_guide/viewing/model_attributes/materials/physically-based-rendering.html) | 对大装配有吸引力。需要评估商业报价、专有数据转换、SolidCraft 实体对应关系以及频繁改型时的更新成本 |
| **Unreal Engine** | [Lumen](https://dev.epicgames.com/documentation/en-us/unreal-engine/lumen-global-illumination-and-reflections-in-unreal-engine)适合整机展示和复杂场景的动态光照 | 通过 [Pixel Streaming](https://dev.epicgames.com/documentation/en-us/unreal-engine/pixel-streaming-in-unreal-engine)进入浏览器时，需要运行额外的渲染进程并传输视频。作为后续展示路线，第一版精密编辑暂缓接入 |

## 3　实测揭示的关键约束

对[已保存的安装板案例](SolidCraft-engineering-case.zip)中同一份 C.sc，使用 SolidCraft v0.62.0 默认选项导出 GLB 和[工程快照](https://github.com/tangency-labs/solidcraft/blob/v0.62.0/docs/formats/exchange-snapshot.md)。原文件在试验前后的摘要一致。

| 对象 | GLB 三角形数 | 快照三角形数 | 快照中的 CAD 面和边 |
|---|---:|---:|---|
| 板件 | 404 | 4,420 | 8 面、18 边 |
| 左安装柱 | 4,860 | 11,816 | 3 面、3 边 |
| 右安装柱 | 4,850 | 11,794 | 3 面、3 边 |
| 合计 | **10,114** | **28,030** | **14 面、24 边** |

这个样本的 GLB 可区分三个网格，未发现逐个 CAD 面与建模特征的对应信息。快照将三角形归入各自的面，并记录了两个孔壁的圆柱半径 3.3 mm 以及来源特征 Hole1、Hole2。两种导出的三角形划分不同。直接把 GLB 点击得到的三角形编号套到快照中会有误选风险。

建议在交互设计中落实三件事。

1. **选得准。** 预览网格用于立即响应鼠标。提取或简化网格时保留面、实例与版本的对应关系。正式修改前用同版本的 [CAD 射线拾取](https://github.com/tangency-labs/solidcraft/blob/v0.62.0/docs/mcp.md)和特征信息确认。透明、隐藏和剖切状态也要同步，避免选中已经切掉的前表面。
2. **画得快。** 重复件共享网格，按视野和屏幕大小控制细节，优先更新变化的部件。拖动时先降反射和阴影成本，保持关键孔边、尺寸与选中标记可读。大装配要区分独立零件与重复实例。
3. **改得稳。** 空间位置和面序号会随改版变化。AI 标记绑定工程版本、实例和特征，核对边界与相邻关系。引用含糊时允许用户重新选取。每次修改后只保留当版验证结果。

## 4　下一轮怎样决定最终引擎

建议在同一浏览器、同一台电脑、1920 × 1080 实际渲染分辨率下，固定相机轨迹、几何精度、轮廓和抗锯齿设置。用相同内容对比内置网页视图、Three.js 的 WebGPU 和 WebGL 2 后端。实际支持和性能差异需要以目标设备为准。

| 样本 | 重点记录 | 初始验收建议 |
|---|---|---|
| 小零件与 3 件装配 | 孔口、切线边、遮挡、剖切时的拾取准确性 | 指定实例与面能正确回查，旧版引用不能静默改动新版 |
| 约 1,000 个实例，以重复标准件为主 | 旋转时的帧时间、单件高亮延迟、内存 | 争取 60 FPS，鼠标到高亮反馈的第 95 百分位低于 50 ms |
| 独立零件占比较高的真实装配 | 首次可操作时间、慢帧、显存峰值、局部修改成本 | 先争取 30 FPS 以上，记录最卡的视角和具体环节 |
| 同一模型的工程与材质模式 | 看清小孔、内角、剖面和干涉位置的速度，金属质感与反光 | 让工程师在相同任务下比较读图与误选情况，另由评审者评材质 |

上述数字是拟议目标。实时旋转、CAD 模型重建和最终静帧出图应分别计时。本次已经验证本机原生渲染和几何导出，网页大装配的帧率、显存和点选延迟仍待实测。

## 5　没有独立显卡时的支持范围

建议将配有集成显卡的普通办公电脑纳入首版目标。启动时检测浏览器能否实际创建渲染设备，根据模型复杂度和交互帧时间调整阴影、反射与分辨率，保留孔边、尺寸和选中反馈。[WebGPU 可使用集成显卡](https://developer.mozilla.org/en-US/docs/Web/API/GPU/requestAdapter)，具体可用性取决于浏览器、操作系统和驱动。

当 WebGPU 和 WebGL 2 都不可用时，需要单独提供基础模式。[Chromium 已弃用自动切换到 SwiftShader 的做法](https://chromium.googlesource.com/chromium/src/%2B/main/docs/gpu/swiftshader.md)，不能假设浏览器一定能用 CPU 创建 WebGL 上下文。建议由本机 CAD 服务按需计算视图，网页显示普通图片并叠加可选标记，优先支持切换视角、参数修改、点选及复核。连续旋转和大型装配的体验需另测。

![SolidCraft 强制 CPU 光栅化输出的同一安装板](CAD-Design-CPU-view.png)

**本机补测**　在配有独显的 i7-6700K 主机上，仅对测试进程强制启用 SolidCraft v0.62.0 的 CPU 模式。上图为 960 × 544 的 CPU 快照。两条射线分别选中板面和左柱，孔检查识别出两个直径 6.6 mm 的通孔。改版前后两份装配 B、C 分别检出 2 处和 0 处干涉。CPU 快照不绘制分析色、选择高亮和图例，这些反馈需要网页补充。上述结果验证的是原生引擎能力，尚未验证无显卡整机或浏览器的实际交互速度。
