# CAD Design

[产品总体设计蓝图 V1.1](docs/product/BLUEPRINT.md) · [工作台与平台选型](reports/CAD-Design-Platform-v0.25.pdf) · [总体设计原稿](reports/CAD-Design-Blueprint-V1.0.pdf) · [当前状态](docs/STATUS.md) · [文档中心](docs/README.md) · [历次研究与实测](reports/README.md)

面向机械设计工程师的浏览器 CAD Agent。工程师用三维选择说明对象，用尺寸和约束固定边界，用自然语言委托设计。Agent 自主提出、验证和修改候选。工程师能接手一个局部，换人后仍能继续设计。

**V0.59　完成首轮限定试用评审**　[结论与剩余工作](docs/PILOT.md) · [操作说明](docs/RECEIVE.md) · [接收工位](http://127.0.0.1:7310/?practice=1&records=&receive=) · [看三维](docs/evidence/data/v059/cpu/basis.png) · [试用包](docs/evidence/data/v058/transfer/manual.zip) · [复验](docs/evidence/EV-0096.md)

三项技术脚本通过。双规格轴件检测工位已经可以从需求比较方案、按授权改支承、脱离原数据库接手并继续改型。可以交工程师试用这一个任务。独立真人签收仍为 0，原测头量程和生产验证尚未解决。

**V0.58　按授权改出一套真实大轴支承**　[使用步骤](docs/REBUILD.md) · [工作位](docs/evidence/data/v058/gl/fit.png) · [途中碰撞](docs/evidence/data/v058/cpu/collision.png) · [手改交接包](docs/evidence/data/v058/transfer/manual.zip) · [实测](docs/evidence/EV-0095.md) · [试用计划](docs/PILOT.md)

该轮通过第二项技术脚本。工艺条件变化后，先核对原件与共角要求，明确允许才重建。可复核小轴、工作和退出位，人工改高后能改回。原测头仍缺量程。该轮尚未验证脱库接手。

**V0.57　从一张设计委托开始**　[打开总体方案](http://127.0.0.1:7310/?practice=1&records=&concept=) · [工程师上手](docs/CONCEPT.md) · [原理对比](docs/evidence/data/v057/cpu/principles.png) · [实际三维](docs/evidence/data/v057/gl/large.png) · [复验证据](docs/evidence/EV-0094.md) · [计划](docs/PILOT.md)

首轮试用第 1 项已在合成工位脚本中通过。两份阶梯轴和图纸条件进入原理比较，可纠正高度对象、选面、建立首版并另存量程假设。受控规则和截面计算可重放。该轮未做真实分角改型、脱库导入或独立工程师验收。

**V0.56　同事交来一座工位，变更影响到哪里？**　[首轮试用还有多远](docs/PILOT.md) · [工位列表](http://127.0.0.1:7310/?practice=1&records=&takeover=) · [上手与独立样例](docs/TAKEOVER.md) · [装配](docs/evidence/data/v056/cpu/installed.png) · [影响分析](docs/evidence/data/v056/gl/root.png) · [实测](docs/evidence/EV-0093.md)

打开已保存的 M12 双规格量程版，问「大轴交线总偏差改为 ±32 μm，哪里受影响？」从回答定位到原装配和支承，核对为什么不能用扩大测头量程解决轴高超差。分析可单独保存，带入试算再确认才另存量程版。当前能重放这类工位的设计判断，尚未通过新设备从空项目到第二位工程师独立改型的完整验收。

**V0.55　测线通了，量程够吗？**　[打开工位](http://127.0.0.1:7310/?practice=1&records=&batches=) · [CPU 视口](http://127.0.0.1:7310/?practice=1&records=&cpu&batches=) · [操作](docs/METROLOGY.md) · [截面](docs/evidence/data/v055/cpu/far.png) · [实测](docs/evidence/EV-0092.md)

从已存保持版点「量程评审」，试「试名义量程」。切换 Ø20 的名义和最远截面，核对为什么 12.5 mm 仍不够。输入「两批各留 0.2 mm」，看两条测线哪些端点要改、原支承是否允许，另存方案并下载原始依据。支持本地工程短句和直接改值。限 M12 合成工位的距离评审，量测组仍要确认方法和能力。

**V0.54　工件贴住了，松开后拿得出来吗？**　[打开工作台](http://127.0.0.1:7310/?practice=1&records=&batches=) · [CPU 视口](http://127.0.0.1:7310/?practice=1&records=&cpu&batches=) · [上手步骤](docs/HOLDING.md) · [压头悬空](docs/evidence/data/v054/step/web/gap.png) · [改压台阶](docs/evidence/data/v054/step/web/touch.png) · [接触局部](docs/evidence/data/v054/cpu/local.png) · [异侧方案包](docs/evidence/data/v054/gl/second.zip) · [实测](docs/evidence/EV-0091.md)

从已存安装版点「工件保持」。试着只让小轴端杆退 3 mm，切换起点、终点和首次接触，查看另一批是否也需要改。能分别改退距、换拆桥工具、比较保持方向和重建两套装配。第一次使用从「试用两份样件」开始，[按步骤进入工位](docs/HOLDING.md)。限 M12 合成演练，未核准受力、整套装卸和量测能力。

**V0.53　两端都能停，为什么中间撞了？**　[打开工位](http://127.0.0.1:7310/?practice=1&records=&batches=) · [CPU 视口](http://127.0.0.1:7310/?practice=1&records=&cpu&batches=) · [操作](docs/MOUNTING.md) · [首次接触](docs/evidence/data/v053/cpu/contact.png) · [两种压架的装配](docs/evidence/data/v053/gl/second.zip) · [实测](docs/evidence/EV-0090.md)

进入已保存的机械版，点「支承安装」「试低位 12 mm」。拖动压架走过 74 mm，核对哪两个零件在什么位置接触。可以试抬高、换销、改板厚或改用小手柄，重建两套装配并退回。第一次使用从「试用两份样件」开始，[按步骤建立评审和机械版](docs/MOUNTING.md)。限 M12 合成工位，支承固定与工件防离挡分开判断。

**V0.52　只改小轴止挡，另一批还要重算吗？**　[打开工位](http://127.0.0.1:7310/?practice=1&records=&batches=) · [CPU 视口](http://127.0.0.1:7310/?practice=1&records=&cpu&batches=) · [操作](docs/CONTINUOUS.md) · [试改时的装配](docs/evidence/data/v052/ux-gl/replaced.png) · [第 2 版装配](docs/evidence/data/v052/upgrade/second.zip) · [前后实测](docs/evidence/EV-0089.md)

已有两批评审时，点「机械详设」。首次计算时先在原评审上核对工件和两条测线。外伸改好后按 Enter，看哪一批重新计算。可停止等待，换一个数继续。版本变化或核对中断时，旧图保留供回看。保存和下载仍完整核对两套。没有记录时可从下面的两份样件开始，当前为 M12 工位研究。

**V0.51　止挡改长一点，会影响哪一批？**　[打开双规格评审](http://127.0.0.1:7310/?practice=1&records=&batches=) · [CPU 视口](http://127.0.0.1:7310/?practice=1&records=&cpu&batches=) · [工程师演练](docs/MECHANISM.md) · [查看干涉](docs/evidence/data/v051/cpu/blocked.png) · [下载样例装配](docs/evidence/data/v051/service/first.zip) · [实测](docs/evidence/EV-0088.md)

试用两份样件，选 Ø20 的 L1、Ø32 的 L2 和左端定位，保留原量程并保存评审。进入「机械详设」，把共用止挡从 6.675 改到 7 mm，核对哪一批最紧。再试两把 Ø13 套筒同时旋进，定位干涉，改为依次操作。可重建、改回、按版保存，交接两套工作 STEP 与可编辑的关键件。量测与生产条件仍待确认。限 M12 合成研究工位。

**V0.50　两种轴能否共用一台检测工位？**　[打开双规格评审](http://127.0.0.1:7310/?practice=1&records=&batches=) · [CPU 模式](http://127.0.0.1:7310/?practice=1&records=&cpu&batches=) · [操作演练](docs/BATCH.md) · [原量程](docs/evidence/data/v050/cpu/range.png) · [换止挡](docs/evidence/data/v050/gl/separate.png) · [实测](docs/evidence/EV-0087.md)

从两份 STEP 出发，切换同一总装的两个工作状态。测 Ø20 的 L1 和 Ø32 的 L2 时，工件要换支承，可以共用止挡。小轴 P01 距原量程远端还差约 5.644 mm。可保留原条件、改值试算或换件重评。结论、输入与未决项一并交接。限指定 M12 研究条件，未验证实际量具和车间能力。

**V0.49　第三次拿到工件，上次的办法还适用吗？**　[打开测量分工](http://127.0.0.1:7310/?practice=1&records=&duties=) · [无独显](http://127.0.0.1:7310/?practice=1&records=&cpu&duties=) · [演练](docs/PRECEDENT.md) · [需要调整](docs/evidence/data/v049/cpu/comparison.png) · [可以保持](docs/evidence/data/v049/gl/comparison.png) · [实测](docs/evidence/EV-0086.md)

在同一分工里继续换件，工作台会找回上次的定位目标、外伸改变和限制条件。核实新件的两段外圆后，可以按上次目标试算，改写再算，或忽略先例。原版核准不会自动带入。相同的 0.5 mm 要求，C → D → E 需再动 0.5 mm，C → E → D 保留原位。限 M12 研究工位内已采用的设计记录，实际工艺需另核。

**V0.48　B 别动，A 尽量少改，定位余量至少留 0.5 mm。**　[打开测量分工](http://127.0.0.1:7310/?practice=1&records=&duties=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu&duties=) · [空工作区演练](docs/POSITION_GOAL.md) · [三维结果](docs/evidence/data/v048/cpu/selected.png) · [独立验算](docs/evidence/EV-0085.md)

在已确认的两个工位上换入新版 STEP。可以先说目标，再点两段外圆，也可以先看原挡能否沿用，再补要求。工作台说明限制来自哪里、要动多少、哪项仍待核准。合成 E 上，A 的外伸从 7.3 调到 6.6，B 保留 17.425。若要留 1.1 mm，当前最多只有 1.05，会停下来说明原因。限本机受控中文与 M12 研究件，真实制造条件需另行核实。

**V0.47 核对文件时，可以继续看装配吗？**　[打开分工](http://127.0.0.1:7310/?practice=1&records=&duties=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu&duties=) · [操作步骤](docs/PART_PROGRESS.md) · [核对中](docs/evidence/data/v047/cpu/reading.png) · [核对后](docs/evidence/data/v047/cpu/repeated.png) · [同机对照](docs/evidence/EV-0084.md)

现在可以边查 A 的文件，边转到 B 看装入方向。底部按工位和版本显示进度，可以停止、再核对或要求从头计算。每次核对就绪版都重新读取原件与交付包，只有输入一致才短时复用几何计算。合成件 C 换 D，四版重复核对的服务中位用时从 7.45 秒降到 0.33 秒。首次核对为 5.78 秒。数据来自本机各三次试验，未计后台出件和视口重建。

**V0.46 换了工件，止挡和螺钉要一起改吗？**　[打开分工](http://127.0.0.1:7310/?practice=1&records=&duties=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu&duties=) · [核对步骤](docs/PART_LIST.md) · [查看总装](docs/evidence/data/v046/cpu/checked.png) · [试读清单](docs/evidence/data/v046/service/handover.zip) · [实测](docs/evidence/EV-0083.md)

在已保存的换件或单工位记录中点「工装改动清单」。点选止挡和两枚螺钉，切换原版与本版。可在同一处补出旧版文件、查安装位、核对交付模型，再导出工程师可接手的清单。试件 C 换 E 后，A 的外伸由 7.3 改到 6.05 mm 时螺钉保持不变。B 的止挡和螺钉都不变。原挡块单列加工状态，不重复计件。实物余量和工艺仍需现场评审。

**V0.45 来件换版，哪些止挡要改？**　[打开测量分工](http://127.0.0.1:7310/?practice=1&records=&duties=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu&duties=) · [操作](docs/DUTY_CHANGE.md) · [在模型上看 P02](docs/evidence/data/v045/cpu/conflict.png) · [实测](docs/evidence/EV-0082.md)

先按下节用 [C](docs/evidence/data/v041/C.step) 建立 A、B 两个测量工位。打开分工，点「复核两项换件」。换 [D](docs/evidence/data/v041/D.step) 时两个原挡都能保留。换 [E](docs/evidence/data/v044/reuse/E.step) 时，A 的 P02 距段边最坏只剩 0.3 mm，要求至少 0.5 mm。在三维里对照移动 0.2 和 1.25 mm 的影响，单独核准硬点。B 保持原位。沿用实物也要按新来件[重新出件](docs/evidence/data/v045/cpu/delivered.png)。当前限本地单用户、合成阶梯轴验证。

**V0.44 一张图上两个 Ø32，各由哪个工位测？**　[打开测量分工](http://127.0.0.1:7310/?practice=1&records=&duties=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu&duties=) · [试件 C](docs/evidence/data/v041/C.step) · [操作步骤](docs/DUTIES.md) · [两项试算](docs/evidence/data/v044/gl/proposal.png) · [实测](docs/evidence/EV-0081.md)

输入“先测 Ø32 的 L2，再测 L4，左端定位”，选择 C。两条固定测线在一次摆放下只会测到其中一段。工作台会列出两段各自的可行位置，供工程师选择同站换位或分站检测。可先落实一项，再补齐另一项，按工位版次核对[两份交付](docs/evidence/data/v044/cpu/delivered.png)。当前为 M12 阶梯轴研究，使用本地短句和选面，换位机构与量产能力另需验证。

**V0.43 已保存工位可以在后台出件**　[打开工位方案](http://127.0.0.1:7310/?practice=1&records=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu) · [按版取回](docs/BACKGROUND_EXPORT.md) · [继续设计](docs/evidence/data/v043/gl/design.png) · [跨系统实测](docs/evidence/EV-0080.md)

在「已存版本」选一个可试装工位，点「后台出件」。可继续设计或关掉网页，稍后在「出件记录」核对版次、测量段、定位端和外伸，再下载该版的固定件包。用下节两版练习时，第 4 版 L4 外伸 17.2 mm、第 5 版 L2 外伸 6.3 mm 分开排队、核验和取回。即时试改仍可同步导出。

**V0.42 换件时保留项目硬点**　[打开工位方案](http://127.0.0.1:7310/?practice=1&records=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu) · [操作手册](docs/REACH_CONTROL.md) · [换件对比图](docs/evidence/data/v042/web/conflict.png) · [工程实测](docs/evidence/EV-0079.md)

用下节工件 C 建立外伸 17.2 mm 的工位。打开版本，点「设定外伸约束」，按工程依据标为试值、优先保留或项目硬点。试试先改螺钉，再换[仅移动原点的 C](docs/evidence/data/v041/shifted.step)。左端定位面仍在总装 Y = −41.2 mm。换 D 测 L2 时，原位两条测线落到 L4。可在同一装配中比较最小改动和优先余量，拒绝调整或明确变更后保存。硬点跟随该工位后继版本，跨部门协调仍由工程师负责。

**V0.41 从一份 STEP 新建检测工位**　[打开工位方案](http://127.0.0.1:7310/?practice=1&records=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu) · [操作手册](docs/STATION_START.md) · [试件 C](docs/evidence/data/v041/C.step) · [新版 D](docs/evidence/data/v041/D.step) · [工程实测](docs/evidence/EV-0078.md)

点「从 STEP 新建」，输入“测 Ø32，左端定位，两把套筒同时操作”，选 C.step。在[三维工件](docs/evidence/data/v041/gl/first-choose.png)点 L4，试算两端止挡，按实际接口修改外伸。确认并保存后可换浏览器继续设计、导出原生零件和 STEP，或换 D 复核。当前适用于 72 mm 实心同轴阶梯轴与既定 M12 工位。委托按有限中文短句在本地解析。

**V0.40 用本机 STEP 复核已有工位**　[打开工位方案](http://127.0.0.1:7310/?practice=1&records=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu) · [操作手册](docs/LOCAL_STEP.md) · [工件 A](docs/evidence/data/v040/A.step) · [工件 B](docs/evidence/data/v040/B.step) · [换版实测](docs/evidence/EV-0077.md)

打开已存 M12 方案，点「评估工件换版」→「本机 STEP」。先核对方向及两条测线，再确认图样要测的外圆。示例 A 的两个外圆同为 Ø32，测 L2 可以保留原止挡，测 L4 则需增加 10.5 mm 外伸。[调整后预览](docs/evidence/data/v040/web/local-preview.png)可在采纳前撤销。采纳后从另一浏览器可直接接手。当前限等长、毫米制的单实体实心同轴阶梯轴。复现本节旧流程时，列表为空先点「样例新方案」，按[演练](docs/RECORDS.md)保存一版。

**V0.39 工件换版后，原夹具还能用吗**　[打开工位方案](http://127.0.0.1:7310/?practice=1&records=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu) · [从空工作区开始](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&fence&hold) · [演练](docs/WORKPIECE_CHANGE.md) · [三维选面](docs/evidence/data/v039/web/change-picked.png) · [实测](docs/evidence/EV-0076.md)

打开已存方案，点「评估工件换版」。在同一镜头下查原位错段、支承和干涉，指定新版测量面，再决定是否采纳。例中测 L2 可以沿用止挡，测 L4 要增加 9.5 mm 外伸，窄段无解。该版限登记的合成阶梯轴，采纳会追加可接手的新版本。

**V0.38 工位方案保存与接手**　[打开工位方案](http://127.0.0.1:7310/?practice=1&records=) · [无 GPU](http://127.0.0.1:7310/?practice=1&records=&cpu) · [从空库开始](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&fence&hold) · [操作演练](docs/RECORDS.md) · [实测](docs/evidence/EV-0075.md)

把两把工具相互干涉的状态连同理由和待办保存下来。换一个浏览器，复核原件后回到总装里选中的那把套筒。可以试小一号的工具，也可保留原工具改为依次操作。对照[第 2 版](docs/evidence/data/v038/web/small.zip)和[第 3 版](docs/evidence/data/v038/web/long.zip)查看哪些零件改变。当前支持同一服务下的合成 M12 检测工位。

**V0.37 止挡装好后，工具还能出来吗**　[进入固定验证](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&fence&hold) · [无 GPU](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&fence&hold&cpu) · [演练](docs/RETAINER.md) · [原生件与 STEP](docs/evidence/data/v037/browser-retainer.zip) · [实测](docs/evidence/EV-0074.md)

在「同时操作」里看两把套筒相互干涉，再试用 11.5 mm 外径。切到「拆卸」，沿反向步骤检查两颗螺钉和操作空间。可调整杆长、工具和安装假设，导出止挡副本与两个螺钉实例。只验证合成工况的几何关系，未批准攻丝、压紧或工件夹持。

**V0.36 怎样让工件每次都停在可测位置**　[设计端面止挡](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&fence) · [CPU 模式](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&fence&cpu) · [操作与图解](docs/FENCE.md) · [可编辑单件与 STEP](docs/evidence/data/v036/browser-fence.zip) · [实测](docs/evidence/EV-0073.md)

先输入 `外伸改为 10.5 mm`，切到「−Y 极限」看 P02 从目标外圆落入槽底。比较左右两端，试用允许区间的中点，核对靠挡和装入，再重建并导出独立止挡。保留原工位。公差和可用空间是合成假设，压紧机构与制造尚待验证。

**V0.35 两束都测到 Ø32，测的却是同一段吗**　[进入轴段定位](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped) · [CPU 模式](http://127.0.0.1:7310/?practice=1&review=1&changeover&stepped&cpu) · [演练](docs/SHAFT.md) · [同径错段](docs/evidence/data/v035/shaft-same.png) · [实测](docs/evidence/EV-0072.md)

在合成 STEP 轴上点选左侧外圆和左端面，输入端面 Y −36.75 mm。两束都读到 6.283 mm，但其中一束已越过退刀槽。可沿总装 Y 试定位和撤销，检查边距、支承干涉与量程。来件换版要重新认领目标。限同轴整周实心阶梯轴，未生成实际挡止和夹紧机构。

**V0.34 换型后，两束光还能测到目标吗**　[打开换型评审](http://127.0.0.1:7310/?practice=1&review=1&changeover) · [CPU 模式](http://127.0.0.1:7310/?practice=1&review=1&changeover&cpu) · [跟做与反例](docs/CHANGEOVER.md) · [下载试算记录](docs/evidence/data/v034/window.json) · [实测](docs/evidence/EV-0071.md)

在同一台合成工位上切换 Ø20 和 Ø32。点选检测头或 P01、P02，检查外圆首点、量程与支承遮挡。试一下只扩大远端、平移量程和加入挡片。试算保留总装硬点，现场工件、仪器精度、换型装卸与制造仍待验证。

**V0.33 接手双规格检测工位**　[打开整站评审](http://127.0.0.1:7310/?practice=1&review=1) · [CPU 模式](http://127.0.0.1:7310/?practice=1&review=1&cpu) · [跟做](docs/STATION_REVIEW.md) · [重开记录](docs/evidence/data/v033/review.json) · [实测](docs/evidence/EV-0070.md)

点选三维轴件或一颗紧固件，问「改它会影响什么？」。切到 ±32 μm 看 Ø32 轴高为何超限，再查改孔距要复验什么。可导出评审，在新浏览器接手。当前为限定中文与合成 M12 工位。两种轴件都有截面试算，只有 Ø32 有三维装入与测线记录。

**V0.32 让助手比选导向方案**　[打开练习](http://127.0.0.1:7310/?practice=1) · [CPU 模式](http://127.0.0.1:7310/?practice=1&cpu) · [接手记录](docs/evidence/data/v032/reopen.json) · [原销 STEP](docs/evidence/data/v031/tab.step) · [跟做](docs/GUIDE_OPTIONS.md) · [方案对照](docs/evidence/data/v032/options-recommend.png)

点「按性能选方案」→「接手定位设计」，选择记录，复验并接手。选原销，载入上次对应，采用位置，填写任务。确认练习中的临时借孔，点「比较导向方案」。同一套工具下，+X 只能留 4.4 mm，改为 −X 可保留 8 mm。换向待协商时，助手会问能否放开方向，未经确认无法采用。当前仅支持合成工位上的限定委托与矩形工具包络。

**V0.31 临时导向销试配**　[打开练习](http://127.0.0.1:7310/?practice=1) · [CPU 模式](http://127.0.0.1:7310/?practice=1&cpu) · [接手记录](docs/evidence/data/v031/reopen.json) · [原销 STEP](docs/evidence/data/v031/tab.step) · [跟做](docs/GUIDE_PIN.md) · [改案对照](docs/evidence/data/v031/guide-trim.png)

点「按性能选方案」→「接手定位设计」，选接手记录复验，选原销，点「载入上次对应」。同一根销朝 +X 时，抽出 3 至 6 mm 处受阻。允许缩短手柄可试 4.8 mm，允许换方向则可比较保留原长的 −X。仅用于紧固前临时借用空孔的合成试配。周向摆放还需真实防转、夹持和工艺依据。

**V0.30 按基准定位来件**　[打开练习](http://127.0.0.1:7310/?practice=1) · [CPU 模式](http://127.0.0.1:7310/?practice=1&cpu) · [接手记录](docs/evidence/data/v030/reopen.json) · [换坐标系的缺口梁](docs/evidence/data/v030/frame.step) · [跟做](docs/POSITION.md) · [试摆画面](docs/evidence/data/v030/datum-fit.png)

点「按性能选方案」→「接手定位设计」，选接手记录复验。勾「按新边界核对」，填 R3，选上面的 STEP。点「按基准定位」→「载入对应基准」，比较上次确认和试摆，再核对装卸。也可以从头选面，逐步限制自由度。当前只支持一个来件相对固定基座的平面约束。

**V0.29 用现场边界验证装卸路径**　[本机练习](http://127.0.0.1:7310/?practice=1) · [接手文件](docs/evidence/data/v029/reopen.json) · [直梁](docs/evidence/data/v029/ledge.step) · [缺口梁](docs/evidence/data/v029/elbow.step) · [跟做](docs/PASSAGE.md) · [同镜头对照](docs/evidence/data/v029/passage-compare.png)

点「按性能选方案」→「接手定位设计」，选上面的接手文件复验。勾「按新边界核对」，选直梁再点「填直梁位姿」。查清为什么两端都有间隙，中途却会相撞。可以否决收窄建议、手调或复验出包。只验证指定工位的几何，完整执行器、受力与制造仍需核实。

**V0.28 设计可拆托架，检查装得进也退得出**　[打开练习](http://127.0.0.1:7310/?practice=1) · [两次修订后的记录](docs/evidence/data/v028/change.json) · [试用指南](docs/SADDLE.md) · [三维复验](docs/evidence/data/v028/saddle-result.png)

点「按性能选方案」→「接手定位设计」，选上面的记录，复验后点「设计可拆托架」。试用初版宽度，再试 6 mm 厚度。拖动查看夹持、靠紧、整套退出和松指，查明哪一个动作需要额外空间。支持 CPU 模式。限本例的几何与外部工具工作面，真实夹持能力仍待证。

**V0.27 接手定位设计，分析上游变更**　[打开工位](http://127.0.0.1:7310/?practice=1) · [操作指南](docs/CHANGES.md) · [三维前后对照](docs/evidence/data/v027/change-plan.png) · [可接手记录](docs/evidence/data/v027/web-change.json)

在练习中点「按性能选方案」→「接手定位设计」。选择本页的接手记录，复验后试试「配作残差改为 0.0215 mm」。给出来源，查看只移两个实例的建议。也可以从上版的定位试算包开始，先处理台肩让位，再接着改间距。输入限于本地三类变更，工程原件保持不变。

**V0.26 设计可拆定位块**　[本机练习](http://127.0.0.1:7310/?practice=1) · [跟做](docs/LOCATOR.md) · [贴合](docs/evidence/data/v026/locator-seated.png) · [干涉反例](docs/evidence/data/v026/locator-clash.png) · [原生件与 STEP](docs/evidence/data/v026/setting-web.zip)

从性能委托完成一次复验，点「设计定位块」。用「载入配作试算」比较原公差和配作，改动两块间距或下台肩高度，再查看装入和抽出。试试把 6 mm 改到 9 mm，抽出后看似分离，落座时两处共侵入安装件 24.8 mm³。仅限合成工位几何试算，支承、预紧及实际重复性尚待验证。

**V0.25 从性能要求选定位方案**　[打开三维练习](http://127.0.0.1:7310/?practice=1) · [跟做](docs/PERFORMANCE.md) · [比较](docs/evidence/data/v025/performance-compare.png) · [实体复验](docs/evidence/data/v025/performance-verified.png)

点「按性能选方案」和「载入试算依据」，试试「量程至少留 0.24 mm，转角不动」。锁住一项反求另一项，或允许比较两项。可以否决、手选和重开记录。当前使用本地受控短句，限定在原工位核查，不代替工装可制造性与测量精度验证。

**V0.24 装好后还能测到吗**　[打开双测点练习](http://127.0.0.1:7310/?practice=1) · [跟做](docs/ATTITUDE.md) · [三维反例](docs/evidence/data/v024/attitude-budget.png) · [临界复验](docs/evidence/data/v024/attitude-held.png) · [下载记录样本](docs/evidence/data/v024/held-sight.json)。确认重建后点「核查测量姿态」。先看同一孔组的偏移与转角能否共存，再复核射线落点、量程、工作带和遮挡。默认无定位假设。项目当前连接也可进入。只核查限定几何，尚未验证定位保持能力或计量精度。

**V0.23 从一条委托开始改型**　[打开设计练习](http://127.0.0.1:7310/?practice=1) · [跟做](docs/PRACTICE.md) · [定位冲突](docs/evidence/data/v023/practice-conflict.png) · [手调并复验](docs/evidence/data/v023/practice-result.png) · [原生件和 STEP](docs/evidence/data/v023/practice-web.zip)。空白工位也可以开始。保留两个测点与下方 30 mm 硬边界，找出原工具装入时的 2 mm 冲突，比较换工具、改孔距对余隙和转角的影响。只在合成工位内试算，有限中文委托，不接触正式工程数据。工具、工艺、承载及计量适用性待核。

**V0.22 底脚贴得住，工具能进去吗？** [打开 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [连接练习](docs/JOINT.md) · [装入受阻](docs/evidence/data/v022/joint-block.png) · [孔组与轴肩](docs/evidence/data/v022/joint-fastener.png) · [两件源件与三份 STEP](docs/evidence/data/v022/joint-web.zip)。原件上装空间还差 2.20 mm。在许可范围内加宽安装件并从下方装入，复核原支承带、孔位偏差、轴肩、防转上界和整段工具进给。同版可重开继续改孔距。限已声明的几何条件，实际螺纹、定位保持和预紧性能仍需验证。

**V0.21 装完还能保住测量位置吗？** [进入 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做](docs/CHAIN.md) · [原件失效](docs/evidence/data/v021/chain-fail.png) · [改型核查](docs/evidence/data/v021/chain-pass.png) · [两件可编辑样包](docs/evidence/data/v021/chain-v021.zip)。固定检测头和邻件，沿总装 X 复核四项偏差。只改底脚时上下限相差 0.65 mm。经明确许可加长基座并调整板厚和内伸后，三项边界在最坏情况下均留出 0.1 mm。仅限受控几何与中文委托，真实制造、紧固和性能仍待验证。

**V0.20 不挪检测头，安装件怎么改？** [进入 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做](docs/CARRIER.md) · [底脚干涉](docs/evidence/data/v020/carrier-hit.png) · [核对测量线](docs/evidence/data/v020/carrier-ray.png) · [可编辑样包](docs/evidence/data/v020/carrier-v020.zip)。从带测量依据的已存位置派生 L 形件。内伸从 6 改到 3 mm 后，支承座从交叠 192 mm³ 变为净空 1 mm。板厚、内伸量可再改，支持原生件、STEP 和同项目重开。限指定样件的公称几何，连接与性能仍待设计。

**V0.19 多个测点能共用一个位置吗？** [打开 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做](docs/INSPECTION.md) · [同位冲突](docs/evidence/data/v019/inspection-disjoint.png) · [补查](docs/evidence/data/v019/inspection-probe.png) · [分工](docs/evidence/data/v019/inspection-split.png)。两项任务分别在 +2 和 +4 mm 可测，补查 +3 mm 后可同位完成。允许独立布置时可比较两处方案，未定归属只给建议。两处采用同一参考工位的几何条件。

**V0.18 检测头移位后还能测到吗？** [打开 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做](docs/SIGHT.md) · [超量程](docs/evidence/data/v018/sight-lost.png) · [补查](docs/evidence/data/v018/sight-probe.png) · [遮挡](docs/evidence/data/v018/sight-screen.png) · [39 个位置](docs/evidence/data/v018/positions.csv)。直移 6 mm 时工件能取出，测距却超出上限 2.28331 mm。试移 3 mm 后，装卸、调节和测量中心线都通过。仅检查落座 Ø32 轴件的一条理想测量线。

**V0.17 检测头现场直移。** [打开 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做](docs/TRAVEL.md) · [三维反例](docs/evidence/data/v017/travel-blocked.png) · [补查结果](docs/evidence/data/v017/travel-solution.png) · [35 个位置](docs/evidence/data/v017/positions.csv)。移动 40 mm 后能取轴，但调到 20 mm 时碰到挡块。助手提出 6 mm，点击后重新核查全程及终态。只验证轴件落座、其他在场件静止时的一条直线调节路径。

**V0.16 安装偏差与位置补查。** [打开 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做示例](docs/DEVIATION.md) · [原方案失效](docs/evidence/data/v016/deviation-fail.png) · [补点后通过](docs/evidence/data/v016/deviation-verified.png) · [49 个位置](docs/evidence/data/v016/positions.csv)。检测头试移 2 mm 时公称间隙达标，装偏 −0.2 mm 后只剩 0.8 mm。实际位置不能越过 2.5 mm 时，助手建议补查 2.25 mm。点击后重算，得到有余量的位置。只验证一项轴向安装偏差。依据不足时保留待复核状态。

**V0.15 让固定邻件参与避让。** [打开 STEP 评估](http://127.0.0.1:7310/?support=1&incoming=1) · [用三个样件跟做](docs/NEIGHBORS.md) · [三维定位](docs/evidence/data/v015/neighbor-result.png) · [邻件自身挡轴](docs/evidence/data/v015/neighbor-veto.png) · [八组复算](docs/evidence/data/v015/positions.csv)。将另一条评估固定在总装中。检测头沿 +X 移 1.5 mm 虽可取轴，离挡块却只有 0.5 mm。两处都要留 1 mm 时，五个位置中仅 +2 mm 满足公称条件。可单独另存后按原工位复算。尚未核查检测头移位全过程与公差余量。

**V0.14 试算新件避让。** [进入比对](http://127.0.0.1:7310/?support=1&compare=1) · [跟做示例](docs/ADJUSTMENT.md) · [初选与补查](docs/evidence/data/v014/adjust-auto.png) · [局部叠加](docs/evidence/data/v014/adjust-local.png) · [23 个位置](docs/evidence/data/v014/positions.csv)。确认新件可沿某一总装轴试移后，输入「取轴至少留 1 mm」和工程依据。助手复核各位置的安装与取轴，提示应补查的位移。可手改、另选并单独保存评估。仅按公称几何判断，测量功能和尺寸链仍需复核。

**V0.13 找到挡住取轴的改动。** [比对两份 STEP 评估](http://127.0.0.1:7310/?support=1&compare=1) · [跟做样例](docs/COMPARISON.md) · [三维增减料](docs/evidence/data/v013/compare-regions.png) · [查看干涉位置](docs/evidence/data/v013/compare-sweep.png) · [七组复算](docs/evidence/data/v013/changes.csv)。两版检测头体积相等，安装间隙同为 3 mm。把 56 mm³ 的薄耳移到内侧后，取轴六个节点都分离，整段却有 8 mm³ 交叠。核对局部基准后，用同一位置和当前工位复算两版。仅限受信毫米制单实体和已有 Ø32 工位，保留原设计。

**V0.12 保存试放，跨会话复核。** [进入工作台](http://127.0.0.1:7310/?support=1&incoming=1) · [跟做三种变化](docs/REVIEWS.md) · [右移 2 mm](docs/evidence/data/v012/review-move.png) · [旧件放到新工位](docs/evidence/data/v012/review-rebase.png) · [离线复算表](docs/evidence/data/v012/changes.csv)。检查外来 STEP 后可明确保存原件、来源、位姿和工位依据。重开按原工位复算，在现版复查后另存，分别看原件、位姿、座体和路径的变化。已采用工程不受影响。

**V0.11 在总装中试放外来 STEP。** [打开评估页](http://127.0.0.1:7310/?support=1&incoming=1) · [试放操作](docs/INCOMING.md) · [合成检测头](docs/evidence/data/v011/bridge.step) · [三维复现](docs/evidence/data/v011/incoming-sweep.png) · [独立复算](docs/evidence/data/v011/checks.csv)。选择受信毫米制单实体，按总装轴输入位置和旋转，再查安装与取轴。在初始 Ø32 工位套用 H01 位姿，六个点均分离，整段直升却有 8 mm³ 干涉。可改位姿复查、切回原工位和下载记录。仅临时评估，原工位及任务不变。

**V0.10 在模型上追问任务。** [进入联合页](http://127.0.0.1:7310/?support=1&brief=1) · [接手并试改](docs/DIALOGUE.md) · [看行程反例](docs/evidence/data/v010/talk-probe.png) · [已采用样件](docs/evidence/data/v010/talk-v010.zip)。接手 Ø32 任务后，问「还差谁的条件」，给出偏差和依据，再试「退销别动，上限收紧到 84.7 呢」。工作台复算，能在三维上看少让一步会损失多少间隙。当前仅支持本地受控短句。保存、采用仍由工程师确认。

**V0.9 保存和接手设计任务。** [进入联合页](http://127.0.0.1:7310/?support=1&brief=1) · [跟做两份委托](docs/TASKS.md) · [查看实测](docs/evidence/EV-0046.md) · [已采用样件](docs/evidence/data/v09/task-v09.zip)。控制组先给了让位偏差，机械和量测的条件还没到。可以把各项委托分别保存到项目，重开后补条件、看模型并重算。只在明确采用后形成工程修订。工位改版时先看差异，保留手改和旧任务。当前仅限 Ø32 合成工位。

**V0.8 评估上游条件改版。** [进入联合页](http://127.0.0.1:7310/?support=1&brief=1) · [分项录入与改版](docs/ALLOWANCES.md) · [可复算工位](docs/evidence/data/v08/allowance-v08.zip)。采用检测头 B 后，在「偏差与来源」试改控制组的实际让位精度。对照同一原动作的改前、改后间隙，再看仅改 0.1 mm 让位的方案。支持未知、撤回来源和整组撤销。仅使用合成边界，依据由工程师录入。

**V0.7 从净空目标比较取轴方案。** [打开联合试算](http://127.0.0.1:7310/?support=1&brief=1) · [跟做与反例](docs/BRIEF.md) · [可复算交接包](docs/evidence/data/v07/brief-v07.zip)。先核对并接收检测头 B。输入“Ø32 端面定位，净空至少 1 mm，尽量少走，先给我比较”。核对缺项，主动选择演练偏差后查看三维、端面极限和退销条件。可以锁定动作、改偏好，最终只采用一次。本轮仅支持合成工位与受控中文。

**V0.6 在总装中设计端面止挡。** [进入止挡](http://127.0.0.1:7310/?support=1&stop=1) · [操作与依据](docs/STOP.md) · [预案交接包](docs/evidence/data/v06/stop-v06.zip)。采用 B、绕让和 +Y 端面定位尺寸链后，输入“先查端面止挡”。对比固定销起抬时的滑擦和先退销的净空。可改销径、底脚和行程，重建导向座与销。未确认基座紧固、驱动与重复定位能力。

**V0.5 校核取轴时的轴向尺寸链。** [打开工作台](http://127.0.0.1:7310/?support=1&axial=1) · [操作与公式](docs/AXIAL.md) · [可复算样件](docs/evidence/data/v05/axial-v05.zip)。在已采用检测头 B 和绕让路径的工位里，输入“先查轴向尺寸链”。留空先看余量，载入演练值后对照公称 2 mm 和最不利 0.85 mm。可换定位基准、改偏差、试算新路径。只核一个位置的轴向条件，止挡实体与全程公差仍待验证。

**V0.4 在三维工位里试算取轴路径。** [打开路径设计](http://127.0.0.1:7310/?support=1&route=1) · [操作手册](docs/ROUTE.md) · [交接包](docs/evidence/data/v04/route-v04.zip)。先核对并采用检测头 B，输入“净空 1 mm，先查 Ø32 取轴绕让”。可拖动滑杆查看轴件位置，手改首抬和让位量，再比较四段公称扫掠、行程与余量。只查与采用分开。工位仍缺实际抓手、线缆与公差动态验证。

**先看检测头改版。** [打开边界件](http://127.0.0.1:7310/?support=1&head=1) · [按步骤试用](docs/BOUNDARY.md) · [演练包](docs/evidence/data/v03/boundary-v03.zip)。目前只识别本项目登记的两份合成 STEP。旧工位沿用原方盒，可先只查并采用 A，再与 B 比较。接收 B 后保留手改座，同时标明 Ø32 装卸受阻。

**试改两规格支承座。** [打开换型设计](http://127.0.0.1:7310/?support=1)或[阅读操作与边界](docs/SUPPORT.md)。保留 V0.1 的参数化支架、共享实例、拆出检查及独立截面试算。自然语言默认在本地解析。DeepSeek Harness 只做了隔离回放。通用设计、外部 CAD 接管、多人协作与整机交付仍是研发目标。蓝图 V1.1 对应文档基线 v0.25，38 项需求、227 组验收与测试。

## 先试一次改型

已配置的 Windows 工作区可双击 [Start-CAD.cmd](Start-CAD.cmd)，或打开运行中的[本地工作台](http://127.0.0.1:7310/)。新副本先按[开发说明](docs/DEVELOPMENT.md)安装依赖。客户端为 React、TypeScript 和 Three.js，工程服务使用 Python、FastAPI、PostgreSQL 与版本化 S3。原生模型由 SolidCraft 重建，OCCT 另外读取 STEP。

1. 打开 6 mm 的 L 形支架，点 **正对安装面查看**，点击底面并输入「加厚到 8 mm，安装面和两通孔不动」。
2. 对比原版与候选，展开 **几何复核**。采用后重开，分别从 8 试改 7 和 9。可导出原件、交换模型或完整交接包。
3. 从顶栏项目菜单进入[双支架装配](http://127.0.0.1:7310/#pair)、[拆出检查](http://127.0.0.1:7310/?withdraw=1#pair)或[工位截面试算](http://127.0.0.1:7310/?station=1)。退出时双击 [Stop-CAD.cmd](Stop-CAD.cmd)。

[使用手册](docs/WORKBENCH.md) · [环境与测试](docs/DEVELOPMENT.md) · [本轮实测及限制](docs/evidence/EV-0064.md) · [变更与回退](docs/changes/CHG-0051.md)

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
