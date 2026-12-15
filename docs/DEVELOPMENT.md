# V0.59 开发、隔离运行与恢复

修订 r59 · 工作区实现说明 · 维护角色为研发与工程服务负责人 · 2026-12-15

[使用手册](WORKBENCH.md) · [本轮证据](evidence/EV-0096.md) · [受控范围](changes/CHG-0083.md) · [长期契约](contracts/CON-0012.md)

## 1　Windows 开发机

以下命令从仓库根目录执行。目标为 Windows x64、PowerShell、Python 3.11、uv、Node.js 24、npm 与可运行 Linux 容器的 Docker Desktop。需要已获准使用的本地 MinIO 服务端程序和独立 Docker 卷的可用空间。开发入口会启动自己的服务，只监听本机回环地址。应用不要求在本机另装 PostgreSQL 服务或其他 CAD 软件。

```powershell
uv sync --frozen --extra agent --python 3.11
npm --prefix web ci --no-fund --no-audit
npm --prefix web run build
docker image inspect postgres:16-alpine --format '{{.Id}}'
```

若本机没有该公开镜像，执行 `docker pull postgres:16-alpine`。启动脚本使用 `--pull never`。依赖安装与获取外部发行包需要网络。开发的维度与工位演练在依赖已备妥时均可离线完成。

首次使用时，按下列方式之一配置 [SolidCraft 0.62.0](https://github.com/tangency-labs/solidcraft/releases/tag/v0.62.0)。[安装脚本](../scripts/solidcraft.py)只提取对应的 CLI 文件并核对发行压缩包的 SHA-256，发现目标文件存在时会停止。已准备好的工作区可直接跳过下载。

```powershell
.\.venv\Scripts\python.exe scripts/solidcraft.py --platform windows-x64 --dest .runtime/bin
```

也可通过 `--archive` 指定已下载的相同压缩包。已有程序时设置当前进程的 `CAD_SOLIDCRAFT_CLI` 指向可信可执行文件。开发入口按显式变量、仓库私有目录、PATH 顺序查找程序，并在重建前检查版本。MinIO 按 `CAD_MINIO_BIN`、PATH、`C:\minio\minio.exe` 查找。设置变量只需在当前 PowerShell 会话进行。不要在仓库配置中写密钥。

```powershell
.\.venv\Scripts\python.exe dev.py --open
```

服务默认在 [127.0.0.1:7310](http://127.0.0.1:7310/) 提供构建好的网页与同源 API。另一个窗口可用 `.\.venv\Scripts\python.exe dev.py --stop` 请求正常退出。自选端口时启动和停止都加相同的 `--port` 值。启动、停止快捷入口分别是 [Start-CAD.cmd](../Start-CAD.cmd) 和 [Stop-CAD.cmd](../Stop-CAD.cmd)。如果需要前端热更新，保留工程服务运行，执行 `npm --prefix web run dev` 并打开 Vite 在本机输出的地址。后端代码变更需要停止并重启工程服务。

### 程序与数据位置

| 位置 | 内容 | 处理原则 |
|---|---|---|
| `.runtime/bin`、`.runtime/linux-bin` | 两个平台独立的 SolidCraft 程序 | 不入库。换版本前重新验证参数、孔、坐标系与原件兼容 |
| `.venv`、`web/node_modules`、`web/dist` | 本机依赖和页面构建结果 | 可按锁文件重新生成 |
| `.data/local.json` | 独立工程标识和随机凭据 | 不打印、不上传。限制本机目录访问，备份需加密 |
| `.data/objects` | 专属 MinIO 存储和对象历史 | 只能由本工作区的一个 MinIO 写入进程使用。不得替换为原业务目录 |
| Docker 卷 `cad-design-<工作区随机标识>` | PostgreSQL 16 数据和修订记录 | 启动器校验卷归属。专属库中用非超级用户访问 |
| `.data/launcher.lock` 和服务标记 | 本机独占启动、同一会话的停止请求 | 崩溃时由操作系统释放独占锁。切勿同时开两个程序指向同一存储 |

从容器标识读取 5432/tcp 的结构化绑定列表。仅在结果为 null 或空列表时等待，最多查询 12 次，每两次间隔 0.25 秒。仅接收唯一的 127.0.0.1 绑定和 1 至 65535 的十进制端口。非法配置、多个绑定和异常输出立即中止。见[启动器测试](../tests/test_launcher.py)。

首次启动创建全新卷和私有存储。后续启动只匹配该工作区标识。启动器若被中断，会核对存活的本工作区容器名称、标记、卷、镜像和回环端口，核验通过后可重新连接。停机时只关闭本进程新建的容器。重新连接到先前保留的容器时，停止网页服务后该 PostgreSQL 容器可能继续运行。不要批量清理 Docker 容器、卷或 MinIO 目录。

## 2　一次操作如何落到工程

1. [工作台](../web/src/main.tsx)从后端取得已采用修订。三维视口使用实际边界面的三角化结果，点选时把实例、定义版本、面类别和该版网格的面编号一起传回。树选择则按对象类别解析。面编号仅在对应版本有效。
2. [API](../server/api.py)校验基线、实例、定义及面编号。[指令解释](../server/intent.py)把请求分成量测查询、拆出检查或板厚试算。查询不写候选。手改表单始终以安装面为基准。选到其他面后发送改厚请求会被拒绝。
3. [重建器](../server/engine.py)只打开应用自身生成并核对的原件。每次用独立临时目录和新的 CLI 进程读取父版、修改驱动、另存原件，再重新读取并导出 STEP 与特征历史。CAD 子进程不传数据库、模型或对象存储凭据。
4. [独立量测](../server/inspection.py)从 STEP 重新读取实体和面。要求单实体有效、外包尺寸及安装面保持、厚度符合目标、孔位孔径及贯通符合、体积符合解析参考值。另查原件含实际驱动和贯穿切除。任一检查失败即不交付候选。显示网格不参与以上判定。
5. [版本化对象](../server/storage.py)先入专属桶。清单逐项保留对象版本号、字节数及 SHA-256，读回后才可写候选。版本缺失或摘要错误会阻止读取或采用。禁止以同名最新对象代替旧版。
6. [工程服务](../server/projects.py)用 [PostgreSQL 表](../server/schema.sql)保存唯一现行修订、编辑代次、候选和操作回执。工程采用流程中，重计算与 S3 读写置于提交锁之外。独立评估的锁范围见下文。采用时锁定工程行，重查基线、代次、候选与清单，在一个事务内追加修订、更新现行指针和保存回执。同操作同载荷只推进一次。不同载荷复用编号会冲突。
7. 取消和手改会提高当前编辑器的代次。前端丢弃迟到响应，服务端拒绝过期采用。已写入但作废的候选对象暂时保留。过期限制不能代替垃圾回收。此版没有自动回收器、租户授权、灾难恢复或生产级审计。

### 本地 HTTP 接口

路径前缀为 `/api/projects`。下表的支架工程标识为 `bracket` 与 `pair`。`support` 使用独立的试算与交接接口。写请求需 JSON 和 `X-Cad-Intent: local-workbench`。该头配合同源浏览器限制使用，不能认证操作者。单独的 `GET /api/health` 只表明服务启动，判定实际可用还要读取工程。

| 方法与相对路径 | 主要输入 | 输出与副作用 |
|---|---|---|
| GET `/{project}` | 工程身份 | 已采用修订、实例、位姿、报告、网格、历史、模型开关。不会返回存储凭据 |
| POST `/{project}/preview` | client、epoch、base、instance、definition、face，可选 face_index。instruction 与 thickness 二选一 | inspect 与 withdrawal 只读。preview 返回候选编号及独立复核的实例 |
| POST `/{project}/interrupt` | client 与更高的 epoch | 旧请求失效。已采用修订不动 |
| POST `/{project}/commit` | client、epoch、base、operation，candidate 与 restore 二选一 | 采用或恢复，返回修订号与是否重放 |
| GET `/pair/withdrawal/{revision}` | 当前装配修订 | [拆出检查](../server/assembly.py)，返回两个定义编号与五个位置的最短距离及公共体积 |
| GET `/{project}/files/{revision}/{instance}/{filename}` | 原件 design.sc 或交换件 design.step | 下载一个所选修订实例 |
| GET `/{project}/handoff/{revision}` | 所选修订 | [交接包](../server/handoff.py)，含所有实例的已采用快照和 V01，省略服务端存储标识、密钥和聊天 |

[换型支承座](../server/support.py)采用同一套基线比较、试算代次和提交去重。GET `/support` 首次创建两件单独的定义，后续读当前已采用版。POST `/support/study` 需要 client、epoch、base、dev 与 locked，再选 instruction 或 action。check 只读。preview 计算合格组合。manual 需要 manual.diameter、angle、height，仅重建所选配置。安装位置与合成工位由服务端管理。读写流程及请求范围见[操作说明](SUPPORT.md)。

GET `/support` 的 catalog 是发布目录，boundary 是当前工位对已采用边界的几何检查。新建用 A，原清单没有 boundary 则仍指向 BOX。两份 STEP 位于 [server/heads](../server/heads)，随代码按摘要冻结。部署时保留旧版原件。缺文件、字节、坐标或单位不符即停止加载，不尝试替换。

POST `/support/boundary` 接收 client、epoch、base、revision（A 或 B）、sha256 与 action。`check` 在计算前后核对基线，返回 before、delta、boundary 和 proof，不存候选。`prepare` 须传回 proof，有接触或干涉时还须 `accept_blocked=true`。服务端复算后保存候选，需另行提交。取消或换代后旧候选不可提交。proof 绑定基线、前后几何检查与差集，只用于识别过期结果。操作见[边界件](BOUNDARY.md)，反例见[接口与服务测试](../tests/test_boundary.py)。

POST `/support/route` 用于已采用 B 的 Ø32 轴。必填 client、epoch、base、action 和 clearance。clearance 为目标净空，单位 mm。省略 lift 和 offset 时按几何推算，同时给出则查手改值。正数 offset 表示沿总装 −Y。范围和步距见[操作说明](ROUTE.md)。`check` 返回试算、基线、当前边界依据和 proof，不产生候选。`prepare` 须带回匹配的 proof，按同一组输入复核后才保存候选。受阻、旧基线、修改后沿用 proof 或重复采用相同参数均拒绝。

已采用的工位清单只保存路径规则、依据和三个参数。GET `/support` 的 route 是当前采用的重算结果。routeRetired 表示条件变化导致旧路径停用，routeReview 仅为 B 仍在时对原参数的重查。更改后须重新明确采用。旧工位缺少路径字段时不自动推断。离线包包含直上证据和已采用的绕让。详见[路径计算](../server/route.py)和[反例](../tests/test_route.py)。

POST `/support/interrupt`、POST `/support/commit` 和 GET `/support/handoff/{revision}` 沿用上述代次、提交及下载语义。复用原表，支承的双配置、工艺和定义存在清单内，支架专用的 thicknesses 留空。原有存储前缀维持不变。不要通过替换对象最新版本来采用模型。

主要响应状态为 409 基线或对象冲突、422 超出能力或校核不通过、503 依赖存储待恢复。遇到 409 先核对当前采用版。遇到响应丢失要以同一操作编号重试。切勿把模型输出直接拼成脚本、路径、SQL 或可授权的正式修订。

## 3　模型模式和资料范围

默认显示「本地指令」。该模式做受控语义匹配，支持中文查询和明确的绝对板厚修改。工位截面使用 [RULE-0006](rules/RULE-0006.md)，拆出使用五次实体关系计算。没有启用通用推理或项目经验自学习。

可选链路安装 `agent` 依赖。只有获得外发及费用授权后，才由服务端安全注入 `CAD_ENABLE_DEEPSEEK=1` 与新的 `DEEPSEEK_API_KEY`，并由操作者在网页中主动勾选。用户曾贴入聊天的令牌不应继续沿用。禁止将真实令牌写入仓库、构建参数、浏览器变量、交接包和示例命令。

[Harness 适配器](../server/harness_task.py)使用临时工作目录和独立 HOME，固定 `sdk-minimal` 及有限输出。官方服务的适配根路径为 `https://api.deepseek.com/anthropic`，由运行时附加 `/v1/messages`。外发范围限受支持词汇与一个含单位的板厚目标。受限文字、额外编号及其他信息会被拒绝。模型只能建议目标值，本地再次核对后才运行确定性重建。查询与手改不调用模型。回环测试不能证明所有未来版本的工具清单、计费、保密性或模型质量。生产启用前需要覆盖服务端出站限制、身份、终止和配额。
## 4　Linux 镜像与本机复核

镜像目标为 Linux amd64 单进程。先在本机校验平台内核，构建上下文只包含白名单中的代码、依赖清单、许可及该程序。[Dockerfile](../Dockerfile) 对解包的 Linux 可执行文件再次核对 SHA-256。运行用户为 65534。镜像不包含开发数据库、对象、凭据或工程师机器上的绝对路径。

```powershell
.\.venv\Scripts\python.exe scripts/solidcraft.py --platform linux-x86_64 --dest .runtime/linux-bin
docker build -t cad-design-workbench:v059 .
$env:CAD_LINUX_TEST = '1'
.\.venv\Scripts\python.exe -m pytest tests/test_linux.py -q
```

内核已存在时跳过第一行。镜像构建依赖公开基础镜像与 npm、PyPI。首次下载较大。开发机的[完整镜像回归](../tests/test_linux.py)采用 Docker Desktop 内置主机名连接本机新建的临时 PG、MinIO。它启动非特权应用容器、采用 8 mm、退出并替换容器，然后重放操作、分别试算 7 和 9、恢复并比对原件。同时验证支承座共角被拒、分角采用、检测头换版、路径采用与恢复、跨容器重开及 Windows 端重算 Linux 工程包。本轮在含偏差、定位销和邻件的直移记录上验证原单点和分工复算，另核对安装件碰撞、独立布置、沿总装 X 改型、带肩连接和三类原包跨版本重开。另用 M12 练习在换容器前后按相同回执复核 21 mm 孔距，检查独立任务不随项目版本漂移。保留工位下限、四段避让、显式另存、V11 重放与旧请求阻断。另验 V10 与 V01 两份评估在 V10 同位姿下的四段装卸，核对加料区仅与第三段交叠。另验跨容器复现 V01 的评估、在 V10 复查另存并在 V11 重开。继续核对初始工位和重开后已采用路线及止挡的外来 STEP 试放、过期工位拒绝。继续验证已保存的设计任务在新容器内通过对话补偏差与依据、收紧上限、复核反例再更正，再次替换容器后复查采用和撤销。此次实测复用本机上轮依赖层并核对应用文件，完整联网构建待复测。可以用 `CAD_LINUX_IMAGE` 显式选择同一代码构建的本地试验镜像。依赖的数据库与对象存储在这次容器替换过程中保持在线。镜像回归没有验证服务器灾难恢复。

### 服务启动契约

用单独的空 PostgreSQL 库、专属非超级用户和已启用版本化的私有 S3 桶。库用户需有相应 schema 的 USAGE 与 CREATE 及对本应用表的读写权。服务只需读取桶版本状态，在专属前缀写对象并按版本读取。无须授予用户旧库、旧桶或全局管理权限。首次启动会建表并生成两个支架工程，换型工程在首次打开时创建。切勿指向现有业务库或生产桶。

| 服务端环境项 | 含义 |
|---|---|
| `CAD_PG_DSN` | 专属 PostgreSQL 连接，生产前应验证 TLS 及服务端身份 |
| `CAD_S3_URL`、`CAD_S3_BUCKET` | S3 兼容端点及启用版本化的独立桶。采用 path-style 与签名 v4 |
| `CAD_S3_KEY`、`CAD_S3_SECRET` | 仅在运行时从密钥系统注入 |
| `CAD_S3_REGION` | 按服务提供方配置，默认 us-east-1 |
| `CAD_HOSTS` | 可选的额外可信主机名列表，以逗号分隔。不能替代身份认证 |

只在已准备以上隔离资源并通过当前进程环境安全注入变量后，才可在 Linux 主机上进行以下本地试验。默认关闭模型。将 7310 限定到主机回环。Windows 访问另一台主机时请通过获准的内网安全通道转发至本地。没有身份与权限系统之前禁止公网发布或混合多人的受限项目。

```bash
docker run --rm --read-only --cap-drop ALL --security-opt=no-new-privileges \
  --tmpfs /tmp:rw,exec,nosuid,nodev,size=1g -p 127.0.0.1:7310:7310 \
  -e CAD_PG_DSN -e CAD_S3_BUCKET -e CAD_S3_URL -e CAD_S3_REGION \
  -e CAD_S3_KEY -e CAD_S3_SECRET cad-design-workbench:v059
```

## 5　回归与离线交接

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
npm --prefix web run format:check
npm --prefix web test
npm --prefix web run build
.\.venv\Scripts\ruff.exe format --check tests scripts server dev.py
.\.venv\Scripts\ruff.exe check tests scripts server dev.py
$env:CAD_BROWSER_TEST = '1'
$env:CAD_SCREENSHOTS = '.runtime/qa'
.\.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_linux.py
.\.venv\Scripts\python.exe -m scripts.verify_handoff .runtime/qa/bracket-v02-handoff.zip --expect 8
.\.venv\Scripts\python.exe -m scripts.reopen_sample --trusted-package .runtime/qa/bracket-v02-handoff.zip --output .runtime/recheck.csv
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/support-v02.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/boundary-v03.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/route-v04.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/axial-v05.zip --rebuild
.\.venv\Scripts\python.exe scripts/check_axial.py .runtime/qa/axial-v05.zip
.\.venv\Scripts\python.exe -m scripts.check_routes
.\.venv\Scripts\python.exe -m scripts.compare_axial
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/stop-v06.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.check_stop .runtime/qa/stop-v06.zip
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/brief-v07.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.check_brief .runtime/qa/brief-v07.zip
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/allowance-v08.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.check_allowances .runtime/qa/allowance-v08.zip
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/task-v09.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.check_task .runtime/qa/task-v09.zip
.\.venv\Scripts\python.exe -m scripts.verify_support .runtime/qa/talk-v010.zip --rebuild
.\.venv\Scripts\python.exe -m scripts.check_dialogue .runtime/qa/talk-v010.zip
```

浏览器、服务和存储测试只使用新建的临时容器与独立目录。操作浏览器的测试使用无头 Chromium。视口面积测算从 canvas 的实际区域扣除覆盖控件及标注外接矩形，分开记录左右停靠状态。测试开关未设置时，浏览器或 Linux 用例会显示跳过。

- [离线核对](../scripts/verify_handoff.py)验证受信任的单件或双件交接包，按清单读字节，复核 SHA-256、版本关系、装配位置、报告及 STEP 几何。双件目标按左、右顺序指定，例如 `--expect 6 9`。不会运行包内原生模型。哈希只能证明内部一致性，尚无签名。
- [再编辑复核](../scripts/reopen_sample.py)只接受本地可信来源的 8 mm 单件演练包，实际加载 .sc 并创建独立分支，另造两条旧切深反例。输出路径必须为新文件，以免覆盖证据。不能用不明外来文件替代原件。
- [四种视口检查](../scripts/check_viewport.py)需要本机 7310 正在运行。执行 `.\.venv\Scripts\python.exe -m scripts.check_viewport --output .runtime/views.json`，输出用新路径。此命令仅打开支架并读取量测，模拟无 WebGL 和 WebGL 上下文丢失，未测试实际无显卡机器或生产大装配帧率。

浏览器回归中 support-v02.zip、boundary-v03.zip、route-v04.zip、axial-v05.zip、stop-v06.zip、brief-v07.zip、allowance-v08.zip 保留旧检查点名称，均按当前程序格式导出。旧格式兼容用 [V0.2 留样](evidence/data/v02/support-v02.zip) 及 [V0.3 留样](evidence/data/v03/boundary-v03.zip) 测试。离线重算可直接选用 [V0.4 留样](evidence/data/v04/route-v04.zip)。`scripts.check_routes` 以固定 V0.3 样本计算 120 组解析预期和几何判定，另比对 [11 条路径记录](evidence/data/v04/compare.csv)。需要另存时加 `--output` 和全新文件路径。运行 `python -m scripts.make_heads .runtime/heads-recheck` 可在空目录重制发布件，按 [登记值](../server/boundary.py) 比较字节。不同导出器可能生成不同字节，勿自动更新摘要或覆盖旧原件。

### Ø32 轴向校核接口

入口与单位见[工程师手册](AXIAL.md)。`GET /api/projects/support` 给出当前修订、采用路径、`axialExamples`、有效的 `axial` 和上次失效后仅供再填的 `priorAxial`。工程尚无采用记录时字段可为空。只在当前已采用的 Ø32 绕让路径上计算。

1. 向 `POST /api/projects/support/axial` 提交客户端 UUID、递增操作序号、基版、动作和输入。以下假设已有第 8 版和 10 mm 绕让。实际调用从当前工程读取基版，使用自己的客户端标识。空数组用于核对尚未分配的余量。

```json
{
  "client": "4f386077-b3c9-476b-8803-a43702ccdbb8",
  "epoch": 1,
  "base": 8,
  "action": "check",
  "inputs": { "direction": "+Y", "datum": "center", "links": [] }
}
```

2. 每环结构形如 `{"key":"locate","gain":-1,"low":-0.15,"high":0.15,"source":"manual"}`。中心定位依次使用 edge、travel、locate、length，倍率 1、1、−1、−0.5。端面定位用 `end` 且去掉 length。演练值来源为 `sample`，修改后用 `manual`。同一环不能重复。未提供的环从数组中省略。服务端返回 `base`、`result` 和 `proof`，只查前后核对当前修订。
3. 明确采用完整且达标的结果时，用相同输入和返回的 `proof` 将动作改为 `prepare`。服务端复算并比较基版和整份结果的摘要。候选仍需经工位原有提交接口和操作 UUID 才会写入新修订。相同请求重试复用操作 UUID。过期冲突需重读工位。保存的 `basis` 绑定规则、路径配方及规范化输入。详情见[校核实现](../server/axial.py)与[工位事务](../server/support.py)。
4. 含有效校核的 [0.5 交接包](evidence/data/v05/axial-v05.zip)保存 `current/axial.json`。运行 [verify_support](../scripts/verify_support.py) 核清单、输入、重算结果和几何，再用 [check_axial](../scripts/check_axial.py) 按实际运动节点独立枚举。可附加 `--output .runtime/corners-new.csv` 写到新文件。后者只查登记 B 版的轴向极限，不验证整包或来源签名。限可信演练数据。

### 端面止挡 S01

采用 B、绕让及端面尺寸链后，工位服务可按 [S01 演练](STOP.md) 生成提案。坐标与装配边界来自当前工位。请求使用与尺寸链一致的客户端、操作序号和基版。

```json
{
  "client": "5789c315-46f1-4037-b61a-acde6ed1a789",
  "epoch": 12,
  "base": 11,
  "action": "check",
  "inputs": {"diameter": 10, "foot": 15, "stroke": 2}
}
```

- `POST /api/projects/support/stop` 的 `check` 只读并返回结果、基版和证明摘要。可用负行程或不合理的底脚试查，问题见 `issues`。未采用端面依据时拒绝。所有驱动 0.1 mm 步距。
- `prepare` 复用输入并附返回的 `proof` 及显式 `concept_only: true`。重算通过才返回待提交候选，使用工位原有提交协议。证明摘要排除视图网格。已采用的 `stop` 由驱动与依据重新生成。旧依据失效后 `priorStop` 仅保留上次驱动。预案保存在修订清单，无新增表。
- [几何实现](../server/stop.py)用 OCCT 重建局部实体和扫掠。旧两座仍使用 SolidCraft。交接新增 stop.json、guide.step、pin.step。即使未加 `--rebuild`，[整包工具](../scripts/verify_support.py)也会重建止挡并比较两个方向的实体差集。该开关额外重建两座。[标准库工具](../scripts/check_stop.py)读取可信包，复核端面极限、体积、安装条件与分段最小距离，可追加 `--output .runtime/stop-new.csv` 写新文件。
- 浏览器回归依次进入 V11 端面定位、V12 止挡采用和 V13 撤销。Linux 容器回归使用独立工位。本地文档的工作台版本号与工程内修订序号含义不同。

### 一次取轴委托

[前端表单](../web/src/BriefPanel.tsx)与工作台委托框都调用 `POST /api/projects/support/brief`。以已接收 B 的工位为基版。字段和状态转换见 [API](../server/api.py)、[工位服务](../server/support.py) 和[求解器](../server/brief.py)。

```json
{
  "client": "5789c315-46f1-4037-b61a-acde6ed1a789",
  "epoch": 3,
  "base": 3,
  "action": "check",
  "instruction": "Ø32 端面定位，净空至少 1 mm，尽量少走，先比较"
}
```

1. `instruction` 仅用于 `check`，上限 180 字符。也可将它替换为唯一的 `conditions` 对象。两种入口互斥。示例如下，`sample` 需要用户主动选择。存在端面依据时应传 false，沿用采用版。
2. `check` 不创建工程修订，返回 `result` 和 `proof`。核对 `context.requirements`、`context.inputs`、`protected`、`rows` 和 `best`。修正条件后重新请求。证明摘要覆盖基版、来源、动作、限制项、候选与排序，排除视图网格。
3. `prepare` 只能携带核对过的 `conditions`，还要携带 `proof`、选中行的 `choice` 和显式 `concept_only: true`。服务重算并拒绝错误证明、过期基版、未通过或无实质变化的行。将返回的 `candidate` 与同一 client、epoch、base 及唯一 operation UUID 交给 `POST /api/projects/support/commit`。重试同一提交沿用 operation。发生冲突应读回当前状态后重新比较。
4. 一次提交同时写入 route、axial、stop、brief。后续单独采用座、检测头、路径、尺寸链或止挡变更时相应联合判断退出。重开时从工位几何及记录的条件重新生成候选，校验实际选项与已采用三项。无需新建表。

```json
{
  "clearance": 1,
  "preference": "short",
  "sample": true,
  "maximum": 85,
  "offset": null,
  "stroke": null
}
```

所有长度为 mm，步距 0.1。净空 0.1 至 5，单程上限 0 至 200，让位 0.1 至 24，退销 0 至 12。后三项为 null 表示未限定。偏好为 short 或 margin。建议对照[工程算例](BRIEF.md)检查排序和未知项。

交接格式 `cad-design/0.7-support` 在有联合决策时带上对应阶段的 `brief.json` 与清单摘要。复核工具依次核验摘要、实体、单项计算和联合结论。另用 [check_brief](../scripts/check_brief.py) 在可信手改座样件上独立验算，不依赖服务或 OCCT。需要另存时附加 `--output .runtime/options-new.csv` 并指定全新路径。早期格式回归与镜像复用记录见 [EV-0044](evidence/EV-0044.md)。

### 试改有来源的端面条件

在联合试算请求中增加与 `conditions` 同级的 `changes`，可同时提供一至三个变更项。带上客户端、基版和序号。下例沿用当前端面数据，仅修订实际让位。计算与交接见[来源处理](../server/allowances.py)、[极限检查](../server/axial.py)和[评审样件](ALLOWANCES.md)。

```json
{
  "client": "5789c315-46f1-4037-b61a-acde6ed1a789",
  "epoch": 4,
  "base": 4,
  "action": "check",
  "conditions": {"clearance": 1, "maximum": 85, "preference": "short"},
  "changes": {
    "datum": "end",
    "direction": "+Y",
    "links": [
      {"key": "travel", "gain": 1, "low": -0.95, "high": 0.15, "owner": "控制组", "reference": "CTRL-B"}
    ]
  }
}
```

- 每个环一次。edge 和 travel 的 gain 为 1，locate 为 −1。区间成对输入，±2 mm 内至多三位小数。owner 和 reference 是简短标识，分别最多 24、56 字符。修订同一环不能重复上一责任方和依据的组合。此处仅作版本记录，未校验外部发布状态。整环撤回时换成 `{"key":"travel","gain":1,"withdraw":true}`，恢复未知。未列出的环沿用原始条件。
- 来源按已采用端面、明确载入的演练值、缺项三种情况建立。已有端面链时不允许覆盖为整套演练。新行标记 project。单项尺寸链可以沿用现有 project 行，直接改值要按 manual 重录，或回到联合页补齐新版依据。未提交的分项编辑只在浏览器当前面板内保留。
- 返回 `result.context.amendment` 记录初始输入、旧目标、来源和规范化变更。检查 `result.impact.original` 的 before、after、remaining 和 status。仅有原端面动作时提供这组对照。缺项时 after 为空，剩余额度只扣已知项。净空目标同时改变时，前后位置均按旧动作计算，剩余额度按本次目标衡量。若旧销行程可以保留且需要加大让位，可能出现 `repair` 行。行程、锁定及相同动作去重也参与筛选。
- `prepare` 随原有字段发送同一 changes，使用 check 返回的规范值即可。过期或改动依据须重新试查。候选提交协议不变。交接格式 `cad-design/0.8-support`，manifest 和 brief.json 保存联合信息，axial.json 中的项目环带责任方与依据。原始来源文件没有打包。
- [独立脚本](../scripts/check_allowances.py)默认读取 V0.7 留样作为比对基线，可用 `--base` 指定该样件的副本。用 `--output .runtime/impacts-new.csv` 写全新文件。脚本仅用于此受控对照，日常先用 verify_support 复核完整包。六种历史格式兼容实测见 [EV-0045](evidence/EV-0045.md)。

### V0.23　隔离的功能委托练习

[操作](PRACTICE.md) · [数据边界](decisions/ADR-0019.md) · [核查服务](../server/practice.py) · [交互](../web/src/Practice.tsx) · [场景](../web/src/PracticeView.tsx) · [本机重开](../web/src/practiceData.ts) · [记录](evidence/EV-0060.md)

启动程序照常连接开发环境的隔离 PostgreSQL 和 S3 兼容服务。练习路由不接收连接对象，不向项目、评估、任务和桶读写练习材料。前端在单独标签页按需载入。直接访问 `/?practice=1` 不发工作区 API 请求。可加 `&cpu`。没有给现有项目添加新字段。

#### 请求与状态

1. `GET /api/practice` 返回 source、原案、测点、原尺寸链、委托示例、原案网格及三档改孔、一个短工具的预览网格。它们仅用于交互。只读锚点为[原件目录](../server/lessons/)，来源包括 [V0.2 座体](evidence/data/v02/support-v02.zip)、[检测头](evidence/data/v011/bridge.step)、[邻件 H](evidence/data/v015/tab.step)、[旧核查](evidence/data/v022/joint-cases.json)的 blocked 条目和[孔距 22 的两件实体](evidence/data/v022/joint-v022.zip)。程序没有调用用户工程取得样本。
2. `POST /api/practice/plan` 要求 source 和 instruction，拒绝额外输入。服务仅识别有限完整短语，返回 mode、rows、suggested 与 preview。候选摘要绑定来源、授权、各行依据和推荐。只读允许回看原件，suggested 为空。换工具委托限原孔距，减料委托允许 19 至 22 四档。原工具仍可复核失败。两类 POST 均要求 `X-Cad-Intent: local-workbench`。
3. `POST /api/practice/check` 携原委托、来源、候选摘要、严格整数 pitch 和 driver、布尔 confirmed。重开时另带 expected。服务按自身数据重算选项、复查原尺寸链、生成未改孔的安装件与基座并用隔离进程读回公称和三个极限，再生成带孔两件及 F2，重新核查。原生生成按现有相同输入缓存，回执和两次实体复查每次重做。练习请求限同一进程一项，共用既有 STEP 复核通道。无排队或进度估算。等待中可返回，后台子进程仍受独立超时约束。计算占用、错来源、旧摘要和重开结果不一致返回 409，验证失败或委托越界返回 422，缺工作台声明返回 403。
4. 响应包含 choice、实际尺寸链及连接 proof、state、failed、unproven、pending、receipt 和网格。只有 pass 含 archive 和 sha256，前者是 ZIP 的 Base64。格式 `cad-design/practice-M12-1`。选原案时下载入口隐藏。改动委托或方案立即丢弃旧结果。页面的下载动作仅写可选本地索引 `cad-design.practice.m12.v1` 和浏览器下载，文件不会回传。服务端不接受 ZIP、原生模型、命令或新路径。不能把练习 API 当作通用文件导入。
5. 重开要求原包不大于 2 MiB，本机 Web Crypto 和本地存储可用。对整包 SHA-256 作同源匹配后，只提交对应的规范委托、候选参数、来源和原回执。必须重新确认重建。外来包摘要未匹配时不向服务发请求。无论本地记录内容如何，服务都不依据记录接收自定义计算或写工程。详见 [ADR-0019](decisions/ADR-0019.md)。

```python
# api 为指向本机工作台的 httpx.Client，预设上述工作台声明及 90 秒测试超时。
lesson = api.get("/api/practice").raise_for_status().json()
ask = {"source": lesson["source"], "instruction": lesson["intents"]["light"]}
plan = api.post("/api/practice/plan", json=ask).raise_for_status().json()
assert plan["suggested"]["pitch"] == 21
# 仅在工程师已确认该项演练的前提下
args = {**ask, "preview": plan["preview"], "pitch": 21, "driver": 13, "confirmed": True}
answer = api.post("/api/practice/check", json=args).raise_for_status().json()
assert answer["state"] == "pass" and answer["saved"] == 560.05
```

#### 复验与素材维护

```powershell
.\.venv\Scripts\python.exe -m scripts.check_practice
.\.venv\Scripts\python.exe -m pytest tests/test_practice.py tests/test_practice_evidence.py -q
$env:CAD_BROWSER_TEST='1'
.\.venv\Scripts\python.exe -m pytest tests/test_support_browser.py::test_practice_journey -q
# 以下测量使用已启动的 7310，在 .runtime 下指定一个新文件
.\.venv\Scripts\python.exe -m scripts.profile_practice --output .runtime/practice-local.json
```

[离线复核](../scripts/check_practice.py)仅用标准库且只读固定的两包。套件会在临时环境中实际重建并用已固定摘要的原生件改型。浏览器测试包含一个在真实计算通过后才释放的迟到响应。计时脚本在新浏览器上下文各走一次默认委托和 CPU 路径，读开发工作台和练习，未保存工程。输出包含合成任务回执、浏览器与渲染器信息。

[素材生成](../scripts/make_practice.py)只用于维护样本的干净副本，日常开发无需运行。它会写入 server/lessons，并用上一版原包的实际核查结果验证历史几何。需要重新制样时在隔离副本配置 SolidCraft，运行 `python -m scripts.make_practice` 后逐一审查原件、姿态、测点、网格和新摘要。更改原件、网格算法、运动、授权或核查公式须评估版本影响，保留原样及其历史结论，更新服务、离线脚本、新证据和引用。禁止静默接受摘要不一致的文件。

### V0.22　安装件与基座连接

[练习](JOINT.md) · [委托与尺寸](../server/joint_plan.py) · [接口服务](../server/joint.py) · [原生模型](../server/joint_model.py) · [几何复核](../server/joint_check.py) · [工作台](../web/src/Joint.tsx) · [证据](evidence/EV-0059.md)

#### 来源与处理次序

沿用项目内登记 [ADR-0018](decisions/ADR-0018.md)。四个同源 POST 使用前缀 `/api/projects/support/incoming/joint` 及 `X-Cad-Intent: local-workbench`。输入从实际核查通过的尺寸链响应继承。示例中的 stack 指 V0.21 工作流核查返回的 JSON 对象。

```python
basis = {
    "parent": {"request": stack["request"], "receipt": stack["receipt"]},
    "instruction": "允许下装，两件可开孔，安装件可加宽至 28 mm",
    "pitch": "22",
    "axis": None,
    "radial": "0.02",
    "turn": "1.5",
    "depth": "36",
    "hardware": "配套 F2",
    "process": "孔组 P6",
    "access": "装配 A6",
    "authority": "设计纪要 S2",
}
preview = {"basis": basis, "x": stack["source"]["pose"]["x"]}
```

1. `/preview` 仅计算尺寸。核对母件参数和上次预览摘要。返回 digest、上装空间缺口 top、下装孔组 pitch / axis、总宽 span、边界 range、净料 web、径向余隙 fit、角度上界 play、进给起点有向净距 room、禁止重建项 blocked 及预判不满足或待核项 misses。此时无几何和导出资格。给出的位姿与回执尚未访问项目核实。
2. 根路径使用 `{"basis": basis, "preview": plan["digest"], "confirmed": True}`，plan 为预览响应。正式重读原始工位、来件、邻件、测量职责和原生件，复核尺寸链、原回执、实际位姿与权限。由同一次计算把可信输入传给新增的几何核查。blocked 非空或未确认时拒绝。misses 允许做几何反例。返回 source、layout、proof、meshes、state、failed、unproven、pending、receipt。只有 state 为 pass 方可进入交接。修改条件后去掉试算与导出资格。
3. `/export` 取本次 request 与 receipt，正式复算，临登记前在事务中核对工位，返回格式 cad-design/mount-joint-1 的原始 ZIP。原始评估仍由同一外键标识。服务只接收结构化约束，执行服务端生成的 SolidCraft 命令。每个进程最多缓存 16 个按完整命令字节索引的原生结果，工位证据与核查回执每次重算。
4. `/reopen` 上传最多 2 MiB 原包二进制。依据整包 SHA-256 查项目登记，再核对包类型、回执及原评估，重建后比较完整记录。不会执行上传的命令。新包不能被旧入口接受，反向亦然。版次改变后可按历史复核，同版原评估可从原包恢复输入、再确认和改型。来源不符、篡改或过期新试算返回 409。缺依据、权限不足及未通过时导出返回 422，超长包返回 413。

#### 受控规格 F2-1

数字为十进制字符串，最多两位小数，单位 mm，转角按度。四项非空依据各不超过 64 个字符。允许孔距 18 至 26，轴线 X 可空或 30 至 39，单件孔位径向误差 0 至 0.20，转角上限 0.01 至 5，底部可用净深 10 至 90。仅支持直立紧固件、总装 Z 方向的平行孔和 Y 对称的两处接口。底面 Z 20，顶面 Z 30。底部阻挡边界按给定净深处的水平面局部截取。预设区间用于限制练习，工程师需按实际来源赋值。

「只查上装」保留全部改动锁。下装时须明确两件可开孔且给出安装件总宽上限 16 至 36。只接受 [permission](../server/joint_plan.py) 中完整命中的表达。对未授权对象不推断，无企业签审。加宽整段安装件，沿 Y 对称，保留原始 16 宽度范围的完整支承面。检测头 Ø5 接口仍保持原位。新增的孔不能侵入该范围。

- 带肩紧固件的头 Ø4.4，高 2，轴肩 Ø2.40 ±0.01，长 9.75，末端等效 Ø2，长 3.25。基座通孔 Ø2.80 ±0.02，安装件盲孔按 Ø2 深 4 表示。公称旋入 3，头部在基座下方承压。外部工装定位。理想圆柱体仅供占位，实际牙型、倒角、驱动接口、拧紧和材料均未验证。
- 最小单边余隙 = 0.185 − E − 2q，E 是原安装偏移，q 是每个零件的孔位径向误差。最低预留 0.02。最大单边间隙 0.215。孔中心距为 P。两处轴肩与孔同时相容时，名义孔距向量转过 θ 后与原向量的差为 2P sin(θ/2)。每端可用间隙及两孔位误差最多 0.215 + 2q，故转角上界取 2 asin((0.215 + 2q)/P)。该上界超过目标时列为 review，不可仅凭上界断言实物必定超差。校核安装时沿用原姿态，不推断转到极限后的测量性能。
- 令 L = f − t，B = 36 + p。f 为检测头贴面，t 为底脚内伸，p 为基座加长。H、J、K 分别为内伸、板厚和基座长度误差。孔中心 X 下界为 max(L + H + 2 + q, 31 + 1.41 + q)，上界为 min(B − K − 2.41 − q, B − K − 2.30 − E − q, f + w − J − 2 − q)。安装件与其孔共同偏移，E 在本件内的距离相消。自动选内缘和基座右边缘的公称中点，按 0.1 四舍五入，再夹到 0.01 网格范围内。最终逐项确认。若上下限无交集则不能放行。
- 总宽为不小于 P + 2(2 + q) 的最小偶数。装配件盲孔到边和孔底、基座孔到右端及支承座至少 1，头部到基座右缘至少 0.10，头下有效径向环宽至少 0.50，保留上游外侧界限。原装配与测量要求不随连接条件调整。上装比较仅为原截面公称必要条件，尚未授权的扩孔或换型不执行。
- 直线行程 14，紧固件原点为头下承压面中心。起点原点 Z 6，终态 Z 20。工具为头后方 Ø5 长 16 的回转包络。基座以下的各处进给按 Z −12 至 20、半径 2.5 + E + q 检查保守包络。起点距声明的下方边界须至少 0.5。两个位置同时显示，不能推断现场必须用两台工具。孔内靠解析径向余隙和轴向尺寸核实，未模拟螺旋传动。

#### 重建与交接

安装件局部坐标到总装的映射为 (f + w − x, −span / 2 − y, 30 + z)，基座为 (−36 + x, −24 + y, 20 + z)。由同一总装孔组反算两件各自的草图圆心。修改孔距时应用重新生成局部孔。原生件仍可分别编辑 wall、toe 或 length，手工改变其中一件不会更新另一件的孔组和上游回执。重新设计须重新确认与核查。

独立进程读回两件公称 STEP，核对单实体、孔数、孔向、范围、体积、贴合及原支承带。校验生成的 F2 STEP 与两处公称接触。以包络重新核查加宽安装件、进给通道、在场件及取轴扫掠。复核每个测点的最长中心线。原连接件包和尺寸链包格式不变，不新增数据库表。回退到 d65fcda 时前后端同时退回，保留项目登记、对象版本、原始评估和原包。新包仅在支持的版本中打开。

```powershell
python -m scripts.check_joint
python -m pytest -q tests/test_joint.py tests/test_joint_plan.py tests/test_joint_model.py tests/test_joint_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_joint_journey
```

### V0.21　安装件 X 尺寸链与改型

[工程师练习](CHAIN.md) · [约束与建议](../server/chain_plan.py) · [来源与交接](../server/chain.py) · [独立几何核查](../server/chain_check.py) · [基座原生件](../server/base_model.py) · [三维页面](../web/src/Chain.tsx) · [证据](evidence/EV-0058.md)

#### 请求和生命周期

沿用同源、`X-Cad-Intent: local-workbench` 和 [ADR-0018](decisions/ADR-0018.md) 的项目内登记方式。以下四个 POST 使用前缀 `/api/projects/support/incoming/chain`。取 V0.20 试算得到的完整 request、receipt 与 pose.x。正式核查会再读原评估和来源文件。例中 trial 为原响应。

```python
basis = {
    "parent": {"request": trial["request"], "receipt": trial["receipt"]},
    "instruction": "检测头和邻件不动，底脚可调，基座最多加长 1 mm，板厚最多减薄 0.5 mm",
    "datum": "base-left-x",
    "mount": "0.1",
    "toeTol": "0.1",
    "wallTol": "0.05",
    "baseTol": "0.05",
    "reserve": "0.1",
    "process": "机加公差 K1",
    "assembly": "装配 K2",
    "edge": "接口 K3",
    "authority": "改型纪要 M1",
    "manual": None,
}
preview = {"basis": basis, "x": trial["pose"]["x"]}
```

1. `/preview` 收 preview，纯算术，不访问项目存储、不核实来源、不注册回执。应用端可用它解释边界。返回原件 original、建议 proposal、可选手动方案 manual、权限 permission、最低尺寸改动及阻碍 need 和摘要 digest。摘要覆盖整个 basis 和派生结论。此时即使三项满足仍无正式结论。
2. 根路径接收 `{"basis": basis, "preview": plan["digest"], "choice": "proposal", "confirmed": True}`，其中 plan 是预览原响应，例子使用 Python 值。可选 original、proposal、manual。须先确认。服务按评估 id 和 seal、分工、原版及回执复核来源，拒绝公称失效，按实际位姿重算预览摘要。限制为原许可沿总装 +X，实际位移区间必须包含在原许可内。已有安装偏差时仅接收沿 +X 对称且与本轮共同偏移一致的记录，严禁叠加或缩小既有误差。方向、样件及母件要求沿用下方 V0.20。缺少依据时须补充后再验。每次重新测量仅涉及本次选定候选。
3. `/export` 收 request 和 receipt，分别取自正式核查响应。重新核查后只有 state 为 pass 方可登记。事务内再次校验工位，登记的外键始终指向原安装件评估。格式 cad-design/mount-chain-1。review.json 保留来源和原请求、解释、许可、矩阵、各极限与保守校核，receipt 排除自身、当前 head 和派生 meshes。基座左端局部原点平移至 (−36,−24,20)。基座长度参数名 length。原生件改型以实际驱动值为准。两个 seed 描述初始构造。
4. `/reopen` 仅收原包二进制，2 MiB 上限。先查项目登记的整包 SHA-256、来源及类型，再由服务重建、复现和逐项核对。旧工位只允许历史复核。浏览器在安装件未重新生成时也可按原评估与分工加载尺寸链包。任何外来包内命令和文件均不作为建模指令执行。错包、篡改、来源或回执不符、旧版新提交返回 409。参数问题或未通过时导出返回 422，超限返回 413。

#### 解释范围与边界

本地按分句完整匹配，支持逗号、分号、句号或换行和部分等义表达，见 [authority](../server/chain_plan.py)。必须锁定检测头公称位姿及邻件，必须允许调整底脚。未说明的基座和板厚可改量为零。「只改底脚」明确锁定两者。相同权限多次出现、否定、不明指示和单位不明均拒绝。允许基座公称加长 0 至 3、板厚公称减薄 0 至 2。未开放测量职责、外侧上限、净空或贴合下限的变更。手动方案用 `{"wall":"5.7","toe":"2.65","extra":"0.8"}`，自动与手动均受限。外部服务不参与决策。改型依据是操作者声明，无法核验签署人权限。

数字输入为非负十进制字符串，单位 mm，至多两位小数。共同偏移 E、板厚误差 J、基座长度误差 K 和额外预留 r 各为 0 至 1，内伸误差 H 为 0 至 1.5。整段板厚保持在 [4,8]，内伸保持在 [1,8]。四项来源各为 1 至 64 个字符。只有实际确认零误差时才可用零。此处是受控试用范围，不能从范围推断企业公差。

#### 最坏情况与选择

令 f 为公称贴面 X，w 是板厚，t 是内伸，p 是基座加长，A 是最低贴合宽度，O 是外侧上限。实际偏移 u、内伸误差 h、板厚误差 j、基座长度误差 k 独立取对应对称区间。头与板相对位置不变。左端 X 固定，基座长度误差只改变右边界。算法采用十进制数直接运算。

| 检查量 | 解析式或可行条件 |
|---|---|
| 底脚内缘、外缘、基座右端 | L = f+u−t−h，R = f+u+w+j，B = 36+p+k |
| 最小有向净空 | f−E−t−H−30 ≥ 1+r |
| 最小有向贴合宽度 | min(w+t−J−H, 36+p−K−f−E+t−H) ≥ A+r。实际接触宽度下限截在零 |
| 最大外侧 | max(f+E+w+J, 36+p+K) ≤ O−r |
| 内伸下限 | max(1+H, A+r−w+J+H, A+r+f+E+H+K−36−p) |
| 内伸上限 | min(8−H, f−31−r−E−H) |

以 0.01 网格选取尺寸。先保留允许的最大板厚，向下取整。再用内伸上限向下取整推算最小加长，向上取整。校验基座上限、板厚下限、内伸区间和改型权限。满足才给出许可内的候选，内伸取最接近原值的许可值。该优先顺序仅针对本模板。无解时 need 给出必要条件或触发的许可缺口，其他约束不一定能满足。没有搜索其他截面或优化材料、成本和刚度。量纲为 mm 的 margins 是相对原始要求的余量，reserveMiss 另列未达到预留的项。

#### 解析、样本和保守证明

- 首先读回两件公称 STEP。核对毫米制单实体、面数、外形、体积、实际贴合、通孔及总装变换。OCCT 按同一参数化截面的两个棱柱并合、扣除通孔构造极限样本。三组误差符号按 (u,h,j,k) 分别为 (−,+,+,+)、(+,−,−,−)、(+,+,+,+)，见 proof.cases。显示点取对应几何的最短线、交叠范围或有效宽度。样本印证解析极值。解析与回读数值差要求小于 1e−5 相应单位，判定仍使用原尺寸而非显示值。
- 按极限建立覆盖全部安装件的实体包络，填满通孔，包含从最内缘到最大外侧的材料。基座以最大长度建模。核对原支承座、轴、邻件、已有定位机构、加长区域以及每段取轴扫掠。检测头对固定实体及取轴扫掠用公称精确距离减去 E 作为保守下界，支承不可接触新件，只有声明的贴面允许接触。原工位其他已有连接不被重定义。未证明分离的情况列入 unproven，不能用空腔包络的重叠量宣称出现真实碰撞。
- 仅接受垂直立板内侧向 −X 发出的有效中心线，且发出点高于底脚最高处。共同偏移不改变 Y、Z 和轴面交点，长度为公称值加 u。固定坐标和头局部坐标中的最长段均覆盖较短段。按目标带、工作窗口、自遮挡、安装件与基座包络、在场件复核。各工作距离用原测量数值判定和临界策略。仍需独立核实精度、运动和测量能力。
- failed 记录解析失效、预留不足或明确的测量反例。没有确定反例且区间未证实则为 review，缺证和 fail 均不能导出。待核范围 pending 还包含连接、防转、制造、装配、其他方向、带件调节、材料和受力、实际测量和基座接口。公差链仅覆盖直线平移与尺寸变化，角度误差和相关偏差需另算。

#### 复核与恢复

```powershell
python -m scripts.check_chain
python -m pytest -q tests/test_chain.py tests/test_chain_geometry.py tests/test_chain_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_chain_journey
```

表结构不变，复用安装件登记表，按原始包和类型复核。保留数据库、对象版本、原始评估及所有原包，前后端可一起退回 2e73cf0。旧版本只识别原先的单件包，应在兼容版本使用新格式，不要把尺寸链包交给旧版重开。

### V0.20　受控检测头安装件

[操作练习](CARRIER.md) · [草案与历史包决策](decisions/ADR-0018.md) · [接口与来源复核](../server/carrier.py) · [原生件](../server/carrier_model.py) · [OCCT 复核](../server/carrier_check.py) · [三维交互](../web/src/Carrier.tsx) · [独立复算](../scripts/check_carrier.py) · [证据](evidence/EV-0057.md)

#### 工程输入与版本

以下三个 POST 均以 `/api/projects/support/incoming/carrier` 为起点，沿用同源和 `X-Cad-Intent: local-workbench`。先在当前工程保存带测量记录的评估。以返回的 item 构造请求。用真实来源替换演练值。

```python
request = {
    "review": item["ref"],
    "station": "A",
    "interface": "rear-x-5",
    "pad": "base-top-30",
    "joint": "face-pad",
    "headSource": "检测头接口 H12",
    "baseSource": "支架布置 F03",
    "outside": "40",
    "bearing": "5",
    "wall": "6",
    "toe": "3",
    "confirmed": True,
}
```

1. 根路径发 JSON。review 使用原 id 及 seal，单点用 single，分工用 A 或 B。按原记录重开，复核工位版次、比较双方与试算证据。按 layouts 的 index 在升序去重的 positions 中取出本处位姿和职责。只用此处通过的公称样本及来源。接受内侧薄耳原文摘要，X 在 26 至 34，Y 0、Z 60、绕 Z 90°，其他转角 0。外侧面、基座与接合方式是单一已声明组合。两个来源各 1 至 64 字，须通过评估标签检查。数字是最多两位小数的字符串，范围见[操作表](CARRIER.md)。confirmed 必须为布尔真，未声明字段拒绝。
2. 返回格式 cad-design/carrier-1。pose 是实际使用的总装位姿，source 保存原试算回执、请求、邻件和取轴要求。request 保留设计约束。geometry 包括坐标变换、外形、体积、对孔、接触、路径、测量和问题列表。nominal 仅代表所列公称几何项通过。pending 不因原检测头的测量或偏差证据而清空。receipt 对正文排序编码后求 SHA-256，排除自身、显示 mesh 和当前 head。相同几何不要求原生容器内部编号、时间戳和 ZIP 字节稳定。
3. `/export` 收 JSON，内含原 request 与 receipt。服务先重算和核对，只在 nominal 为真时组包。登记前在事务内再次核实现行工位。新表 [cad_carrier_exports](../server/schema.sql) 按项目和包摘要去重，记录项目内的来源评估、回执和时间。整包由下载者留存，不上传对象存储。没有修改既有工位、任务或评估的操作。
4. `/reopen` 收原始 ZIP 字节，限 2 MiB。先查本工程已登记的整包摘要，再读 review.json。核对来源和回执，调历史工位及原评估复算，逐项比对正文。服务不会解压客户包到磁盘，也不会运行上传的建模命令。已知模板按内部参数生成，可复用当前进程的已生成结果。客户端只允许在原评估中载入重开结果。工位已变时仍可看证据，拒绝按旧工位试算与导出。错误的参数或未通过的导出为 422，过期版次、回执或未登记整包为 409，超长为 413。摘要依赖项目库可信性，不构成签名或身份认证。

#### 几何构造及失败处理

- 由总装检测头位置求 f = X + 6。孔轴固定为 Y 0、Z 67。立板高度 46，跨 Y 16。w 为立板和底脚共用板厚，t 为内伸量。初始建议尝试 w = min(6, 外侧上限 − f)，t = min(8, f − 31)，向下取至 0.01。若厚度、内伸量或贴合下限不可满足，或出现邻件、取轴、测量等其他问题，不给该尺寸建议。前端初填值会夹在输入域内，仍须确认和实算。
- SolidCraft 0.62.0 先建立 XZ 六边截面。按水平、垂直关系与四条驱动尺寸定形，向 −Y 拉伸 16。YZ 面上以局部 (−8,37) 为圆心切 Ø5 通孔。参数历史必须保留两处 wall 和一处 toe。每次用受控种子改参、保留新原生件并重新导出 STEP。进程最多缓存 16 组尺寸。种子默认 6 和 3，最终尺寸看原生件及 request。总装矩阵按三行四列展开，局部 (u,v,h) 映射为 (f+w−u,−8−v,30+h)。围绕 Z 的两轴反向保持右手坐标系。
- 只处理毫米制单根单实体。几何子进程复读 STEP，核对摘要、有效性、面数、外形、孔轴及圆柱边界。按两贴合平面的真实共面交集计面积，同时查实体关系，避免只看包围盒。体积和面积对解析期望允许 1e−5 的计算差，局部外形与孔端面约束为 1e−6 mm。外侧和静态净空仅留 1e−12 mm 的数值舍入量，贴合门槛留 1e−10 mm²。比较采用显示舍入前的计算量。只有头和基座两项允许接触，其余须分离。支承座和定位硬件至少 1，邻件和轴件采用原要求。各段扫掠与原公称测量线对新件单独复核。单条通道仅判断几何遮挡。
- 以下命令针对仓库内受控样本。独立复核只用 Python 标准库。原生改参测试需本地 CLI，仅对本地生成件和摘要固定的两份留样执行。联调还需临时 PostgreSQL、MinIO 与已构建前端。

```powershell
python -m scripts.check_carrier
python -m pytest -q tests/test_carrier_evidence.py tests/test_carrier_model.py tests/test_carrier.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_carrier_journey
```

#### 回退

本版增加一张表，启动时按现有模式创建。旧代码不使用该表。留存 PG、对象版本及下载包，前后端共同退到 b9970f1 即可恢复 V0.19 功能。不要删除原表或孤立恢复单项评估。需重开安装件时回到兼容的应用版本，并保留相应版本的几何依赖。未承诺不同内核版本间字节级兼容。

### V0.19　多测点与工位分工

[工程师操作](INSPECTION.md) · [输入及重算](../server/adjust.py) · [几何循环](../server/adjust_check.py) · [分配计算](../server/coverage.py) · [工作台](../web/src/Inspection.tsx) · [回执检查与补查](../web/src/coverage.ts) · [独立复核](../scripts/check_inspection.py) · [实测](evidence/EV-0056.md)

#### 单点声明与分工任务

在 `POST /api/projects/support/incoming/adjust` 请求中增加可选 inspection，沿用邻件、偏差、许可、工序与 manual。inspection 和顶层 sight 同时非空时拒绝。可在调用方将已有的单点声明作为一项的 sight，例如

```python
one = {"code": "P01", "revision": "R1", "owner": "A", "sight": point}
two = {
    "code": "P02",
    "revision": "R2",
    "owner": "either",
    "sight": {
        **point,
        "x": "2",
        "yLow": "1",
        "yHigh": "3",
        "near": "6",
        "far": "10",
        "source": "检测方案 Q09",
    },
}
inspection = {"mode": "same", "source": "分工纪要 M12", "confirmed": True, "tasks": [one, two]}
```

point 完整字段见下方 V0.18，完整请求见[初查下载](evidence/data/v019/inspection-common.json)中的 plan.request。任务列表有序，2 至 4 项，编号唯一。code 为 1 至 20 个字符，首字符用大写拉丁字母或数字，其余可加点、连字符或下划线。revision 为 1 至 24 字的版次。任务依据在各自的 sight.source。分工来源 inspection.source 最长 64 字，按评估标签规则校验。两层 confirmed 都必须是布尔真。无确认、混填、未知字段或错误局部点均拒绝。数字、正向、带限和保留量沿用单点约定。

mode 取 same 时所有检查须由一个工位的一个位置承担。split 表示允许最多两套独立布置，两处共用同一工位版本、几何、检测头姿态、候选、许可、偏差和在场件。owner 可取 A、B、either、pending。前两者固定。either 有明确分配权。pending 只参与假设计算。两份相同坐标的不同检测要求仍须逐项给证据。任务身份由编号区分，来源和版本的真实性须由工程师核实。服务不会判断两个不同编号是否来自同一条图纸要求。

#### 判定与选择

1. 每次仍最多六个非零自动位置、原位和一个手动位置。每个候选按同一实体检查公称安装、装卸、邻件、已声明偏差与直移。结果保留 mechanical 与 mechanicalRecommended。按任务顺序逐项查询 [V0.18 测量线](../server/sight_check.py)。每条 readings 记录有对应 code。服务核验任务齐全、端点、区间证明和通道。上限为 8×4×3 条射线样本，原几何进程时限不变。
2. 对每项取机械和测量都通过的位置下标集。coverage.tasks 依次给 code、passed、review。机械待核且其他门槛无明确反例时列为待核。common 是各项通过集合的交集，暂不考虑工位分工。uncovered 列出没有通过位置的任务。pending 列出尚未授权的编号。下标从 0 开始，表示 options 的行号。不得用下标代替 mm。
3. 在所有合法归属中枚举任务分配，最多 16 种。每个工位必须从自己承担的全部任务交集中选一个位置。候选按位移升序排列，各工位独立，故分别取首个共同位置可使合计位移最小。方案依次按使用工位数、十进制合计位移、任务顺序下的 A 与 B 字典序排序。两处选择相同坐标仍保留两份责任。这个偏好没有估算成本、工时和节拍。
4. coverage.layouts 每项包含 station、index 和 codes。state 为 ready 才允许将方案内各位置标 eligible。recommended 是其中最小位置下标，只负责首次定位。整组职责必须看 layouts。pending 可显示建议，但不产生推荐或可另存位置。其余状态不返回可用布置。conflict 表示同位要求下已有相斥的固定归属。review 表示加入待核候选后才可能实现。uncovered 表示存在无合格位置的项。disjoint 表示单项有解但同位没有交集。capacity 表示独立布置按现有归属仍无解。按错误原因分别处理，不能自动改模式或转移固定任务。
5. 仅当无手动点且 disjoint 时，界面寻找相邻两个机械通过位置。各测点须在两个位置都通过，或一处通过而另一处过近或过远。舍入到七位小数后中点仍须严格在区间内。点按只会加入 manual 并整组重算。不能从有限集合推断没有连续解。

#### 查阅、保存与兼容

- 浏览器对照回传任务字段、次序、各行证据、可用集合和分配一致性。每个单元格以行号和任务编号共同选择，进入该任务具体测量样本。可看某一布置不承担的任务在当地失败的原因。单元格表示测点结论，另存资格属于整组方案。修改输入、补点或分工后原方案不能直接保存。
- 试算下载 `cad-design/adjustment-6`，不含显示网格。请求、职责顺序、工作条件和证据都被回执绑定。另存沿用 `/incoming/adjust/save`。须经确认，selected 为已选入方案的非零位置下标。所选公称位姿作为评估的主位置，adjustment.inspection 包含 coverage 和按位置下标升序去重的 positions，每个位置保留姿态、测量样本、核查摘要、适用的偏差、直移和邻件结果。其余试算位置保留各任务摘要。位置复用不合并任务。只写一个评估条目，不改变工位和任务列表。
- 重开按原工位重算并核对回执、所选位姿和整组证据。幂等重放仍按原操作，现行工位不符时拒绝新提交。未声明 inspection 的请求从摘要中省略它，原单点和更早记录不扩充语义。无表结构迁移。保留工位、评估、操作及对象版本后可整体回退至 1430a15。旧代码不能复核本版分工。

### V0.18　检测头工作位置的测量可达性

[试用与反例](SIGHT.md) · [请求与另存](../server/adjust.py) · [几何](../server/sight_check.py) · [交互](../web/src/Sight.tsx) · [补查](../web/src/rangeTrial.ts) · [离线复核](../scripts/check_sight.py) · [证据](evidence/EV-0055.md)

#### 约束随新件走，目标随工位走

沿用 `POST /api/projects/support/incoming/adjust`，完整示例见[试算下载](evidence/data/v018/sight-probe.json)的 plan.request。可选字段 sight 示例为

```json
{
  "sight": {
    "target": "seated-od",
    "x": "0", "y": "6", "z": "3", "axis": "+Y",
    "yLow": "-2", "yHigh": "2", "near": "3", "far": "7",
    "source": "检测方案 Q08", "confirmed": true
  }
}
```

- 仅支持当前工位的落座 Ø32 外圆。x、y、z 是新件局部发出点，axis 是带符号的局部 X、Y 或 Z 轴。总装位姿变换点，旋转部分单独变换方向，保持单位长度。按 OCCT 实体分类核验发出点在新件表面，容差 0.0000001 mm。位置必须由工程师指定，界面没有从 STEP 猜测功能。
- yLow、yHigh 是总装轴向带，−36 ≤ yLow < yHigh ≤ 36。坐标和带限是十进制字符串，可带正负号，整数最多三位，小数最多七位。工作距离沿正射线计，0 < near < far ≤ 100，单位 mm，同样保留至多七位小数。source 依评估标签规则为非空、最长 64 字，confirmed 仅接受布尔真。拒绝额外字段。缺省和 null 沿旧范围求解，规范请求中不带 sight。
- 同次试算的行程 travel 只对公称直移查干涉及净空。测量只在候选位置、轴件落座、定位销在位时核查。偏差 deviation 的有向总装轴与测量轴各自独立。位置偏差同时平移发出点与检测头，目标不动。未声明偏差仅能给出公称结论。

#### 从正向命中到通道判定

1. 设出发点相对轴心在 XZ 平面的向量为 q，单位射线在该平面的投影为 u。令 a = u·u、b = q·u、c = q·q − 256。检查起点、平行、背向、判别式和边缘，前向最近根用 t = c / (−b + √(b² − ac))。只查近侧圆柱面。命中总装 Y 超出实体端面则失败。缺少可靠交点时样本的 end 仅用于按 far 画方向，不能读作命中点。擦切、端面边缘和与发出点难以区分的交点待复核。
2. 用 [static_bodies](../server/travel_check.py) 枚举支承座、基座、已安装的导向座和定位销、声明的固定邻件，另查检测头自身。目标轴已解析处理，旧件和退回销不占位。限定 [0,t] 查入口内外和线面相交，取所有对象中距起点最近的阻挡。对自身忽略 0.0000001 mm 内的发出面交点，另在 0.0001 mm 处检查内外，从此处起独立查线段距离。该小段不承诺识别任意微细结构。若无交点仍要检查线段与实体的最短距离。计算失败不输出合格结果。
3. 工作距离和 Y 带分别检查上下界。通道被挡优先报告对象、沿线距离及阻挡点。带外或量程外取最严重的一项及差值。最小余量或无相交净空在 0.000001 mm 保留量以内时待复核。数值保留量只服务受控算例，不代表仪器精度。
4. 公称及非零偏差端点分别取样。已知失败优先于待复核，均通过时取最小余量。无偏差记 nominal。只在三个安装角分别为 90° 的整数倍且偏差轴与射线同向或反向时，允许用 nested 证明区间。此时命中点不变，距离随偏差线性变化，所有较短线段在工位系和随动的检测头系内都被最长线段包含。任一端失效可以直接否决。其他方向即使三个位置都通过，仍记 review / unproven。未证明不推荐。

#### 结果、呈现与复算

- 每个 options 行保留终态 issues、偏差、可选直移 travel、加入测量前的 mechanical 和合并后的 eligible。mechanicalRecommended 是只看已声明机械条件的首个通过下标。recommended 是合并后首个通过下标，无解为 null。若未启用测量，沿用原数据结构。启用后，服务同时核对样本位置、证明类型、余量和所有通道的身份及状态。未通过或待复核均不能另存合格位置。
- sight.status 给出 pass、fail、review，reason、proof、direction、reserve 和 selected 标明原因、证明范围、总装方向、保留量及重点样本。samples 中 at 是有向偏差，shift 是总装平移向量，origin、end 为总装坐标，distance 是到近侧交点的距离。channels 给出分对象结果，block 为首个遮挡。按适用情况保存 margin、deficit 或 boundary。三维图使用同一份坐标投影，不把屏幕上重叠的图形当成干涉依据。
- 未填手动值且无推荐时，若相邻前点可测但机械不通过、后点机械通过但过近或过远，提示试算两者中点。七位小数舍入后仍须严格位于两点之间。按钮只写入 manual 并请求整组重算，不自动放宽条件。查看测量和查看行程分离，修改委托后旧结果不得继续提交。
- 下载带测量试算为 `cad-design/adjustment-5`，不含显示网格。另存沿用 `/incoming/adjust/save`，绑定请求、原工位、比对、各位置证据与回执。所选非零公称位置保存完整测量报告，其他位置为不含 samples 的摘要。相同操作可幂等重放。按历史工位重开时复算，未加邻件、偏差和直移也要核查测量。不将历史结果自动应用于现行工位。无表迁移。回退到 591fffb 前保留操作、工位及对象版本，旧客户端不能解释本轮测量约束。

### V0.17　现场直移与终态判断

[操作说明](TRAVEL.md) · [请求校验与重放](../server/adjust.py) · [实体行程](../server/travel_check.py) · [三维与交互](../web/src/Adjustment.tsx) · [离线复算](../scripts/check_travel.py) · [验证范围](evidence/EV-0054.md)

#### 工序和数据边界

沿用 `POST /api/projects/support/incoming/adjust` 和 `/save`。每次试算可加一个独立的 travel 对象。例如在[完整输入与导出](evidence/data/v017/travel-probe.json)的 plan.request 内可见以下字段。

```json
{
  "travel": {
    "stage": "seated",
    "source": "调节工序 S06",
    "clearance": "1",
    "confirmed": true
  }
}
```

- stage 仅接受 seated。轴件在落座位，若当前工位有止挡，导向座和定位销也在场。定位销采用定位位。退回位置只在终态多工况检查中出现，不能把两种位置当成两根销。座体与基座始终固定。明确选择一个固定邻件时也须查它。旧版检测头仅用于比对。没有额外隐式的第三方包装件。
- source 是工程师提供的非空工序依据，最长 64 字，使用评估标签规则。clearance 是过程统一净空下限，十进制字符串，单位 mm，大于 0 且不超过 100，最多七位小数。confirmed 必须是布尔 true。不接收未知字段或自定义忽略对象。终态取轴目标和两件下限各有独立来源，均继续有效。缺省或 null 不改变旧版请求摘要与推荐。
- 从新件保存的总装原位 P 出发，共同比对位姿须与之相同。单位向量 u 由获准的总装方向给定。候选公称位移 d 沿用既有许可、步距与补查值。工序路径为 P + t·u，0 ≤ t ≤ d。终态偏差仍用 P + d·u + e·v。运动过程没有叠加 e，也没有核查 d 到偏差位置的运动。姿态、其他自由度、止挡和轴件均不动。工序与原位由操作者核实，应用不读取现场状态。

#### 分层计算和证据

1. 先完成每一行的公称、可选安装偏差和邻件终态判定，以 terminal 保留这一结果。独立求直移。即使起点不能取轴，也不禁止在轴件落座时消除取轴障碍。若起点就不满足直移净空，换终点不能解决现场调节。即使直移通过，终态不合格也不能推荐。
2. 每个在场件独立比较起点与到位实测，先否决接触、交叠和净空不足。其余情形复用[单轴区间算法](../server/deviation_check.py)的平移距离界。子段 [a,b] 内，锚点 t 的保守下界为 max(0, g(t) − max(|a−t|, |b−t|) − 0.000001 mm)。半径向上、下界向下取邻接浮点。公共体积、接触阈值和数值保留量沿用受控算例，不保证任意供应商 STEP 的误差。
3. 起点作初始锚点，终点距离已知，必要时再二分并测量内部位置。每个对象每个目标有 16 次探测预算，复用终点也占一次，限制点复查另计。只有各段下界均严格高于接触阈值且达到工序下限，且覆盖从 0 到 d 才能通过。发现实测反例则失败，证据不足标待复核。试算进程仍受原有 24 秒超时限制，进程失败不返回部分推荐。
4. travel.status 为 stationary、pass、fail 或 review。原位标 stationary，仅供参照，不作为直移另存。终态通过且真实行程通过才有 eligible。terminalRecommended 为首个满足终态的候选下标，可以是 0。recommended 仅指本次有限集合内的最短合格非零直移，无解为 null。偏差试算的 nominalRecommended 仍表示公称结论。
5. 每个正行程按失效、待复核、通过排序。多个反例优先显示起点，其次按实测行程排序。均通过时取下界最小的对象。checks 按对象保留 start、finish、实测位置 at 和距离 gap。通过时 spans 为 [左端, 右端, 锚点, 锚点距离, 下界] 列表。review 给出 unresolved 未证子段。witness 是限制位置静态重算的最近点或交叠区。where 标识 start、inside 或 finish。shift 是相对候选公称模型的 (at−d)·u。deficit 仅为距离不足值，不能解释为脱离交叠需要的行程。

#### 界面、补查与持久化

- [工序输入和行程条](../web/src/Travel.tsx)随输入切换预览。查看行程时，3D 叠加限制点平移，固定件和落座轴件不动。固定件在实体内时可自动显示新件轮廓。行程标记不代表首次接触。点击「回到终态」恢复公称点，偏差查看和行程查看互斥。
- [补查](../web/src/travelProbe.ts)只在无推荐且没有已填手动值时考虑。对于终态合格、途中有确定反例的行程，取 min(该对象起点净空减过程下限, 反例行程) 的一半。保留七位小数后还须检查严格在界内、留有计算余量且不是已有候选。人点击后按 manual 重新提交通组，不能直接采纳建议。终态无可选点时仍可使用 V0.16 的偏差补查，直移需一并重算。
- 浏览器导出 `cad-design/adjustment-4`，省略显示网格。试算回执绑定工序、起点、候选、终态、反例和区间依据。另存接口核对操作键和回执，复算通过后才保存所选公称位姿与完整证据，其他位置保留摘要。重开时即使没有邻件和偏差也要用原工位重算，跨版本恢复不沿用当前工位放行。相同保存操作可重放。
- 无表结构迁移。回退时保全工位、操作、评估和对象版本，前后端一起回到 828c1b8。旧版本无法判读行程证据，不应用于直移复核。升级后既有终态记录仍只代表原范围。

### V0.16　按一项安装偏差复核候选

[试用步骤](DEVIATION.md) · [请求与回执](../server/adjust.py) · [区间算法](../server/deviation_check.py) · [结果展示](../web/src/Deviation.tsx) · [补查提示](../web/src/trialBetween.ts) · [独立复算](evidence/EV-0053.md)

#### 坐标、许可与输入

沿用下节的 `POST /api/projects/support/incoming/adjust`。在 V0.14 或 V0.15 请求上可增加一个 deviation 对象。省略或传 null 时恢复原来的公称试算，排除该字段后生成原请求摘要。没有偏差资料不会产生全区间通过标记。可执行数据见[导出](evidence/data/v016/deviation-export.json)中的 plan.request。

```json
{
  "deviation": {
    "datum": "安装面 A",
    "axis": "+X",
    "low": "-0.2",
    "high": "+0.2",
    "source": "装配规范 P04",
    "scope": "actual",
    "confirmed": true
  }
}
```

- datum 是操作者声明的定位基准，source 是偏差出处。均为经过评估标签校验的非空可打印文本，最长 64 字。名称不绑定某个 B-rep 面，也不读取实际规范。confirmed 必须是布尔 true，独立于安装调整授权和固定件确认。其他字段禁止传入。前端修改偏差、调整方向、上限或许可来源后需重新核对。
- low 与 high 是含端点的十进制毫米字符串。允许 ASCII 正负号，限 ±100 mm、七位小数，low 必须小于 high，可同侧。axis 是偏差正向，取 ±X、±Y、±Z 并与试移 direction 同轴，允许反向。方向均按总装轴解释。零件局部旋转不改变此约定。
- 令新件原点为 P，试移单位向量为 u，偏差正向为 v，公称位移为 d，偏差为 e。实际原点为 P + d·u + e·v。相对原位沿 u 的偏移是 d + (u·v)e。用 Decimal 比较低、高端实际偏移与许可。反向时两端的先后对调。置入内核时保留原件姿态，仅平移总装中的新件实体。工位坐标限制仍为 ±1000 mm。
- scope 必选。nominal 只限制 d，工程师须确认允许实际位置越过公称窗口。actual 同时要求整个实际偏移范围位于 [0, limit]。越界返回超出量和对应偏差点，不做该候选的区间几何计算。超出工位支持的坐标范围则拒绝整次计算。模型侧不修改上游许可。

#### 验证顺序和可复查的下界

1. 先按 V0.15 核对固定件自身和每个公称位置。公称不合格的候选记 skipped，保留原有 issues。即使零偏差不在所填区间内，也要求公称点合格。对其余候选，先核许可，再核两件关系、每个连续取轴段、各安装对象和离散节点。没有固定件时只核工位关系。固定件没有附加误差。
2. 设 g(t) 为新件在偏差 t 时至某个固定集合的最短距离。平移中每一点的位移均为 |e−t|，由三角不等式得 g(e) ≥ g(t) − |e−t|。对取轴使用整段扫掠实体作固定集合，也覆盖该段中间位置。对偏差子区间 [a,b]，保守下界为 max(0, g(t) − max(|a−t|, |b−t|) − ε)。锚点 t 可为区间外的公称 0。取已测锚点中最紧的界。实现中将半径朝大数方向推进一格浮点，下界朝小数方向推进一格。
3. ε 取 10⁻⁶ mm，用于本轮受控样件的计算保留量。接触距离阈值另为 10⁻⁶ mm。下界须严格大于接触阈值，且至少等于适用的净空目标。安装对象仅要求分离，取轴段和节点采用任务下限，固定件采用两件下限。界的可信度依赖输入 STEP 精度和内核距离质量。ε 尚未在复杂供应商件上标定，不能把它作为普遍内核误差上界或制造公差。
4. 下界不足时依次查该子区间两端和中点，仍不足则广度优先二分。缓存已测位置。投影和网格不进入判断。每个候选所有对象共用 12 次附加实体探测预算，公称测量和限制位置复核另计。每次检查 OCCT 原始距离、接触和公共体积。出现具体反例即否决该对象。没有完整覆盖且无反例时记 review。工作进程仍限 24 秒，异常或超时不提供部分推荐。
5. 完成后优先显示有反例的对象，其次是未决对象，均通过时按下界减所需净空的最小值定位。通过的限制对象重新测两个端点，显示其中较紧的点。它可能不同于使区间下界成立的锚点。取轴段额外寻找静态复现点。没有静态复现时，仅显示带说明的示意位置。

#### 响应、补查和重开

- nominalRecommended 为公称首选下标，recommended 为全部条件下实际可选的首个下标。没有则为 null。若有固定件，withoutNeighbors 仍只回答不带固定件的公称问题。各行 nominal 和 issues 描述公称判断。带偏差时必须同时核对 eligible 与 deviation.status，后者仅 pass 可用。fail 有反例，review 需复核，outside 为许可越界，skipped 为公称已失败。原 minimum 表示公称取轴净空。
- deviation.physical 给出沿试移方向的实际位移范围。shift 是查看复核点时在公称位姿上叠加的总装平移向量。at 按偏差正向填写。witness 记录复核点的实体关系，gap 为实测距离，lower 是证明下界。deficit 是该处的净空不足或越界量。不能用干涉处的净空不足替代消除穿透需要的移动量。checks 记录逐对象结果，其中每个 spans 元组按子区间左端、右端、锚点、锚点原始距离、保守下界排列。review 仅给出尚未验证的子区间示例。
- 当 actual 范围内没有可推荐位置，前一候选存在分离但距离不足的实际反例，后一候选超过许可上限时，界面可建议补查。对于同一偏差，正向再平移至少要达到距离缺口才有机会通过。把该必要位移加到前一候选，以上限减掉后一候选的越界量对应的公称上界为另一端，试探中点。仅保留严格处于内部、满足七位小数且距必要下限大于计算保留量的点。手动值已有输入时不重复提示。点击后以 manual 提交，服务完整重算。页面无权据此改写判定。
- 浏览器带偏差下载格式为 `cad-design/adjustment-3`。回执绑定原比较、偏差条件、固定件、全部结果和原始距离，排除显示网格。使用原 /save 入口，校验操作键、回执、工位和合格行。保存公称位姿、选中行完整区间记录、其他行摘要和各层建议。即使无固定件，带偏差评估也按历史工位重算全组。旧单件、带邻件和带偏差评估可同时存在。变更外部规范必须由操作者重新申明，系统无法感知规范库的静默更新。
- 无需迁移数据库。恢复时先保全原评估、工位和私有对象版本。代码回退到 e601a79 对应的前后端时，旧界面无法显示偏差结论，不能拿旧版本重新放行此类记录。新建评估与采用工程仍然分离。

### V0.15　把一件独立的 STEP 边界带进试算

[工程师示例](NEIGHBORS.md) · [输入与保存](../server/adjust.py) · [批次计算](../server/adjust_check.py) · [选择与定位](../web/src/Neighbor.tsx) · [原始下载](evidence/data/v015/neighbor-export.json) · [测试记录](evidence/EV-0052.md)

#### 可选输入与身份

在下节 V0.14 试算请求中可加 `neighbors`。字段缺失或给空数组时，序列化会移除该字段，沿用旧试算的摘要、重放键和导出格式。当前最多一项。以下片段中 ref 要换成现版评估列表所给的完整对象。

```json
{
  "neighbors": [
    {
      "ref": { "id": "<评估 UUID>", "seal": "<64 位评估摘要>" },
      "clearance": "1",
      "source": "邻件边界 K03",
      "confirmed": true
    }
  ]
}
```

- 一条记录定义一次固定放置。三条记录的 UUID 必须不同。允许同一 STEP 字节在两个位置出现。读记录时校验版本、摘要和原件，使用该记录的总装变换。邻件不使用 A/B 比对的参考位姿，不接受临时矩阵、坐标覆盖或改写原件。记录与本次工位版本须相同。指定的是单一实例，不会递归加入该记录自己的历史邻件。
- clearance 是大于零且不超过 100 的毫米十进制字符串，最多七位小数。source 是必填的净空来源，沿用记录文字校验，最长 64 字。confirmed 是严格布尔值 true。来源及许可由操作者确认，不校验外部审批系统。目标或许可改变需要重算。浏览器在移除邻件和变更条件时清除相应确认。
- 工位的已采用取轴下限仍是底线。本次取轴目标同时用于 B 和 C。上述 clearance 仅用于 B 对 C，无关固定件与底座的净空。全局采用、测量基准、调节动作、两件公差与动态负载都不在本次结论内。

#### 求解和前端展示

1. 先核对比对输入与依据。服务端用引用读取私有对象的确切版本，在送入原有受限进程前检查数量、长度和 SHA-256。临时文件名由程序生成。工位和单件输入沿用下节上限，多一件不增加总时限。新件与邻件在同一工位复核，仍由一次批处理给出整组建议。
2. 固定件仅按其固定位姿计算一次安装、取轴节点和连续段。每个候选用自身位姿重复工位检查，再以实体距离和布尔公共体积计算其与固定件的关系。碰撞分类阈值沿用下节。无论阈值多小，接触或干涉均不满足。距离分离后，仍须用原始浮点值与各自的下限比较。求解失败不返回部分可用方案。
3. 带邻件时，`neighbors[0]` 中的 item 是精简评估卡，含引用、标题、原件来源、版次、位姿、单件证明摘要。report、proof、gaps、limit、minimum 和 issues 属于固定件的工位复算。返回前再次核对引用、工位及原评估摘要。顶层 `withoutNeighbors` 是跳过固定件时的首个合格下标，找不到为 null。行内同名项是该位置能否独立通过的布尔值。原推荐改变时，可直接按原下标解释新增限制。
4. `options[i].neighbors[0]` 以 id 指向固定实例，含 status、volume、gap、exactGap、boxOverlap、passed。分离或接触时 closest 是一对最近点，先 B 后 C。交叠时 zone 是公共实体的轴对齐范围，按低点 XYZ、高点 XYZ 排列。坐标在总装系，单位 mm。重叠体积用 mm³。最近点可能不唯一，包围盒仅用于定位。显示层叠加点线或十二条框线，投影不做深度裁剪。判定不依赖投影、网格或包围盒。
5. `fixed-0` 表示邻件本身未通过，详查其 issues。此时全部候选失效。`neighbor-0` 表示该候选对固定件不合格。原有 site、leg、sample 原因继续保留。只有行内所有问题为空时 eligible 才为真。新件的 minimum 始终指取轴连续段，不能用它代替两件净空。若前一行因固定件或两件关系失败，不能用取轴差额建议补点。允许手动补查。
6. 计算回执覆盖请求、原始距离、全部行和固定件证据。可视网格 `neighborMeshes` 在摘要计算后附加。浏览器导出 `cad-design/adjustment-2` 排除该网格，允许与无邻件的旧版格式并存。JSON 经浏览器序列化会失去整数与浮点字面值的区别，不要直接哈希下载文件与回执对比。参见[离线核验](../scripts/check_neighbors.py)。

#### 另存、重放与恢复

沿用下节保存端点，提交返回的 request、receipt、selected、operation、title、confirmed。新操作先重算全部位置，复核所选位置合格且非零。工位锁内再查固定引用和原件。新评估保存精简邻件身份、包围盒、取轴限制、原建议、各位置两件证据及选中关系。仅原件可下载，保存不会复制一份新的固定件。重复提交同一操作按原键返回，不能凭这个回执把旧条件应用到现在的工位。

打开带邻件的历史记录会从原工位和指定原件版本重跑整组试算，核对原回执、选择、位姿和单件证明。历史读取与当前试算分开，调用者不能用参数切换到历史求解。若原版本缺失、引用过期或计算不可复现，停止本次操作，不转成单件结论。原件摘要异常需先按备份恢复。换内核后极小的距离或最近点变化也可能使严格复现失败，升级前须在副本验证。

无需迁移表结构。备份时同时保留工位历史、评估记录、旧件、新件和固定件对象版本。需回退时一并恢复基线 5a61b31 的前后端，在隔离副本验证。旧界面没有固定件复核能力，不能据此改写或放行带此依据的评估。

### V0.14　外来件安装位置避让

[试用步骤](ADJUSTMENT.md) · [范围与候选](../server/adjust.py) · [受限工作进程](../server/adjust_check.py) · [工作台](../web/src/Adjustment.tsx) · [验收数据](evidence/EV-0051.md)

#### 试算输入

`POST /api/projects/support/incoming/adjust` 使用 JSON 和 `X-Cad-Intent: local-workbench`。仅本地，保留原有项目权限假设。请求按以下字段构造，禁止额外字段。可运行示例见[测试](../tests/test_adjust.py)和[浏览器下载](evidence/data/v014/adjust-export.json)的 plan.request。

| 字段 | 约束 |
|---|---|
| comparison、basis | V0.13 比对的原请求和 result.basis。重复校验两条引用、对象版本、摘要、工位版本与共同位置。共同位置的六个数必须等于新件记录的原位姿 |
| instruction、source | 带单位的单个取轴净空下限及其来源。指令最多 80 字，来源最多 64 字。工位已有路径目标时不得降低 |
| direction、permission、authorized | 只接受总装轴 +X、−X、+Y、−Y、+Z、−Z 的一个方向，负号用 ASCII。许可来源最多 64 字。须显式布尔 true，表示新件安装位置可自原位在该区间内连续试移 |
| limit、step、manual | 正十进制毫米字符串，依次为上限、搜索步距、可选补点。manual 可缺省或为 null，提供时不得超过上限。参数和目标最大 100 mm，最多七位小数。总装位置仍受单件试查范围限制 |

目标采用本地整句匹配，例如「取轴至少留 1 mm，看看能怎么避让」「取出轴件时净空不小于1毫米」「1 mm」。含糊的多目标、额外动作和否定要求不执行。调整授权独立于目标。确认与来源是操作者声明，系统未核验外部组织、审批凭据或功能面。此处没有请求语言模型或联网查询。

#### 证据与判断

1. 通过 V0.13 的同一路径重建比对任务摘要。复核新件使用用户选择的原始 STEP 版本和当前工位。比对摘要绑定输入，并不证明用户已经检查过某个局部几何。需要原差区时重新运行比对。移动量由服务生成，调用方不能提交任意安装矩阵。
2. 以十进制从 0 按步距增加，纳入区间末端和可选补点，去重后由小到大排序。自动部分最多六个非零位置，含原位与手动补点至多八个。只改总装平移列的一项。STEP、姿态、座体、止挡、路径和其他向量分量不变。超限则整次拒绝。
3. 一次受限原生进程逐项重算。共用 V0.13 的内存、时间和输入限制，24 秒是整批工作进程的上限。任何一项出错都不输出部分推荐。显示复用比对中新件网格，在总装中平移，能在工位视图与局部视图叠加原位棱边。数据库事务不覆盖原生运算，返回前复查工位和两条评估。
4. 安装关系必须全部分离。与支承座、基座、落座轴件以及已建止挡的导向座、定位和退回的销发生接触也会被否决。安装对象仅要求公称分离，任务下限只施加于轴件取出。对每一节点和连续段要求分离且未舍入距离至少为目标。交叠体积超过 10⁻⁶ mm³ 判干涉，否则距离不超过 10⁻⁶ mm 判接触。近零结果需工程复核。
5. 返回 request、target、basis、options、recommended、refinement、receipt 与两份版次。每个位置保留 offset、pose、复算报告 report、proof、精确距离 gaps、限制段 limit、整段最小距离 minimum、否决项 issues 和 eligible。报告按原工位定义，segments[].meets 沿用原工位目标。是否满足本次委托必须看 eligible 和 issues。体积和显示距离保留六位小数，判定使用内核原始浮点距离。视口中的静态复现量仅对应所示姿态。
6. recommended 是满足全部约束的最小移动量在列表中的零基序号，0 表示原位，null 表示本次均未通过。无手动补点且前一档仅因正净空不足失败时，可建议在两档之间检查「前档位移加净空缺口」。对刚体平移，任意一对原最近点的距离增加不超过平移长度。最近点也可能切换，补点只是试探值，须重新计算全部项目。补点不在两档之间时不提示。

#### 另存和重放

`POST /api/projects/support/incoming/adjust/save` 输入原 request、结果 receipt、所选零基序号 selected、另存操作 UUID operation、评估名称 title 及 confirmed 布尔 true。保存只接受非零且达标的位置，可选其他可行位置。服务复算整组，验证回执，再按 V0.12 保存流程复算该位置并检查测量摘要。继承新件原件和来源版次，直接起点是新件评估。request.adjustment 在快照内保存试算委托、回执、各选项摘要、推荐和实际选择。导出的 `cad-design/adjustment-1` 保留更完整的逐项数据，不含网格或原件。

重复提交同一另存编号且内容相同会回读原记录，不产生第二份。内容不一致、工位或引用失效、重算依据变化返回 409。输入或几何失败为 422，存储不可用为 503。已经落库的操作可在工位更新后重放回执，新的另存请求须依据现版重算。页面中止试算只停止等待，不撤销已发送的保存。

### V0.13　用同一工位比较两条 STEP 评估

[复现步骤](COMPARISON.md) · [输入校验](../server/reviews.py) · [受限进程](../server/incoming.py) · [双向求差](../server/revision_check.py) · [三维比对](../web/src/Compare.tsx) · [数值反例](../tests/test_revisions.py)

`POST /api/projects/support/incoming/compare` 是只读计算。沿用本地来源检查、`X-Cad-Intent: local-workbench` 和 JSON。字段如下。

| 字段 | 约定 |
|---|---|
| before、after | 两条已保存评估各自完整的 ref，含 UUID id、64 位十六进制 seal。不得相同，顺序决定差集方向 |
| base | 当前 Ø32 工位正整数版本。旧记录的原始工位可以不同 |
| reference | before 或 after，决定共同使用的 X、Y、Z、Rx、Ry、Rz。接口不接收自填位姿，也不自动配准或置零 |
| sameDatum | 布尔值 true，调用方已确认局部原点和方向相同。无法从几何证明这项声明 |

1. 先核当前工位、记录快照和 seal，再读两份记录锁定的对象版本。校验长度和 SHA-256。按所选位姿和现版工位构造任务，分别保留两件的原始摘要。[工位资源](../server/support.py)含座体、轴心、路径、净空目标和可能的端面止挡。原生运算在数据库事务之外。返回前复查两个记录和当前版本。工位过期或记录失效返回 409，输入无效返回 422，指定版本不可用返回 503。页面不会持续跟踪后续工程变化。
2. 同一独立进程读取两份 STEP，每份限 2 MiB、25000 条、240 面、显式毫米、单根单实体。固定文件名，无外来路径。进程内存上限 1 GiB，父进程超时 24 秒，回传限 8 MiB。Linux 另有 CPU 20 秒软限，Windows 作业对象限单进程。仅受信文件。前端取消会中止等待，已提交的计算可能执行到结束或超时。
3. 两次单件检查的矩阵必须相同。OCCT 计算共同体、加料和减料，检查构造完成及拓扑，存在残留面却无实体的结果拒绝。正体积实体须大于 10⁻⁶ mm³。加、减合计最多 12 个实体。每个差区及共同体的显示网格限 480 面、80000 个三角形。空共同体不出网格，提示核对基准。
4. 每个差区按总装包围盒和体积排序。对各安装对象和每段扫掠体独立求实体交集。每版体积等于共同体加其独有部分。每个目标中，旧交叠加新增材料交叠等于新交叠加移除材料交叠。两种守恒检查用绝对容差 0.00002 mm³ 或相对容差 10⁻⁸，任一成立即接受。数值保留六位小数，容差仅用于数值一致性。
5. 返回两份评估摘要 before、after，共同参考 reference，当前工位 state 和 result。result 含整件重算 before、after，共同材料 shared、sharedMesh，加减总体积 added、removed，分区 plus、minus 和各段同位复现 positions。分区 overlap 只列正交叠，leg-0 表示第一段。优先复现干涉，再接触，再取较小间隙，同级同间隙优先新件。无可用点则该项为 null。点位复算不保证首次接触或峰值。basis 绑定输入任务，包含双方原件、评估引用、位姿选择、基准确认、工位及座体摘要。它不构成签章。
6. 浏览器导出 `cad-design/revision-1`，去掉网格和工程 state，保留两条评估摘要、基准声明、参考方向和计算量值。服务不接收下载件回灌，不新建记录或写入版本。按[验证说明](evidence/EV-0050.md)执行 `python -m scripts.check_revisions`，独立核对七组特定留样、浏览器下载与同位交叠。该脚本只适用于所附试件。

### V0.12　保留外来 STEP 的独立评估

[试用入口](REVIEWS.md) · [HTTP 层](../server/api.py) · [评估服务](../server/reviews.py) · [对象读取](../server/storage.py) · [回归](../tests/test_reviews.py)

当前只开放 support 项目。项目、桶、对象键和工位模型由服务选择。客户端不能提供存储地址。评估与历史工程共用当前工作台信任范围。单用户开发环境中，能连到服务的人可以读取本项目评估及原件。请求意图头不提供身份认证，未加外部访问控制前不得公开服务。

| 方法与路径 | 行为 |
| --- | --- |
| POST `/api/projects/support/incoming` | 保留原试查正文及响应格式，增加响应头 X-Cad-Report。该值为除 mesh 外全部报告按服务端排序紧凑 JSON 的 SHA-256，含原件、工位、位姿、来源座体与结果。 |
| POST `/api/projects/support/incoming/reviews` | 明确保存。重复发送与试查相同的原件和 X-Cad-Placement，另以 X-Cad-Review 传元数据。服务端重算并比对报告摘要，成功返回 item、replayed。 |
| GET `/api/projects/support/incoming/reviews` | 每次最多 30 条，按保存时间和标识降序。next 非空时用 before 指定游标。head 提示当前工位，每条列出记录时的结论。打开前不读取原件，不能据此判断现版。 |
| GET `/api/projects/support/incoming/reviews/{id}` | 校验记录、原件版本和旧座体，按旧工位复算并核对精确摘要。返回 item、旧版三维所需 state、report、当前 head、直接起点的 comparison。起点对照读当时存下的测量值，独立打开起点才重新计算。 |
| GET `/api/projects/support/incoming/reviews/{id}/part.step` | 下载原始字节，按记录号命名。仅取指定 VersionId，核对版本、字节数和摘要。 |

X-Cad-Review 限 2048 字符，使用 ASCII JSON，中文转为 JSON Unicode 转义。operation 为此次保存 UUID，proof 使用 X-Cad-Report 原值，title、source、issue 分别是名称、来源和版次，限 48、64、32 字符。parent 可省略或为直接起点的 ref，含 id 与 seal。参考[浏览器请求](../web/src/ReviewPanel.tsx)和[测试发送器](../tests/test_reviews.py)。服务拒绝空白、路径分隔符及无关字段，不负责验证部门签章。任意文本输入都不应包含凭据。

1. 快查不增加持久业务记录。保存先用请求摘要判断重试，再核对直接起点引用和原件，执行与快查相同的限量工作进程。工位前后都要匹配。新旧评估间没有自动更新关系。
2. 保存使用单进程串行入口。原生运算在工位锁外完成。最后一个数据库事务锁定项目行，再查基版和请求编号，向 `cad-incoming/v1/support/{id}/part.step` 写原件并回读指定版本，在 [cad_incoming_reviews](../server/schema.sql) 追加一行。S3 读写在此短事务内，慢存储可能让同时提交的操作触发锁超时。这个开发方案未验证多实例吞吐。
3. (project, id) 唯一，id 即 operation。base、parent 有同项目外键。snapshot 为服务端序列化的原始字节，包含请求、对象版本信息和无网格结果。seal 是这段字节的 SHA-256，不含数据库保存时间。保留字节可避免 JSON 数字转换影响精确校验。相同请求重放需要原件可读，已移动的工位不会使历史保存回执失效。复用编号改变输入或引用返回 409。新编号代表另一份独立记录。
4. 输入问题 422，版本、指纹或关联冲突 409，原件缺失或无法校验 503。保留 V0.11 的限量与意图头约束。读取可以取消，换页或关闭时可能仍有计算收尾。确认保存后的写入不可通过关闭页面撤销。若回执丢失，优先用同一编号和相同正文重放，表单已丢失则先查列表。
5. 新工位复查会取回原件并校验，读取当前工位状态。输入位姿可继续编辑。换文件后坐标重置，共用旧位姿须显式操作。记录输出 `cad-design/review-1` 在无网格结果之外附 review、当前 placement、可选 start 元数据。快查导出仍为 `cad-design/incoming-1`。两者都不包含桶名、原件或工程提交凭据。导出的 JSON 经浏览器数值转换，不应直接对其字节求服务端报告摘要。

运行 `python -m scripts.check_reviews` 复算[四份独立记录](evidence/data/v012/review-history.json)和[浏览器下载](evidence/data/v012/review-export.json)。原件取自 V0.11 留样。可传任意存放同名两份 JSON 的目录，另加 `--output` 写入全新 CSV。测试通过 CAD_SCREENSHOTS 生成实际输出，不能把运行中的项目资料作为公开留样。

### V0.11　受信单件 STEP 只读评估

在已保存工位打开 [STEP 评估](INCOMING.md)。使用回环地址或 HTTPS，浏览器用 Web Crypto 计算原件摘要。未启用受信客户端身份、跨项目隔离或公网文件处理。仅在已授权单用户环境使用。

- `POST /api/projects/support/incoming` 接收 `application/octet-stream` 原件。需明确 Content-Length，1 至 2097152 字节，禁压缩。沿用 `X-Cad-Intent: local-workbench` 和同源限制。该头仅表达页面意图。另传最多 640 字符的 `X-Cad-Placement` JSON，包含正整数 base、64 位小写十六进制 sha256、有限数 x、y、z（mm）、rx、ry、rz（度）。拒绝额外字段和路径。例见 [API 测试](../tests/test_incoming.py)。
- [接口](../server/api.py) 分块检查实际长度。[工位](../server/support.py) 在读取前和返回前分别核验当前版，使用该版的专属支承座 STEP、落座轴高、止挡规格、已采用路线和目标。计算期间不持有数据库行锁。版本已变返回 409。尺寸或传输超限 413，编码不符 415，位姿、几何和计算问题 422。发生失败不产生候选、操作或工位版本。
- [进程控制](../server/incoming.py) 每个 Web 进程只允许一个原生试查。独立临时目录，固定文件名，参数用 JSON，解释器 -I -B，不继承工程服务环境。输入任务用排序紧凑 JSON，SHA-256 绑定位姿、原件摘要、座体摘要及工位条件。子进程复查输入，父进程核验返回的 basis。没有签名或外部身份。输出上限 8 MiB，超时 24 秒。取消丢弃页面结果，服务器限时收尾。
- [子进程](../server/incoming_worker.py) 在导入内核前设置限制。Windows Job Object 限本进程 1 GiB、单进程。Linux 限地址空间 1 GiB、CPU 软限 20 秒硬限 21 秒、单文件 8 MiB，关闭 core。两端均为同一服务账号，临时目录正常退出时清理。未验证恶意文件隔离、强杀后的残留、网络隔离或多实例总配额。Linux 运行需可写临时空间和建立子进程的权限。
- [几何检查](../server/incoming_check.py) 先筛文本、显式单位、记录和实体声明，再读 OCCT 模型与 FileUnits，检查单根、单实体、拓扑、空间范围和体积。按 `Rz Ry Rx` 作用于列向量，最后加总装平移，矩阵以 3 × 4 行优先返回。实际实体计算使用内核精度。显示网格只供选取和观察。
- `installed` 给安装对，`samples` 给节点，`segments` 逐段返回间隙、交叠、是否符合本段公称要求及可空的静态复现点 witness。交叠大于 10⁻⁶ mm³ 判干涉，其余距离不超过 10⁻⁶ mm 判接触。separate 且有目标时以未舍入距离和目标比较。boxOverlap 仅为提示。axisChain 恒为 unverified。临界间隙不能从显示值反推结论。
- [评估页面](../web/src/Incoming.tsx) 只在当前请求仍有效时呈现结果。JSON 下载格式 `cad-design/incoming-1` 保留输入位姿及除 mesh 外的几何报告，不含原文件。HTTP 结果与下载记录都不得作为工位提交输入。

用 `python -m scripts.check_incoming` 离线验证仓库留样。要复跑合成输入生成，可在空路径运行 `python -m scripts.make_incoming .runtime/new-step`，生成器不覆盖现有文件。复算固定到留样的精确摘要，不同内核版本导出的字节可能不同。用新输入核对时应重新确认独立尺寸与来源。浏览器和 API 回归会分别将 incoming-report.json 和 placements.json 写入 CAD_SCREENSHOTS 目录，配上原件后可指定该目录复算。

### V0.10　按已核对的试算追问

[接口](../server/api.py)增加 `POST /api/projects/support/dialogue`。仅适用于接手中的 Ø32 联合任务，使用与比较相同的本地请求头。一次请求限定一个问题或一项试改。请求无 action、operation 或提交选项，不会写入项目、任务或对象存储。服务不保存对话。

| 字段 | 含义 |
|---|---|
| client、epoch、base | 页面、递增请求序号、工位工程修订 |
| task、proof | 来自最近一次接手、比较、试改或保存的完整任务引用与试算摘要。旧任务版次、跨任务混用及错误摘要返回 409 |
| conditions、changes、choice | 最近已比较的条件、可选分项修订和当前选中的候选 ID。表单脏数据需先比较 |
| text、pending | 1 至 160 字。仅缺来源时返回的 pending 带偏差和随 proof 核对的摘要，可随下一句补依据。摘要不验证人员身份 |
| 回复 | 回显原任务、原 proof、base、epoch 并返回 kind、message、details。answer 解释，clarify 追问，trial 另附变更前后、沿用项、focus 和重新比较的 trial。下一轮用 trial.proof |
| probe | 可空。四段路线的行程反例，包括理论上限、步距内让位、单程、极限位姿、差额和可选讨论建议。不能用该对象进行保存或采用 |

[服务](../server/support.py)重读工位并复算原条件，核对 proof，解析后只重算必要的更改。回复前再次核对工位与任务。旧回包由页面序号、工位、试算和任务引用共同隔离。停止只保证界面不会采用迟到结果，计算进程可能仍在结束。没有锁定让位、其余检查已通过且单程超限时，[解释模块](../server/dialogue.py)按四段几何反算 0.1 mm 让位步距内的最大值，复用公称路径、极限坐标和实体核验。只有能复现行程达标但折边间隙不足的对照时才显示探查入口。反例不进入候选数据。

[工作台输入](../web/src/Support.tsx)按是否接手任务分流。前端只暂留最近五轮短句和一步回退，局部手改、重新比较、保存、选项切换、关闭任务等会重置对应状态。退销和让位锁定沿用已比较值。此入口不调用外部模型。界面只将已核对试算送至现有保存和采用流程。未启用身份、企业授权或生产部署。

浏览器测试只在隔离演练中写出合成的 turns.json。运行 [check_dialogue](../scripts/check_dialogue.py) 时可用 `--trace` 指定记录路径，默认取与演练包同目录的文件，可用 `--output` 指定全新 CSV。脚本针对这组固定输入，不应用于解释任意自然语言。实测见 [EV-0047](evidence/EV-0047.md)。

### V0.9　先存委托，再决定是否采用

同一工位下的任务索引见 [server/tasks.py](../server/tasks.py)，服务端的比较和事务入口见 [server/support.py](../server/support.py)。以 `/api/projects/support` 为前缀。

| 动作 | 输入与返回 | 工程状态 |
|---|---|---|
| GET /tasks | 返回 revision 和每个任务最新快照，含 ref、conditions、changes、inputs、missing、best、calculation、active、lastUsed、delta、carry | 只读，按最新版保存时间倒序 |
| POST /brief，action 为 check | 原有委托或结构化条件。接手时另传 task，须为完整的 id、version、base、title、stamp。返回 result、proof，有任务时带 synced | 重算，不能把其他任务的 proof 用于本任务 |
| POST /tasks | client、epoch、operation、base、title、conditions、proof，可选 changes，续存带原 task。返回新快照、proof、replayed | 只追加任务，工程头不动。相同请求重放，重复操作号改内容、旧页或同名新建会冲突 |
| POST /brief，action 为 prepare | 明确选择合格项，确认预案，传最近保存的 task 和匹配的 proof | 关联任务内容有修改须先续存。未关联任务的旧试算流程仍可用 |
| POST /commit | 原有候选提交接口 | 复核任务最新版与工位基版，一次提交路线、端面链、止挡和委托。恢复后按实际修订计算采用状态 |

[启动建表](../server/schema.sql)新增 cad_brief_tasks，按 project、task、generation 追加 JSON 快照。project 与 operation 唯一，project 与 base 引用既有工程修订。保存与提交共用工位头锁，复核任务版次。旧编号的精确重放返回当时保存结果，界面遇到其他页面的提交应重读最新版。任务不保存候选文件。当前项目没有用户隔离、自动合并、任务归档或分页。列表用于小规模演练。

交接格式 `cad-design/0.9-support` 每个时点记录 task 或 null。采用时 brief 中的关联和清单必须一致。复核工具兼容 0.2 至 0.8。附加的 [check_task](../scripts/check_task.py) 只复算这项已知输入的可信演练，使用 Python 标准库。它核验任务摘要、条件和选择，再由三项极限重算候选。用 `--output` 写全新 CSV。参见[实测](evidence/EV-0046.md)。

## 6　回退与数据恢复边界

V0.14 沿用原评估表和对象版本。试算无持久写入，显式另存才增加原件版本和评估记录。按项目备份策略同时保全数据库和对象。代码可退回 36d48bd 的整套前后端，旧界面不能显示新附加的避让依据。不要用旧界面重建、清除或覆盖这些记录。

V0.13 不变更数据库表、对象或工程交接包。关闭比对页即放弃当前对照，已下载的文件应按项目制度保管。程序可退回 b302504 的配套前后端。保留 V0.12 的评估和原件版本。

V0.12 增加 cad_incoming_reviews 及时间索引，服务启动时按需创建。恢复时应一起保留该表、所有被引用的历史工位与座体、评估原件的指定对象版本。S3 与 PG 没有跨服务原子事务，写对象成功但提交异常时可能留下孤立版本。本版不自动删除或收集这些对象。核查备份、关联与未决写入后再按项目制度处理。程序回退用 e4da818 配套前后端，旧版不能访问新记录。勿删除表、桶或历史文件。

V0.11 没有新表、桶或持久记录。退出试查页即可放弃临时复核，下载件由工程师按项目要求保管。服务回退使用 90532ae 的配套前后端，保留工程目录和对象版本。

V0.10 沿用 V0.9 表结构和 `cad-design/0.9-support` 格式。撤回临时试改只改页面状态。已保存条件需要重新试改并续存。已采用时由当前服务恢复上一工程修订。回看 97b9097 用独立副本及配套前后端，保留现有项目和对象版本。

V0.9 用当前服务恢复既有工程修订，保留任务表。不得用旧程序改写带任务的工程。回看 1665fe4 时使用原版隔离副本和相同时间点的数据。工程交接包未保存其他待办，迁移仍需保全整个项目数据库和对应版本的对象。不要删表或覆盖原工作区。

V0.8 沿用同一数据库结构。请先用本版撤销或恢复历史，勿让旧程序改写含 project 环或 amendment 的工程。回到 d7d8d31 时使用隔离的旧版数据副本。

V0.7 应使用当前服务撤销联合采用或恢复历史修订。含 brief 的修订只能用配套程序继续改。回看 307ae05 时另建隔离副本并使用对应的旧数据。保留演练依据与手改来源标记，文件校验通过不代表条件已由现场责任人确认。

V0.6 的止挡字段和 0.6 交接包需要配套服务。应在当前程序中恢复旧修订，禁止旧服务写入含止挡的工作区。若需回看 d6dd08e，在隔离副本上使用该版本对应的数据。

V0.5 工位清单增加轴向输入、计算依据及失效前输入，无表结构迁移。使用 V0.5 撤销或恢复上一修订。旧版服务不识别尺寸链字段，禁止用其写入 V0.5 工程。需要回看 V0.4 时，在基线 5ec637f 的独立副本和同步保存的旧数据上操作。

V0.4 沿用原表，新增路径清单字段。不要以 V0.3 或更早版本写入包含路径的工程。V0.3 的边界信息同样保存在修订清单。V0.2 不识别这些字段，不要让旧服务打开已经采用 STEP 的工位。业务撤销使用本版的历史恢复。版本降级须在隔离的旧数据副本进行。

本轮没有升级旧工程或改变已有业务服务。停止当前开发服务即可退出试验。回看旧研究基线请另取干净副本，保留所有开工前的未提交文件。不要直接重置工作区。前端构建目录需与后端实现匹配。

- 单次改错使用工作台的撤销或历史恢复。采用超时需用原操作重试。工程交接包只覆盖两个时点的受控零件，缺少中间历史、操作日志和数据库一致性状态。
- 若某对象缺失，保留当前工程、数据库与受影响的确切对象版本。先停止新写入，再按工作区标识核对容器、卷、桶和版本号。符合同一时点的 PG 与 S3 备份应恢复到隔离环境，核对清单、版本、摘要、硬点及至少一次再编辑。确认前不切换原服务。
- 数据库镜像冷启动及历史原件恢复与灾难备份是不同试验。仓库尚无生产备份脚本、恢复点目标或恢复时间承诺。不要单独迁移 `.data`、只复制当前 STEP，或删除对象旧版本来节省空间。

### V0.59　从新库接收改型包并交给下一人

[限定任务终评](PILOT.md) · [操作](RECEIVE.md) · [归档和版本边界](decisions/ADR-0055.md) · [证据](evidence/EV-0096.md)

沿用本页的开发环境，Windows 主机上使用已构建网页、CLI、Chromium、Docker Desktop 与本地 MinIO。命令从仓库根运行，每步成功再继续。测试使用独立临时存储，输出路径必须未占用。不需要模型服务。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m pytest -q tests/test_receive.py
python -m scripts.check_receive
python -m scripts.receive_cases .runtime/received/service
python -m scripts.profile_receive .runtime/received/cpu --ui web/dist --cpu
python -m scripts.profile_receive .runtime/received/gl --ui web/dist
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_SCREENSHOTS='.runtime/received/linux'
python -m pytest -q tests/test_linux.py::test_receive_cold tests/test_linux.py::test_receive_elapsed
```

先按下文的 Linux 构建方法准备当前镜像，或将 CAD_LINUX_IMAGE 指向同一份待测应用。冷接收使用 V0.58 的 transfer/manual.zip 和单独记录的 SHA-256，只有宿主试验脚本能读仓库证据。第二个 Linux 用例专门测量本次全流程时间，另从空委托产生源文件，两个实验的输入不同。核对重采样数据时，将四组新结果放在另一个根目录下的 v059/service、cpu、gl、transfer（取 linux/receive），并在同级的 v059/transfer 中放指定 manual.zip。向 `python -m scripts.check_receive` 传入该 v059 路径，使用启用断言的 Python。离线检查脚本只用于可信样例。

预装临时工位可执行 `python -m scripts.try_takeover --receive --port 7319`。待地址打印后打开。结束前下载所需工程包，`python -m scripts.try_takeover --stop --port 7319` 会丢弃整个临时实例。普通工作台不自动接收样例。

### V0.58　大轴支承重建与手改保护

[试用表](PILOT.md) · [工程师步骤](REBUILD.md) · [接口约定](decisions/ADR-0054.md) · [有限验收](evidence/EV-0095.md)

先用本页的锁定环境、SolidCraft CLI、Chromium 和已构建的网页。以下各命令从仓库根运行。先复核仓库中的公开试件，再选择全新的输出目录复采。服务脚本与浏览器各建一座隔离临时工位，使用同一张原始委托。勿绑定已有业务库桶。每步成功后继续。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m pytest -q tests/test_insert.py
python -m scripts.check_insert
python -m scripts.insert_cases .runtime/insert-study/service
python -m scripts.profile_insert .runtime/insert-study/cpu --ui web/dist --cpu
python -m scripts.profile_insert .runtime/insert-study/gl --ui web/dist
```

把 CAD_LINUX_TEST 设为 1，CAD_LINUX_IMAGE 设为已构建的当前镜像，CAD_SCREENSHOTS 设为未用输出根目录。执行 `python -m pytest -q tests/test_linux.py::test_insert_handover`。将其 insert 子目录作为上面同组结果中的 transfer，执行 `python -m scripts.check_insert .runtime/insert-study`。每组三个版本，检查器仅用于本项目可信合成样例，使用正常启用断言的 Python。临时工程师样例见[使用说明](REBUILD.md)。保留临时实例工作前要先下载包。

### V0.57　从空白委托建立可编辑的双规格首版

[试用剩余项](PILOT.md) · [工程师操作](CONCEPT.md) · [判定与读写契约](decisions/ADR-0053.md) · [验证记录](evidence/EV-0094.md)

用已有开发环境、锁定依赖和本机 CLI。先完成本页的客户端构建。下列命令在仓库根目录执行，替换成未使用的输出目录，交互试用前按本页说明启动开发工作台。服务与浏览器演练会创建并关闭各自的临时数据库和对象空间，勿传入业务实例。公开样例无需配置模型。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m pytest -q tests/test_concept.py tests/test_concept_evidence.py
python -m scripts.check_concept
python -m scripts.concept_cases .runtime/commission/service
python -m scripts.profile_concept .runtime/commission/cpu --ui web/dist --cpu
python -m scripts.profile_concept .runtime/commission/gl --ui web/dist
```

用本页的 Linux 开发镜像测试方法准备当前服务，设置 CAD_LINUX_TEST 为 1、CAD_LINUX_IMAGE 为实际当前镜像、CAD_SCREENSHOTS 为一个未用的结果根目录，执行 `python -m pytest -q tests/test_linux.py::test_concept_handover`。在该根目录的 concept 子目录核对两份包。Linux 与 Windows 共用这次试验的隔离 PG 和版本化对象，测试结束即释放。把该子目录复制为同组结果的 transfer，和 service、cpu、gl 并排，再运行 `python -m scripts.check_concept .runtime/commission`。此工具仅处理项目自带或自行生成并核过的可信样例，需启用 Python 断言。资料已有项目编号，不能拿新跑的不同编号直接比对包摘要。

从新建项目继续时以首版编号查委托，按最新双规格评审编号继续编辑。协议不需要额外的模型服务、密钥或离线 CAD 客户端。旧批次表保留，新建表按已有启动逻辑幂等创建。旧项目没有委托时不自动构造一份设计理由。

### V0.56　从保存版恢复工作位并核对通知

[试用与剩余范围](PILOT.md) · [工程师操作](TAKEOVER.md) · [读写契约](decisions/ADR-0052.md) · [验收](changes/CHG-0080.md) · [本轮实测](evidence/EV-0093.md) · [记录](../server/takeover_records.py) · [装配](../server/takeover_scene.py) · [工程语句和依赖](../server/takeover_impact.py) · [工作区](../web/src/Takeover.tsx) · [依据和结论](../web/src/ImpactPanel.tsx) · [交接校验](../web/src/takeoverStudy.ts)

浏览器入口 ?practice=1&records=&takeover=。保留 cpu 选项。选中后 takeover 为量程 UUID，basis 为版本摘要。d、object、ray、pose、view 标识当前规格、实体、测线、姿态与视图。notice 和 stamp 同时存在才能定位已保存分析。只有工位列表可以不带具体版本。只带量程 ID 的直达请求在第一次成功响应后补全摘要。若不希望从当前开发工作区选择数据，使用 [try_takeover](../scripts/try_takeover.py) 在独立回环端口构建示范。它不接现用库桶，不调用外部模型，也不保留持久工作区。

从仓库根目录使用已准备好的开发环境，先做离线核验。第一项使用已存合成包中的 STEP 和独立算式，不加载服务端判断。第二项重建两个通知包，逐项比较解包后的原件。第三项对真实样例注入错误，包括重新计算内容摘要后仍需拒绝的错误。

```powershell
python -m scripts.check_takeover
python -m scripts.rebuild_takeover
python -m pytest -q tests/test_takeover_evidence.py
node --experimental-strip-types --test web/tests/takeover.test.mjs
```

另行采集要求已构建网页、CLI、Chromium、Docker Desktop、本机 MinIO、v055 与 v059 镜像和临时存储可用。每次用全新目录。下面使用原装配，后端测试会在隔离实例生成上游工位，缺件与竞争注入不会触及日常工作台。跨代重放时 v055 负责签发初始量程，V0.56 的主机服务与容器使用同一隔离 PG 和版本化存储。旧版量程回归继续使用 v054 作为前代。

```powershell
$run = Join-Path '.runtime' ('recheck-takeover-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run
python -m pytest -q tests/test_takeover.py
python -m scripts.takeover_cases "$run/service"
python -m scripts.profile_takeover "$run/cpu" --ui web/dist --cpu
python -m scripts.profile_takeover "$run/gl" --ui web/dist
$env:CAD_SCREENSHOTS = $run
$env:CAD_LINUX_TEST = '1'
$env:CAD_TAKE_PREVIOUS_IMAGE = 'cad-design-workbench:v055'
$env:CAD_METER_PREVIOUS_IMAGE = 'cad-design-workbench:v054'
$env:CAD_LINUX_IMAGE = 'cad-design-workbench:v059'
python -m pytest -q tests/test_linux.py::test_takeover_handover
Copy-Item -LiteralPath "$run/takeover" -Destination "$run/transfer" -Recurse
python -m scripts.check_takeover --root $run
```

样例进程用本机 7316，独立于 dev.py 的 .data。启动时构造工位第 1 版及两条通知，服务就绪后可用下列第二条命令从另一终端关停。进程关闭即释放本次临时数据。要保留评审记录先下载，不要在该环境保存真实项目。

```powershell
python -m scripts.try_takeover
python -m scripts.try_takeover --stop
```

新表只增加通知，不回填旧版。恢复到 v055 时保留关联行及对象。不要以 ZIP 覆盖活动对象，不要把通知当量程签认。迁移、安装、回退与旧项目的限制沿用本文对应章。

### V0.55　测线、量程需求和尺寸链

[操作](METROLOGY.md) · [数据与公式](decisions/ADR-0051.md) · [验收](changes/CHG-0079.md) · [实测](evidence/EV-0092.md) · [输入和计算](../server/metrology.py) · [原件](../server/metrology_source.py) · [短句](../server/metrology_plan.py) · [版本控制](../server/metrology_records.py) · [界面](../web/src/Metrology.tsx) · [三维与截面](../web/src/MetrologyScene.tsx) · [回执](../web/src/metrologyStudy.ts)

#### 调用与定位

从保持版进入时保留 batches、mechanism、mount、hold 和 CPU 选项，meter 为空时取当前量程版，没有版时初始条件来自封存的评审。保存后在地址中带入明确的量程 UUID，刷新逐层复核。退出量程工作区时清除 meter。每个保存版归属于一个确定的保持版，不能把另一个工位的测量段或旧量程版混入。当前查询只读已采用记录，未采用的候选不自动成为依据。

本机 POST 路径、字段和运算见 [ADR-0051](decisions/ADR-0051.md)。由工作台发送本机请求头，示例客户端见 [metrology_cases.py](../scripts/metrology_cases.py)。试算发送的 spec 只含 hold、p01、p02、root20、root32、reserve。每个窗口为 near 与 far。意图为可选的 120 字以内短句。生产签认、测头坐标、对象存储位置不在输入内。保存说明为 1 至 160 字的单行可打印文字。保存前复算，写入的每个归档不超过 40 MiB。错误输入返回 422，版本或计算冲突返回 409，存储不可用返回 503。语句歧义和硬点冲突保留可核对的草案与建议，不作为写入请求处理。

新表 cad_range_studies 使用保持版、序号、父版、版本快照及摘要。服务重开自动增量建表，不迁移或回填原有工程记录。旧应用不读取这张表。部署回退保留表和原对象版本。实测使用隔离实例。新的测量方法、单位、支承形式或封印内容要求升级格式并为旧版提供独立重放路径。

#### 复核、重放与重新采集

前两条命令对已入库的合成资料运行，不接项目库。独立程序从交接包重新识别 STEP 中的零件，重算读数、边界和余量。第二条从同一保持版和三组输入重放，核对重建后的每个包内文件。

```powershell
python -m scripts.check_metrology
python -m scripts.rebuild_metrology
python -m pytest -q tests/test_metrology_evidence.py
node --experimental-strip-types --test web/tests/metrology.test.mjs
```

重新采集须先按本文准备本机独立 PG、MinIO、CLI、Playwright 和已构建的 web/dist，以及本机 Docker 的 v054、v059 镜像。下述命令使用临时目录。每一步成功后继续，失败时保留现场。不要把项目或业务数据配置成测试源。

```powershell
$run = Join-Path '.runtime' ('recheck-range-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run
python -m pytest -q tests/test_metrology.py
python -m scripts.metrology_cases "$run/service"
python -m scripts.profile_metrology "$run/cpu" --ui web/dist --cpu
python -m scripts.profile_metrology "$run/gl" --ui web/dist
$env:CAD_SCREENSHOTS = $run
$env:CAD_LINUX_TEST = '1'
$env:CAD_METER_PREVIOUS_IMAGE = 'cad-design-workbench:v054'
$env:CAD_LINUX_IMAGE = 'cad-design-workbench:v059'
python -m pytest -q tests/test_linux.py::test_metrology_handover
python -m scripts.check_metrology_precision --image cad-design-workbench:v059
Copy-Item -LiteralPath "$run/metrology" -Destination "$run/transfer" -Recurse
python -m scripts.check_metrology --root $run
```

[方向精度复核](../scripts/check_metrology_precision.py)使用 V0.54 的三组已存保持包，向指定的本机镜像送入合成参数和测线依据，禁用容器网络和自动拉取。逐份比较主机与容器的完整结果，再比对存档的 57 个报告摘要。

外层四组目录分别来自服务、CPU、WebGL 和跨端交接。操作号、对象版本和计时会变化，应比对同次出包的字节与内层几何关系。重复使用同一输出目录会中断采集。运行跨代全套测试时还要按下文提供早期镜像环境变量。不要覆盖上轮证据。

### V0.54　工件保持和取件

[工程师操作](HOLDING.md) · [接触和路径假设](decisions/ADR-0050.md) · [验收](changes/CHG-0078.md) · [证据](evidence/EV-0091.md) · [读取与建模](../server/holding_shape.py) · [几何检查](../server/holding_checks.py) · [输入、导出](../server/holding.py) · [版本](../server/holding_records.py) · [视图](../web/src/Holding.tsx) · [渲染](../web/src/HoldingScene.tsx) · [回执核对](../web/src/holdingStudy.ts)

#### 版本和接口

按 batches → mechanism → mount → hold 保留上游引用。地址只记录要打开的版本，保存以服务器封存快照为准。退出保持工作区时清除 hold。POST 使用本机工作台请求约束和 /api/practice/holds/ 前缀。Ref 为 id 和 seal。每次提交均提交整组输入，不能把浏览器上次的检查结果直接写回。

| 路由后缀 | 必填输入 | 核对点 |
| --- | --- | --- |
| open | mount 为安装 Ref，identity 为保持 UUID 或 null | 打开指定版本、当前版本或初始方案，返回 parent、mechanical、record 和 preview |
| preview | spec 和 base，首版 base 为 null，否则为当前保持 Ref | 检查前后核对版次。preview 包含 report、fingerprint、views 和 reused。显示网格和复用信息不参与报告指纹 |
| save | 同 preview，增加 operation、expected 和 note | 操作 UUID、期望报告摘要、1 至 160 字的可打印单行说明。返回 record 和 replayed |
| handover | 封存保持 Ref | 重读原件和对应对象版本，复核后返回交接 ZIP。前端下载后再比对整包摘要 |

spec 中 mount 必填。style 为 end、top、both 之一。bar 为 off 或 loosen。release20 和 release32 各 2 至 10，最多一位小数。draw 为 3 至 8 的整数。size 选 6 或 8，driver 选 10 或 14。可选 step32 默认为 false，序列化时省略。仅严格布尔 true 表示工程师提出试压大轴 Ø30 段。需要同时有足够长的实测圆柱段和上压构型。原状态下显示候选、阻止不贴合的结果保存。选中时 interface.step 保存候选段及边距、接触高度和细端长度。work.shoulderGap 是压头实体距相邻大径的实测间隙。未识别字段、布尔代数字和越界参数应拒绝。版本或报告冲突返回 409，服务或对象不可用返回 503，输入结构不合法返回 422。保存失败先查看是否已按原操作号提交，重试时须保持同一组输入。

新表 cad_work_holds 将版次归到安装版，保存命令、父版、归档版本和快照摘要。PG 事务锁与上游共用。归档上限 32 MiB。用临时服务验证 schema 的增量应用。旧程序不识别保持版，回到旧程序仍需保留表和原对象版本。

#### 离线复核和重新采集

可信样例可用下列命令复核。第一条使用独立脚本读取嵌套存档，第二条调用几何生成器从同一份安装版重建三版。另可用 --pressure 复查台阶反例。三个脚本入口不需要浏览器、数据库或网络。OCCT 会输出 STEP 导出日志，机器比较请用最后一条测试中的结构化结果。

```powershell
python -m scripts.check_holding
python -m scripts.check_holding --pressure
python -m scripts.rebuild_holding
python -m pytest -q tests/test_holding_evidence.py
```

重新采集需要独立临时 PG、版本化对象、CLI、浏览器、已构建网页以及 Docker 中的 v053 和 v059 服务镜像。仅在隔离测试环境运行。逐步确认上一步成功，改用全新输出目录以免覆盖原证据。

```powershell
$run = Join-Path '.runtime' ('recheck-hold-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run
python -m pytest -q tests/test_holding.py
python -m scripts.holding_cases "$run/service"
python -m scripts.profile_holding "$run/cpu" --ui web/dist --cpu
python -m scripts.profile_holding "$run/gl" --ui web/dist
python -m scripts.profile_holding "$run/step/web" --step --ui web/dist
python -m scripts.profile_holding "$run/step/cpu" --step --cpu --ui web/dist
$env:CAD_SCREENSHOTS = $run
$env:CAD_LINUX_TEST = '1'
$env:CAD_HOLD_PREVIOUS_IMAGE = 'cad-design-workbench:v053'
$env:CAD_LINUX_IMAGE = 'cad-design-workbench:v059'
python -m pytest -q tests/test_linux.py::test_holding_handover tests/test_linux.py::test_pressure_land_handover
```

新采集的跨平台目录名为 holds。若用 --root 指向新的四组复核文件，应将该组复制到新目录内的 transfer，与 service、cpu、gl 并列。另将 pressure 复制到新目录的 step/transfer，与 step/web 并列。--pressure 检查后一组。测试生成新的版本号、操作号和对象摘要，不能用新包覆盖旧证据。对比工件朝向、接触数量、间隙、端杆退距、受影响批次、三版重建与同次跨端下载字节。全套回归的其他旧镜像参数见下文。

### V0.53　支承安装和压架送入

[演练](MOUNTING.md) · [定位与路径依据](decisions/ADR-0049.md) · [交付实测](evidence/EV-0090.md) · [实体识别](../server/mounting_shape.py) · [位置、约束与运动](../server/mounting_motion.py) · [模型、归档](../server/mounting.py) · [存取](../server/mounting_records.py) · [页面](../web/src/Mounting.tsx) · [视口](../web/src/MountingScene.tsx) · [回执核对](../web/src/mountingStudy.ts)

#### 输入与版次

沿用双规格评审、机械版及其各自的版本引用 {id, seal}。工作台 URL 的 batches、mechanism、mount 依次确定评审、机械和支承安装。选定历史版后刷新还回该版。返回上层删除下层参数。地址不能代替内容核验。机械试改尚未保存时不将预览作为安装依据。

同一服务的 `/api/practice/mounts/` 下使用 POST。沿用本机工作台请求约束，不新增独立端口。引用与归档 SHA-256 分开，前者是 PG 快照的摘要，后者核验指定对象版本。所有字段必须明确提供，不接受额外字段。

| 后缀 | 请求 | 成功时 |
| --- | --- | --- |
| open | mechanism 引用，identity 为安装 UUID 或 null | 返回 parent、record、preview。未指定版取该机械版最新，尚无记录时取初始提案，record 为 null |
| preview | spec、base。base 为安装引用，第一版前传 null | 只读计算，仍附原已存安装记录。依据改变时冲突 |
| save | 在 preview 请求上增加 operation、expected、note | 重算、写对象、事务核对后返回 record 和 replayed |
| handover | 安装引用 | 复查上游与结果后取指定归档，保留原字节 |

spec 必填 mechanism、locators、thickness、error、lift、drive、handle。locators 为 single、rounds 或 relieved。板厚取 4 至 10 的整数。孔距偏差绝对值从 0 至 0.300，最多三位小数。抬高从 10 到 22，最多一位小数。drive 为 sequential 或 paired。手柄外径只取整数 44 或 48。长度为 mm。布尔值不能代替数值。operation 为一次保存意图的 UUID，expected 是预览报告摘要，note 为去掉两端空白后 1 至 160 字的单行可打印说明。相同回执重放要求整个请求相同。重放发生在重新读取对象之前，不能用来证明归档仍可下载。

报告格式为 `cad-design/M12-mounting-1`。浏览器可往返的数字参与摘要，网格不参与。report 保留机械指纹、原包摘要、评审、原量程决定、两个工作位置、压架与单件定义、位姿、工具轴线、判据、待办和阻断项。items 给出已放置的新件和工具，views 按轴径给出原装配。服务按两批完整计算，未继承上一节机械试改的进度流和增量缓存。网页回读比对输入、标识、两批位置、路径、工具与必要部件，保存以服务重算为准。输入改动时原画面保留，未提交的数值不更新图形。

#### 错误、并发与恢复

- 422 表示结构或输入不正确。409 包括引用、依据、版本或者计算条件冲突。缺失的来源、对象或损坏快照会阻止后续操作，存储不可用返回 503。先从已确认的上游重新打开，不以最近的同名文件替换。
- 启动时幂等增加 `cad_seat_mounts` 表。每行关联一个已存机械版本，parent 指向上一次安装版，序号在机械版本内唯一。历史版在更新上游后仍可按引用读取。上游另一机械版须独立开始。旧程序看不到新增功能，保留原表和版本化对象以便回退。
- 读取时指定对象存储版本，外层归档上限 24 MiB。对象逻辑范围为 `seat-mounts/{机械版 UUID}`。先写版本化归档，提交前与机械版共用 PG 事务锁 (44129, 3)，再次核对基版、父版和操作号。重建和对象上传在锁外。两次核对之间若出现其他提交，早发请求不得覆盖胜出版本。失败可能留下无记录引用的对象版本，自动重试不应清桶或删除历史版本。
- 预览读取原评审来源和指定机械归档，保存与下载另外执行上游完整核对。源归档和测量条件要随 PG 一并恢复。离线包可用于审阅，不能直接导入为可信历史。

#### 重现

使用上文的 Windows 开发环境，在仓库根目录运行。独立读包只需要仓库的合成件和 OCCT 依赖。离线重建重用服务的建模代码，标准输出含 OCCT 传输记录，结果 JSON 从 editions 所在的外层对象开始。测试使用项目临时环境，先确认本机 PG 容器、版本化对象测试程序和 SolidCraft CLI 就绪。

```powershell
python -m scripts.check_mounting
python -m scripts.rebuild_mounting
python -m pytest -q tests/test_mounting.py tests/test_mounting_evidence.py
npm --prefix web test
```

完整重采集使用全新目录和已准备的旧版 v052、当前 v059 Linux 服务镜像。网页脚本采用 Playwright，先构建本版 web/dist。每步确认成功后再继续。不要将研究输入或测试版本写到业务存储。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$run=Join-Path '.runtime' ('mount-' + [guid]::NewGuid().ToString('N'))
python -m scripts.mounting_cases "$run/service"
python -m scripts.profile_mounting "$run/cpu" --cpu
python -m scripts.profile_mounting "$run/gl"
$env:CAD_SCREENSHOTS=$run
$env:CAD_LINUX_TEST='1'
$env:CAD_MOUNT_PREVIOUS_IMAGE='cad-design-workbench:v052'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
python -m pytest -q tests/test_linux.py::test_mounting_handover
$audit=Join-Path $run 'audit'
$null=New-Item -ItemType Directory -Path $audit
foreach ($part in @('service','cpu','gl')) {
  Copy-Item -LiteralPath (Join-Path $run $part) -Destination (Join-Path $audit $part) -Recurse
}
Copy-Item -LiteralPath "$run/mounts" -Destination "$audit/transfer" -Recurse
python -m scripts.check_mounting --root $audit
```

独立脚本要求根目录只有四组归档。上例在全新核对目录中只放 service、cpu、gl、transfer。不要对第三方压缩包使用此脚本。比较实体位置与几何性质，重建 STEP 的文件头可变化。历史交付的原归档仍要求逐字节相同。

### V0.52　连续试改、取消与过期恢复

[使用步骤](CONTINUOUS.md) · [为何按位置重建](decisions/ADR-0048.md) · [实测](evidence/EV-0089.md) · [会话](../server/mechanism_run.py) · [临时结果](../server/mechanism_memo.py) · [网页收件](../web/src/mechanismProgress.ts) · [交互](../web/src/Mechanism.tsx)

#### 兼容性

保留 V0.51 四个路由、格式和表结构。没有新增对象前缀或迁移。同步 open 与 preview 经过同一试算逻辑，仍给原 JSON。旧 preview 入口未提供用户看到的机械基版，无法发现请求开始前的本地视图过期。新网页使用带基版的 progress。保存与下载路径继续执行完整计算。以下 V0.51 小节中有关每次完全重建、操作期间锁输入的描述适用于原版本。

#### 试算协议

POST `/api/practice/mechanisms/progress`，JSON 加 `X-Cad-Intent: local-workbench`。顶层字段必须含 attempt、request、fresh。每次请求使用全新 UUID。fresh 为严格布尔，true 清除该评审下的短期条目并让旧计算不能重新发布。request 二选一。

- 打开用 review 和 identity。review 含已保存评审的 id 与 seal，identity 指定已存机械 UUID，null 取这条评审下的最新版或起始方案。
- 试改用 spec 和 base。spec 结构见下节，base 是当前机械版 id 和 seal，首次设计传 null。开始时核对基版，结束时复读引用。试改无权改另一条评审或跳到其他保存点。

结构不符返回 422。受理后 HTTP 200，类型 application/x-ndjson，UTF-8，Cache-Control 为 no-store，X-Accel-Buffering 为 no。每条一行，以 LF 结束，每行带相同 attempt。HTTP 分块和字符、行没有对齐保证。代理需允许逐段传输。长间隔时代理超时会导致重试，本轮未测公网代理。

| 顺序 | type | 收到后可知道什么 |
| --- | --- | --- |
| 1 | source | origin 是评审证明指纹，record 为这次选择的机械引用或 null。已读取两份原件 |
| 2 | plan | order 是原件顺序的两个直径。reused 只说明是否沿用上游识别，不能推断几何是否已算 |
| 3、4 | position | 按 order 依次给 diameter、reach 和 reused，单位 mm。直径标识工作位置，不能假设第一件是 Ø20 |
| 5 | result | record 是完整记录或 null，preview 与同步打开的详细预览一致。尚不可替换画面 |
| 6 | done | sha256 对第 5 行的原始 UTF-8 字节计算，含行末 LF。还要等流正常结束 |

任一计算阶段失败可以 error 结尾，reason 只区分 input、changed、unavailable，依次为检查输入、重开最新、核对依赖和存储。断连可能得不到任何结束帧。六行之外的内容、缺最后换行、解码失败、超过 24 MiB、请求号错、强制重算却报复用、摘要或版本不符均不得提交给图形和保存。浏览器涉摘要和 UUID 的 API 需要本地可信源或 HTTPS。收到完整结果还要用 [checkDetail 与 checkDetailRecord](../web/src/batchStudy.ts)核对报告和引用。

停止或键入新值会取消上次浏览器读取。服务端的长计算在工作线程执行，检查连接的时机在读件、上游、两个位置和汇总各自开始之前。已启动的原生调用可能继续。停用本轮复用可以用全部复算，重启服务也清空所有进程内条目。保存状态不靠这些数据恢复。若在保存时连接断开，核查操作号与当前记录，勿盲发新操作号。

#### 复核与复测

用仓库所附样件复核。下面的命令在已激活开发环境的仓库根目录执行。脚本使用断言，保留正常 Python 模式。离线重建只执行摘要已固定的合成演练件。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_SOLIDCRAFT_CLI=(Resolve-Path .runtime/bin/solidcraft-cli.exe).Path
python -m scripts.check_continuous
python -m scripts.rebuild_mechanism --continuous
python -m pytest -q tests/test_mechanism_run.py tests/test_continuous_evidence.py
node --experimental-strip-types --test web/tests/mechanismProgress.test.mjs
```

完整采集要先按前文准备临时 PostgreSQL、版本化对象服务、浏览器、构建后的网页和本地 Linux 镜像。V0.50 建评审，V0.51 建机械版，当前版负责后续读写。各步骤成功后再继续。输出到新目录。前后对比时，先在基线 9930f24 使用该版服务及网页对同一套 measure_mechanism、profile_mechanism 串行采集，再在本版重复。避免同时运行其他高负载任务。

```powershell
$run='.runtime/continuous-recheck'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh output path' }
python -m scripts.measure_mechanism "$run/after"
python -m scripts.profile_mechanism "$run/cpu" --cpu
python -m scripts.profile_mechanism "$run/gl"
python -m scripts.profile_continuous "$run/ux-cpu" --cpu
python -m scripts.profile_continuous "$run/ux-gl"
python -m scripts.mechanism_cases "$run/service"
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_MECHANISM_PREVIOUS_IMAGE='cad-design-workbench:v050'
$env:CAD_CONTINUOUS_PREVIOUS_IMAGE='cad-design-workbench:v051'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_mechanism_handover tests/test_linux.py::test_continuous_handover
if ($LASTEXITCODE) { throw 'Check both transfers' }
Copy-Item -LiteralPath "$run/linux/mechanisms" -Destination "$run/transfer" -Recurse
Copy-Item -LiteralPath "$run/linux/continuous" -Destination "$run/upgrade" -Recurse
Copy-Item -LiteralPath "$run/after/latency.json" -Destination "$run/latency.json"
```

若要用 `python -m scripts.check_continuous $run` 重验完整对照，把同机同浏览器采集的基线计时放入该目录的 before 子目录。保留 latency.json，另将两份旧版网页 journal.json 分别存为 cpu.json 与 gl.json。仓库只为旧版保留 browser、cpu、clicks、seconds、reopened 五项。检查器复核这条固定演练路径的动作和计算次数，换输入、点击或渲染模式时需要建立新实验。时间差仅作观测。归档包会带新编号和摘要，不要改动已发表的摘要去执行来源不明的原生文件。

### V0.51　评审下的可编辑装配

[演练](MECHANISM.md) · [设计决定](decisions/ADR-0047.md) · [实测与偏差](evidence/EV-0088.md) · [接口](../server/api.py) · [计算](../server/mechanism.py) · [实体](../server/mechanism_geometry.py) · [交接文件](../server/mechanism_files.py) · [历史](../server/mechanism_records.py) · [视图](../web/src/Mechanism.tsx)

#### 交互与计算边界

从双规格评审的指定 UUID 进入。网页参数 batches 标识评审，mechanism 为空值时打开该评审下最新机械版，没有记录则从评审起步。给定机械 UUID 时只开对应的历史。浏览器先重放原评审，核对两件原文、输入和结论，再用评审引用向服务发起机械请求。四个 POST 路由均以 `/api/practice/mechanisms` 为前缀，JSON 请求使用本地工作台意图头。引用由 id 和 seal 构成。seal 是快照校验值，不承担用户身份认证。

| 动作 | 输入 | 返回与条件 |
| --- | --- | --- |
| /open | review 和 identity，后者显式给 UUID 或 null | record 和 preview。首次设计的 record 为空。已存版先核对归档对象、来源和重算结果 |
| /preview | review、drives、mode、tool | report、fingerprint 和两组 views。工具干涉属于可见的设计结果，返回 blocked 且不生成安装成功证据 |
| /save | operation、新版的 base 或首版 null、spec、expected、note | 服务重新计算并出两套总装。成功返回 record 和 replayed。note 是 1 至 160 字符可打印单行说明。没有可写的放行字段 |
| /handover | 所选机械版 id 和 seal | 复核评审与工程结论，再读该版 ZIP。浏览器核对完整包 SHA-256 后提供下载 |

drives 为空对象表示回到评审初值，否则必须一次传完整的一组关联。共用为 `{"common":7}`，分挡为 `{"20":16.75,"32":6.675}`。按 mm 输入数字，统一外界 4 至 20，步距 0.001，再受该次评审区间和锁定值限制。mode 为 separate 或 together，tool 为 13 或 11.5。不能提交别的支承、定位面或量程以绕过原评审。操作时禁用保存和相应输入，刷新或离开会丢弃未存的草案。取消浏览器请求没有撤回已到服务端的保存事务的效果。

每次计算先依据[评审版本](../server/batch_records.py)按原顺序取件，重新核对两件的内容和确认，随后才计算轴向条件、压紧接口及实体。机械指纹覆盖工程报告，包含评审摘要、组、状态、种子、检查与待办。传输网格不进入指纹。物理证据中的指定实体读数取六位小数以减少跨端尾差。求解和触发条件仍沿用各自精度，屏显精度不可用作放行判断。

#### 存储、重试与恢复

启动时按 [schema.sql](../server/schema.sql) 为现有评审增加 cad_batch_mechanisms 表。历史评审无需回填。主键为操作 UUID，外键指向确切评审及上一机械版。每个评审下 revision 唯一且从 1 开始，父版最多一个后继。snapshot 保留请求、版次和归档回执，seal 取快照摘要。对象路径为 `cad-retainer/v1/mechanisms/{review}/{operation}/fixed.zip`，上限 16 MiB。按桶、版本、长度和摘要核验，禁止以同名当前对象代替。

- 先查同号命令，检查前版，读原件并复算。写对象和读回通过后，在 PG 事务内取 advisory lock (44129,3)，再查命令、当前版和评审，最后插入。锁不覆盖长时间内核计算。相同命令重试返回原回执，改内容却复用操作号或基于旧版另存时拒绝。发现分叉时重新打开最新机械版，用自己的交接说明重新核对，不能自动合并尺寸。
- 422 检查输入类型、缺项、步距和区间。409 检查来源、版本、过期结果、是否仍有干涉。对象缺失、回执异常或存储故障按 503 处理。出错不应宣称保存成功。中断可能留下未被版本引用的孤立对象。先对照数据库和对象版本，禁止以覆盖当前对象或清空桶恢复。
- 恢复需同一时间点的 PG、评审原件、机械交接对象及各自版本、兼容 CLI 和计算版本。回退应用时保留新表和对象，V0.50 能继续读原评审，无法使用新机械入口。恢复后抽查两个版次及下载摘要。这里仅试验了从旧版评审升级和重启读取，未执行现场灾备或降级演练。

#### 复核

先准备前文 Python 环境、CLI 0.62.0、Chromium、网页产物、隔离 PG 和版本化对象服务。使用合成资料，本机隔离启动器会检查依赖。每条命令失败时保留当前输出，定位后换空目录重新采集。避免把旧项目证据当成新测量。第一组针对随库原件，离线改参脚本只接受内置摘要匹配的演练包。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_SOLIDCRAFT_CLI=(Resolve-Path .runtime/bin/solidcraft-cli.exe).Path
python -m scripts.check_mechanism
python -m scripts.rebuild_mechanism
python -m pytest -q tests/test_mechanism_evidence.py tests/test_mechanism.py
node --experimental-strip-types --test web/tests/mechanism.test.mjs
```

新采集需要准备与基线 b019017 相同的 V0.50 旧镜像，以及当前 V0.57 镜像。旧版用来创建上游评审。临时对象服务地址需允许本机与测试容器访问。

```powershell
$run='.runtime/mechanism-recheck'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh output path' }
python -m scripts.mechanism_cases "$run/service"
python -m scripts.measure_mechanism "$run/timing"
python -m scripts.profile_mechanism "$run/cpu" --cpu
python -m scripts.profile_mechanism "$run/gl"
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_MECHANISM_PREVIOUS_IMAGE='cad-design-workbench:v050'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_mechanism_handover
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the transfer run' }
Copy-Item -LiteralPath "$run/linux/mechanisms" -Destination "$run/transfer" -Recurse
python -m scripts.check_mechanism $run
```

复核脚本仅适用于这些已知来源、左端、22 mm 孔距和约定的两份脚本行程。断言是检查的一部分，使用正常 Python 模式。不要对未知包直接执行原生命令。重采集会产生新的操作编号，比较工程判据和当前回执。Windows 与 Linux 对同一个已保存的对象应取回逐字节相同的 ZIP。

### V0.50　互斥批次与共用工位评审

[设计取舍](decisions/ADR-0046.md) · [演练](BATCH.md) · [采集与失败记录](evidence/EV-0087.md) · [计算](../server/batch_plan.py) · [版本](../server/batch_records.py) · [交互](../web/src/Batch.tsx) · [校验](../web/src/batchStudy.ts)

#### 请求边界与不变量

所有路由位于 `/api/practice/batches`，沿用本机工作台意图头和同源边界。读件采用浏览器本机或 HTTPS 的 Web Crypto 计算 SHA-256。现有单件请求的长度限制保持不变。表中的路径相对这个前缀。

| 请求 | 输入与用途 | 失效处理 |
| --- | --- | --- |
| POST /plan | 两份 STEP 字节按 parts 顺序无分隔连续传输。表单为 Query。返回 report、fingerprint、confirm 和两套视图 | 字节不符、重复规格、版本不同或与委托冲突时不更新方案。合法但尚缺选段时返回待选 |
| POST /save | 原样再次传输两个文件。表单为 Accept。只允许明确保存 study，重算与现场核准独立 | 旧结果、错序确认、换件、分叉、不同命令重用编号均拒绝。相同请求可重取原结果 |
| GET 根路径 | 按时间与编号降序，单页 30 项。before 为前一页最后一项的 UUID | 缺失游标拒绝。摘要损坏项标明不可用，其他记录仍可列出 |
| GET /{identity} | 读取不可变表单、结论、原引用和同系列最新引用 | 不凭标题找原件。按所选版核验，不将当前版替成最新 |
| POST /source | JSON 原版 id、seal，按保存顺序拼回两份原件，浏览器依据原始长度拆分并核对两份摘要 | 缺一份或对象版本不符时整次失败。视图按两份实际输入重新生成 |
| POST /handover | 同一 JSON 引用。复读原件，重算并完整匹配已存报告，输出 ZIP | 不导出暂缺原件、篡改或重算不一致的方案 |

对 plan 和 save，Content-Type 限 application/octet-stream，禁压缩，需确切 Content-Length。每件大于零且最多 2 MiB。两件总计至多 4 MiB。X-Cad-Placement 为转义成 ASCII 的 JSON，分别限 4096 和 6144 字符。传输超时 30 秒。统一拒绝未知字段。422 对应格式、参数、几何范围或委托不符，409 对应内容或版本冲突，503 包括原始存储不可复核。此处的时间上限只约束接收原文，求解和读包另计。

Query.parts 为两个 Part，顺序与文件一致，含 sha256、size、brief、pick、requiredPitch。选面 pick 包含基于当前件识别结果的 basis、外圆 target 和端面 end。可选键允许空值。每件最多 96 字的简短委托。产品层不会把文件路径、查看记录的 UI 状态或选面名称当成稳定引用。公共条件 pitch 为 21 或 22，网页固定 22。oneStop 要求止挡共用，microns 选择 30 或 32，screen 加入试挡片，extension 为 0 至 7 并限六位小数，declined 仅在 extension 为 0 时可设。界面换件清空该件委托、几何选择和公共试扩量程，保留安装架接口要求与另一件条件。

Accept 中 operation 为新 UUID，base 为空或原版引用，title 为 1 至 48 个可显示字符。query 对应本次完整请求，expected 对应本次计算摘要，confirm 依次核对两个原件、轴向、几何依据、所选外圆和定位端。decision 限 study。允许保存有明确问题的评审，拒绝未指定测量对象的半成品。所有方案始终为 provisional。判定仅覆盖约定范围。

#### 存储、升级与恢复

首次初始化时在项目自己的隔离 PG 中增加 [cad_batch_reviews](../server/schema.sql)。无原表变更或历史记录回填。每条记录的系列与版次组合唯一。第一版 ID 等于系列 ID。后继保留原 ID、摘要和同一系列。PG 中的规范字节及摘要绑定两个原件的桶名、版本、摘要与大小。网页与交接包均不含存储定位凭据。

先读取基版和当前版，在事务外复算。每份原文以独立的对象版本保存并读回。最后在短事务持有评审写锁，再查操作重放及基版，追加一条快照。某一原件上传失败或另一编辑先落库，可能留下未被引用的对象版本，不会产生只保留一件的半版。没有自动清理对象的任务。需要恢复时，应同时恢复同一时点的数据库与全部原始对象版本到隔离副本。先核对系列、摘要和交接包，再决定是否切换。旧版程序不展示该表，回退需保留新版表与对应对象。

交接 ZIP 中的 shaft-20.step 和 shaft-32.step 为原始工件，文件名按已识别的规格固定。review.json 包含方案引用、表单、两批报告与判断，readme.txt 为评审说明。sha256.txt 列出其余四项。导出采用确定性顺序与固定 ZIP 时间戳，中央目录中建档系统字段统一为 0，避免默认值随操作系统变化。两个平台对同一版按完整文件比对，未对不同压缩库版本作出保证。交接包不包含工位可制造图纸和外部部门授权。

#### 离线复核与独立重采集

从仓库根目录、已激活的开发环境运行。离线核验只接收仓库中约定的合成样件和采集目录，需保持 Python 断言启用。

```powershell
python -m scripts.check_batch
python -m pytest -q tests/test_batch_evidence.py
npm.cmd --prefix web test
```

重采集前准备 Windows 临时 PG、临时版本化 MinIO、Solidcraft CLI、Chromium、已构建的 web/dist，以及可由主机和容器共同访问的隔离环境。旧版镜像使用 7a174f0 对应的 V0.49。当前镜像使用本版文件。避免覆盖已有实测，逐步核查每条命令的退出码。换到未使用的目录名不影响结果。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$run='.runtime/batch-recheck'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh output path' }
python -m pytest -q tests/test_batch.py
python -m scripts.batch_cases "$run/service"
python -m scripts.profile_batch "$run/cpu" --cpu
python -m scripts.profile_batch "$run/gl"
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_BATCH_PREVIOUS_IMAGE='cad-design-workbench:v049'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_batch_handover
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the transfer run' }
Copy-Item -LiteralPath "$run/linux/batches" -Destination "$run/transfer" -Recurse
python -m scripts.check_batch $run
```

V0.50 离线构建的两个中间镜像分别保留为 v050-prezip 和 v050-ui。最终镜像修复归档字段，本机 v050 与 v050-zip 均指向该镜像。用当前测试重新采集时请使用当前服务镜像，旧镜像保留用于复查当时的实现。重采集会产生独立 UUID 和计时。按本次资料重算，不能要求与历史记录逐字节相同。不同系统读取同一条记录时，应能取回相同版本的交付。

### V0.49　连续换件与设计依据

[演练说明](PRECEDENT.md) · [工程判断](decisions/ADR-0045.md) · [实测与反例](evidence/EV-0086.md) · [查找与比对](../server/precedent.py) · [原位复核与提交](../server/duty_change.py) · [工作台交互](../web/src/Precedent.tsx) · [前端校验](../web/src/dutyChangeStudy.ts)

#### 只读提示和已采用结果的区别

使用上一节开发环境及下方 V0.48 的 STEP 二进制接口。首次打开新件时无需附加请求。工作台在响应中查找可选字段 `precedent`。对应的提示是读取时计算的，不改变原分工、工位和已签历史报告。无历史时不附提示。

| 提示 status | 判据与行为 |
| --- | --- |
| available | 在当前分工或连续的祖先版本找到已采用目标。沿途两项的工位引用和分工未变。各有唯一正重叠外圆。待工程师核对新选段 |
| reassigned | 曾变化过职责或分工方式。回看来源，不提供引用入口 |
| edited | 关联工位版本变过。需要按当前版独立复核 |
| ambiguous | 可能的同规格外圆不唯一、没有正重叠，或用户选择错段。clarify 自 0 起标识需要消歧的任务 |
| unavailable | 父引用、版次或封存记录无法验证。不提供未核实的历史内容 |

提示的 `basis` 只携带已采用设计的出处、两工位引用、被检工件、方向、目标、端面、保护项、外伸前后值、窗口、实得余量和是否改过硬点。`evidence` 固定为 `accepted-design`。不可用的记录不带 basis。页面允许打开原版分工，并在新件上分别点选两段。同一按钮只对当前显示的选段和目标求解。

#### 有来源的委托

工程师明确参考先例时，在原 review 的 JSON 头中同时提供以下内容。

- `base` 仍是当前分工的 id 与 seal。`selection` 来自本次 STEP 的轴向、识别依据和两个不同目标键。文件长度与 SHA-256 仍按本次原始字节校核。
- `precedent` 是来源分工的 id 和 seal，取自先例提示的 basis.source。来源可以是当前版，或引用关系仍完全连续的较早版本。服务从 base 独立回查并比较，不能按请求中的任意 ID 搜索其他分工。
- `goal` 指向本次要调整的新外圆键和本次明确的受控中文条件。可以改写下限。改换工位应退出先例引用，独立发起新要求。单独给来源、没有明确目标、缺少任一外圆、越出责任范围或依据不符时停止。只使用普通手动或普通目标时无需 precedent。

引用成功后 `report.comparison` 记录 basis、本次原位定位余量 atCurrent、本次窗口 currentWindow、下限是否变化 changedGoal 与结果 result。保持和调整分别为 keep、adjust。其他结果沿用 V0.48 的不通过状态。原位诊断的数值不能用作采用凭据。新的目标仍要经过原几何检查，采用仍要求本次完整的 expected、操作编号、两项动作和必要的硬点变更依据。

写入前重新读取来源并核对分工和关联的工位版本，必要时锁住查到的父记录。内容冲突返回 409。由原分工、工位或文件损坏导致的不可恢复读取错误仍按原失败处理。旧手动换件的 query 及指纹不添加空引用。已采用的新分工在重开时保留比较结论，[改动清单](PART_LIST.md)和交接文字也保留来源。若最新分工不带目标，后续回查仍会验证经过的各个版本。旧分工原文不可通过改签或删除字段来适配旧程序。

#### 复现、升级与回退

不增加外部推理、索引服务、依赖或数据库表。生产页面、API 和工作进程要使用兼容版本。在隔离副本上以旧版分工试算，核对既有记录与同工件选择，再验证新版本出件。备份 PG 和对象版本时保留同一时间范围。在途任务、已交付内容和新决定应另行保全。旧服务无法理解新引用，回退时使用可恢复的配套快照。

离线复核已提交的合成资料。使用启用断言的开发环境，先确认源文件完整。

```powershell
python -m scripts.check_precedent
python -m pytest -q tests/test_precedent_evidence.py
npm.cmd --prefix web test
```

重新采集使用 Windows 本机隔离 PG、启用对象版本的临时 MinIO、Solidcraft CLI、构建好的生产网页、Chromium 和 Linux 容器。旧镜像基线 80c87c3。按下列次序从仓库根目录执行，每一步成功后继续。目录已存在时选择新的目录，保留原有试验资料。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$run='.runtime/precedent-new'
if (Test-Path -LiteralPath $run) { throw 'Choose a new run directory' }
python -m pytest -q tests/test_precedent.py
python -m scripts.precedent_cases "$run/service"
python -m scripts.profile_precedent "$run/cpu" --cpu
python -m scripts.profile_precedent "$run/gl"
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_PRECEDENT_PREVIOUS_IMAGE='cad-design-workbench:v048'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_precedent_handover
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the transfer' }
Copy-Item -LiteralPath "$run/linux/precedent" -Destination "$run/transfer" -Recurse
python -m scripts.check_precedent $run
```

[服务采集](../scripts/precedent_cases.py)与[浏览器试验](../scripts/profile_precedent.py)分别从空白测试环境运行。平台用例内部跨进程共享隔离存储。未配置旧镜像只能做同版读写，不能满足旧版接手的离线证据要求。[核验器](../scripts/check_precedent.py)按每次运行的记录判断父版、工位、实际工装和清单是否一致，不跨独立样本复制库内标识。

### V0.48　按定位余量反求止挡

[操作](POSITION_GOAL.md) · [取舍与公式](decisions/ADR-0044.md) · [实测](evidence/EV-0085.md) · [解释和求解](../server/position_goal.py) · [两项复核与采用](../server/duty_change.py) · [实体校验](../server/workpiece_change.py) · [界面](../web/src/PositionGoal.tsx) · [浏览器核对](../web/src/dutyChangeStudy.ts)

#### 接口和状态

沿用二进制 STEP、`Content-Type: application/octet-stream` 和 `X-Cad-Placement`。请求头为 ASCII 转义的 JSON，文件不嵌入请求头。支持两项独立、原设计仍有效的测量职责。必须先有一次带文件、未选段的复核，从响应取得方向、识别依据和可选外圆键。委托的输入可以更早，不会在对象还未绑定时产生求解或采用指令。

| 阶段 | 合同增量 |
| --- | --- |
| `POST /api/practice/duties/review` | 原有 `base`、`size`、`sha256`、`selection` 不变。有目标时加 `goal`，仅有原文 `text` 和所选新外圆键 `target`。该键必须在 `selection.targets` 内，顺序沿用原分工。不存在由调用方指定最优值的参数 |
| 复核结果 | `report.query` 原样携带有效请求。新增的 `report.objective` 记录所属工位、保护项、目标位置和端面、下限、窗口约束名、缩减区间、设计网格上下限、最大可留、建议值、状态及最坏测线。有效候选放在该项 `byGoal`。原 `check`、`near` 保留用于对照。视口取对应的 `goalStudy` 与 `goalStop`，显示数据不参与授权 |
| `POST /api/practice/duties/adopt` | 原文件、同一份 query、复核指纹 expected、操作 UUID、换件理由和有序两项 actions。选择动作分别是指定项 `goal` 和另一项 `keep`。变更硬点需对应原规则版本、旧值、新值、变更理由。改口、修改目标或换段后丢弃旧确认。端点重算原位与候选，检查记录版本后才续版 |
| 重新打开与交付 | 新分工 `change.command` 和 `change.review` 保留委托原文和结论，所选工位换件回执包含求解条件 `criterion`。换件分工的工装改动清单携带 `instruction` 和 `objective`，交接 ZIP 的 JSON 与文字同时保留。单独打开工位时以分工版次追溯本次全部职责 |

`ready` 只表示方案通过本版限定的复核，可以交由工程师核准。`protected` 表示保持项原位复算未通过。`blocked` 表示没有原始窗口。`insufficient` 表示没有达到下限的可用位置。`geometry` 表示具体候选的后续检查未通过。除 ready 外不得采用，返回中的几何上限或数字候选只能用于解释。语意或格式问题通常返回 422，目标关系、已签结论、硬点或版本冲突返回 409。读取期间对象存储不可用时保留原版，恢复后重新核对。网络中断若需确认原操作是否成功，按同一操作编号和完整参数重试。

#### 兼容性与恢复

没有新依赖、数据库迁移或新存储服务。保持未带目标的旧数据格式、指纹路径与手动复核。当前网页、API、出件进程和校验器配套升级。旧服务不能解释 `goal` 动作。先在副本用旧版分工核实无目标复核，保全升级前 PG 与所有对象版本及在途任务的配套备份。若要回退，另外保全新增版本和交付，再恢复兼容的数据与程序。禁止在业务数据上删除新字段或重签记录。

#### 离线复核与重新采集

使用已装开发依赖的独立环境，先在仓库根目录复核已提交的合成数据。离线读取不要求在线 CAD 服务。完整性校验以正常 Python 模式运行，不能使用忽略断言的优化模式。

```powershell
python -m scripts.check_position_goal
python -m pytest -q tests/test_position_evidence.py
npm.cmd --prefix web test
```

重新采集需要生产网页、Solidcraft CLI、本机测试浏览器、Docker Desktop、隔离 PG 与启用版本控制的临时 MinIO。按本文的 Windows 环境准备好旧版 1022bc2 与当前版 Linux 镜像。使用同一全新目录，以下各步成功后再运行下一步。没有旧镜像只能验证同版流转，完整验收需要旧版。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$run='.runtime/position-new'
if (Test-Path -LiteralPath $run) { throw 'Choose a new run directory' }
python -m pytest -q tests/test_position_goal.py
python -m scripts.goal_cases "$run/service"
python -m scripts.profile_position "$run/cpu" --cpu
python -m scripts.profile_position "$run/gl"
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_GOAL_PREVIOUS_IMAGE='cad-design-workbench:v047'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_position_handover
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the transfer' }
Copy-Item -LiteralPath "$run/linux/objective" -Destination "$run/transfer" -Recurse
python -m scripts.check_position_goal $run
```

运行[采集器](../scripts/goal_cases.py)、[界面旅程](../scripts/profile_position.py)与[跨端用例](../tests/test_linux.py)时，各自创建隔离数据。跨端用例内部共用一份临时数据，核实旧版创建、Windows 试算、新版 Linux 采用与出件、Windows 回读、Linux 重启。独立核验先读 STEP 轮廓并枚举误差极限和外伸，再按每次采集内部的版本、实体和清单逐一对照。不同次运行间操作 UUID、对象版本和耗时不同，不能以文件整体散列跨批次判等。

以下小节保留已有清单和历史路径的技术说明。当前镜像命令对应本版，旧版定量复现请切回对应提交。

### V0.47　逐项核对和复用几何

[操作路径](PART_PROGRESS.md) · [设计依据](decisions/ADR-0043.md) · [原始观察与限制](evidence/EV-0084.md) · [计算与快照](../server/part_list.py) · [短时存储](../server/part_memo.py) · [事件](../server/part_stream.py) · [浏览器校验](../web/src/partStudy.ts) · [交互](../web/src/PartList.tsx)

#### 运行条件与升级

沿用 V0.46 的进程、数据库、对象版本控制和依赖。服务与网页成套更新，无新增迁移。升级前保留可恢复的 PG 和对象存储一致副本，核实在途出件，先在副本验证。回退时保全新增数据和已下载的清单，再恢复配套版本。复查的短时计算留在进程中，无恢复步骤。内核或服务更新后要重启进程。

新网页需要支持 Fetch 响应流、TextDecoder、AbortController 与 Web Crypto 的浏览器。保留原预览、同步核对和下载三个入口。就绪版增加出件回执摘要 `packageSeal`，供快照和最终指纹区分相同内容的不同绑定。升级后按旧已出件回执下载可能返回 409，重新核对后按本次指纹下载。旧 ZIP 可按原格式离线读。新旧服务不得在一个请求序列中交替使用。

#### POST /api/practice/parts/progress

沿用 JSON 与 `X-Cad-Intent: local-workbench`，请求含 `kind`、`base` 和必填严格布尔 `fresh`。下例在已配置意图头的 httpx 客户端上使用刚读取的工位版本，供开发调试。生产页面还执行逐字段、长度和结束状态校验。

```python
import json

q = {"kind": "records", "base": edition["ref"], "fresh": False}
with web.stream("POST", "/api/practice/parts/progress", json=q, timeout=180) as res:
    res.raise_for_status()
    assert res.headers["content-type"].split(";")[0] == "application/x-ndjson"
    for line in res.iter_lines():
        event = json.loads(line)
        print(event["type"], event.get("when"), event.get("mode"))
```

| 事件 | 消费规则 |
| --- | --- |
| start | 第一条，含 fresh 和预览 proof。核验来源和所选版后，按 stations 的顺序列出已存在的 before、after。只有初版或暂缓时不伪造另一侧 |
| side | 对应下一条预定的 index、when 和 ref。computed 为本次重算，retained 为本次已核实输入并复用计算，incomplete 为未就绪、受阻或校验缺口。核对 state、evidence 和三行 lines，更新这一项 |
| done | 仅在所有侧都返回且末次快照吻合后给出 proof。浏览器核验过程累计的所有字段与终帧一致。checked 可以为真而 complete 为假，此时只可导出待补清单 |
| error | 中途快照或任务冲突为 changed，服务异常为 unavailable。整轮作废，重新发起。单侧缺件属正常 side 事件 |

UTF-8，每条以换行结尾，服务器规范编码排序键。响应禁 HTTP 缓存，并要求不缓冲转发。反向代理也需支持流式转发，避免响应合并和过小的空闲超时。浏览器对总量设 2 MiB 上限，按增量解码。截断、乱序、混入其他版本、多终帧、结束后有多余消息、读取失败都不能导出。服务发出首条前仍按 HTTP 状态处理 403、409 和 422 等错误。发出后 HTTP 200 只能说明请求开始。

关闭、停止及组件卸载会中止连接。服务在进入下个步骤和结束复查前检查断开。无后台清单续跑、跨进程进度恢复或原生调用硬中断。浏览器切换模型只改变观察对象。核对就绪版时，每次都按封存记录重新读对象，不能因前次成功跳过存储检查。短时存储的容量、失效和并发取舍见 ADR-0043。更改几何判定、模板或内核时需检查身份覆盖和版本标识。

#### 离线复核和负例

以下命令从仓库根目录执行。准备好锁定依赖，启用 Python 断言。前两条用已有的合成证据，无需运行服务、PG 或 MinIO。前端测试也重放已采集的事件。逐条检查退出结果。

```powershell
python -m scripts.check_part_progress
python -m pytest -q tests/test_part_timing.py
npm.cmd --prefix web test
```

核验器读取 before、after、service、cpu、gl、transfer，复核调用次数、单次缺项、三个时间样本、交付包、清单内容和九组事件。它复用 [V0.46 独立几何校验](../scripts/check_parts.py)，不依赖在线清单服务的判定。输出可与 [independent.json](evidence/data/v047/independent.json) 对照。

#### 在独立环境重新采集

先按本文准备临时 PG、启用版本控制的 MinIO、Solidcraft CLI 和生产网页。CPU 和 WebGL 使用同一前端。关闭在线推理，逐条运行，任一步失败时保留对应目录。基线和新版要在同一机型、相同依赖和可比负载下使用相同的 [bench_parts.py](../scripts/bench_parts.py)。

1. 从提交 `4c2af08` 准备独立的 V0.46 源码目录，在该目录的 scripts 中仅加上本版 bench_parts.py。使用配套环境与 CLI，先执行 `python -m scripts.bench_parts <本轮绝对路径>/before`。下方选定的本轮目录应当全新，before 由这个命令创建。已有归档可直接做离线复核，无需改动任何原目录。
2. 切回 V0.47 仓库，配置同一次采集的路径。先单独计时，避免同时跑其他重型用例。再跑浏览器、服务与平台验证。没有 V0.46 镜像只可验证同版接手，不能通过完整离线复核。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$run='.runtime/part-progress-new'
if (!(Test-Path -LiteralPath "$run/before/stem.json")) { throw 'Missing baseline' }
python -m scripts.bench_parts "$run/after"
python -m scripts.parts_cases "$run/service"
python -m scripts.profile_parts "$run/cpu" --cpu
python -m scripts.profile_parts "$run/gl"
python -m pytest -q tests/test_part_progress.py
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_PROGRESS_PREVIOUS_IMAGE='cad-design-workbench:v046'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_progress_handover
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the transfer' }
Copy-Item -LiteralPath "$run/linux/progress" -Destination "$run/transfer" -Recurse
python -m scripts.check_part_progress $run
```

测试环境自动使用隔离数据。服务、浏览器和跨平台采集为独立运行。比较输入时对照原件摘要、研究指纹及完整几何证据，单次生成的库内标识和对象版本不在跨环境直接比较范围内。核对同一次试验中的重复回执时必须逐字段相同。时长用于观察分布，未用硬编码时间门槛判断成败。

#### 外来件等待时间

原有外来件页面在 CPU 方式检查袖套与轴的接触时，保留 Playwright 原断言。另用以下命令把同一输入分成点击、请求、服务、隔离进程和页面出现文字的时段。多次采集时换用新目录，记录当时重型回归是否在运行。

```powershell
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS="$run/incoming"
python -m pytest -q tests/test_support_browser.py::test_incoming_journey
python -m scripts.profile_incoming "$run/contact" --cpu
```

诊断脚本读同一合成 STEP，重复三次。在专用测试进程内计时原有服务调用，不替换实际计算。页面通过 MutationObserver 观察首次出现「存在接触」。诊断采集独立于回归的时间限制，记录 DOM 信号，不代表最终像素呈现。

以下 V0.46 小节继续说明三个兼容入口和原有文件格式。以本节的重新读取、复用和失效语义为准。

### V0.46　按已保存的版本核对工装改动

[工程师操作](PART_LIST.md) · [ADR-0042](decisions/ADR-0042.md) · [验收结果](evidence/EV-0083.md) · [范围和状态](../server/part_list.py) · [核验证据](../server/part_files.py) · [离线包](../server/part_sheet.py) · [工作台](../web/src/PartList.tsx) · [浏览器校验](../web/src/partStudy.ts)

#### 运行与升级

沿用已有单用户工作台、PG 和启用版本控制的对象存储。无迁移、无新依赖和新的常驻进程。读取旧版时，需要原工件对象、版本信息、对应模型的依赖和可兼容的内核。先保存配套服务、网页以及 PG 和对象的一致备份。停止新增写入并核实在途出件，替换服务和页面，在副本确认读取、取回和交接。回退时保全新资料，按原有程序版本与存储恢复。清单可重新计算，下载文件需由交接人留存。数据库没有新增清单副本。

#### 三个请求

使用 JSON 和工作台的 `X-Cad-Intent: local-workbench` 头。POST 入口位于 `/api/practice/parts`。传入已保存的具体引用，不接收客户端拼接的前后件、模型、路径、场景、目标或版本范围。

| 路径 | 载荷 | 结果 |
| --- | --- | --- |
| `/api/practice/parts` | `kind` 为 duties 或 records，`base` 含该版 id 和 seal | 读取设计和当前任务状态。checked 与 complete 均为 false，已生成文件显示 pending |
| `/api/practice/parts/check` | 同上 | 仅对 ready 且可核验的侧读取文件。返回 report 与 fingerprint。checked 为 true，全部前后版均已核验才 complete |
| `/api/practice/parts/download` | 同上，加 `expected` 为上一次 check 的 fingerprint | 重新检查。匹配则返回 application/zip，携带 X-Cad-Parts 和 X-Cad-Sha256。名称含所选 id 前 8 字符与 checked 或 partial |

示例用工作台已读到的一条具体工位引用。下载示例只检查响应，写盘前还需按上表核对附件名和长度。以下 Python 在已有 `web` 客户端具备工作台请求头、`edition` 来自该连接时执行。

```python
from hashlib import sha256

url = "/api/practice/parts"
q = {"kind": "records", "base": edition["ref"]}
preview = web.post(url, json=q).raise_for_status().json()
proof = web.post(url + "/check", json=q).raise_for_status().json()
key = proof["fingerprint"]
response = web.post(url + "/download", json={**q, "expected": key}).raise_for_status()
assert response.headers["X-Cad-Parts"] == key
assert sha256(response.content).hexdigest() == response.headers["X-Cad-Sha256"]
```

- report 的 format 为 `cad-design/M12-parts-1`，unit 为 mm。query 保持原引用。previous 是直接来源版或空，latest 表示当时的最新版本。fingerprint 为按键排序、紧凑 UTF-8 JSON 的 SHA-256。它绑定整份报告，包含任务状态，不能用作永久物料号。
- stations 含每项的 owner、target、decision、amendment、before、after 和 lines。换件关联两项，单工位一项。每侧含具体引用、系列、工件摘要、登记版本、位置、工装规格、硬点、依据、未决问题、当前任务及文件证据。引用缺失和存在但未出件不同。多次暂缓允许两侧都空。
- lines 固定为 jaw、screw、fence，quantity 为 1、2、0，单位为件。plan 为 keep、adjust、move、initial、independent、defer 或 blocked。result 表达文件核验后的 same、changed、moved、review 或 unknown、initial、independent、defer、blocked。两侧证据齐全时 same 对象分列 step、document、value、poses。逐项判断以 [ADR-0042](decisions/ADR-0042.md) 为准。
- evidence 只有 verified 才存在，含父研究摘要、实体和原生文档摘要、控制参数、体积、局部包围盒、绕 Z 角度及总装平移、简化螺纹与邻近工具条件。网页截断的摘要用于辨认。完整值在 JSON 内。读取 `.sc` 只查唯一 `document.json` 的一个用户参数和度量单位，文档上限 2 MiB，不自动执行任何转交的原生文件。
- failed、cancelled、队列和各运行阶段沿用后台语义。missing 表示还没有任务。source 表示无法复核原件或已存研究，receipt 表示交付凭据异常，unavailable 表示无法读取对象，invalid 表示大小、摘要、包、几何或研究校验失败。可定位到单侧的缺口保留另一侧证据。blocked 仍需处理设计问题。
- 缺意图头返回 403。请求不合法返回 422。不存在的引用、分工无换件依据、关联被换、快照变化或过期下载返回 409。按需处理 503 等服务异常。清单不排队、不上传、不自动重试出件。页面从现有工位接口按版重建视图，旧请求中止后忽略迟到结果。查看任务的即时进度与核对观察时点分开，按版补齐后需手动重新核对。
- `parts.json` 保存完整回执，`change-list.txt` 是带 BOM 的 UTF-8，`sha256.txt` 登记这两份内容。导出不含 STEP、原生文件或存储地址。浏览器验证类型、状态、回执、附件名、长度上限 2 MiB 和 ZIP 摘要。跨平台比较三个条目的实际内容。

#### 重放与重新采集

按下文准备依赖。先独立重放仓库合成资料。这一步不要求启动业务服务。浏览器回归需先构建生产网页并准备隔离测试环境。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_parts
python -m pytest -q tests/test_parts_evidence.py tests/test_parts.py
npm.cmd --prefix web test
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_parts_browser.py
```

全量重采集需 Windows、Playwright、Docker Desktop、主机与容器都能访问的临时 PG 及版本化对象存储、v045 和 v059 服务镜像。用已激活的开发环境从仓库根目录执行。逐步检查返回值，先后运行，保持每次目录独立。

```powershell
$run='.runtime/part-list-new'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh directory' }
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.parts_cases "$run/service"
python -m scripts.profile_parts "$run/cpu" --cpu
python -m scripts.profile_parts "$run/gl"
python -m scripts.time_parts "$run/time"
$env:CAD_PARTS_PREVIOUS_IMAGE='cad-design-workbench:v045'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_LINUX_TEST='1'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_parts_handover
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the test output' }
Copy-Item -LiteralPath "$run/linux/parts" -Destination "$run/transfer" -Recurse
python -m scripts.check_parts $run
```

省略 CAD_PARTS_PREVIOUS_IMAGE 仅测试同版接力。完整核查要求原版确实由旧版 Linux 生成。时间、操作号、交付凭据随本轮试验变化，独立核验器读取本次实际文件，并重新检查合成 C、D、E、包内 STEP、安装位置和文档。核验器使用 Python 断言，在启用断言的环境下运行。计时脚本仅记录调用，真实执行隔离的四包出件、预览、两次核对和一次下载。

### V0.45　同一次换件检查两项已投用的工位

[操作与数值示例](DUTY_CHANGE.md) · [ADR-0041](decisions/ADR-0041.md) · [实测与失败记录](evidence/EV-0082.md) · [换件计算](../server/duty_change.py) · [事务与分工](../server/duty_records.py) · [浏览器校验](../web/src/dutyChangeStudy.ts)

#### 运行与数据

- 入口沿用 `/?practice=1&records=&duties=`。打开已有分工后进入「复核两项换件」。无独显时可用 `/?practice=1&records=&cpu&duties=`。CPU 视口、三维投影选择和文字编号选择共用服务器的精确几何判定。没有新后台进程、外部推理或收费调用。
- 一次 POST 对应一个输入文件，两阶段复核和保存各需重新发送同一份原文。浏览器保留本次文件至放弃或重选，提交时按原文件摘要再核对。单个请求中复用新旧轴的识别结果。服务从已存版本读取原始对象，用单工位计算逐项复核。不跨请求信任已有试算。
- 使用现有 PostgreSQL 表与启用版本的 S3 兼容存储。新增字段在快照中，未更改 SQL 模式。旧版无 change 字段，既有分工表单的 picks.installations 为缺省时不写入。新快照含换件依据、工具和任务标识，不在代理、队列和日志中转存原文或请求头。授权范围仍是受控本地工作台。
- 安装前停写并核实在途出件，备份同一时点 PG、引用的对象版本及旧程序。一起切换服务和网页。先在隔离副本读取旧分工与硬点，再做换件。旧程序不了解新快照和试算起点。需要回退时先保全新数据，停止写入，在副本恢复配套旧程序、库与对象，核对旧版本后再切换。

#### 两阶段复核与确认

请求在 `/api/practice/duties` 下。POST 要求 `X-Cad-Intent: local-workbench`、`application/octet-stream` 和已知长度的 STEP 原文（1 至 2097152 字节）。`X-Cad-Placement` 为紧凑 ASCII JSON，中文用 Unicode 转义。review 限 4096 字符，adopt 限 6144。单位为 mm。引用为具体版 id 与 seal，目标键属于对应来件。

| 接口 | 所需输入 | 响应与验证 |
| --- | --- | --- |
| POST `/review` 初次 | base 为当前分工，sha256 与 size 绑定新件，selection 为 null | 复查原分工与关联工位。返回新旧件、轴向与总装依据、每项原段、定位端、可选外圆与轴向重叠长度。未指定对应时不得保存 |
| POST `/review` 指定 | 其余相同。selection 包括新版 axis、basis 和按职责顺序的两个 targets | report 和 fingerprint 是确认依据。另返用于观察的场景、原件和工件。slots 分别包括旧引用、对应段、按原位的 check、可选的 near、worst 和独立设计 independent。未落实项没有原位报告 |
| POST `/adopt` | operation 为新 UUID，query 为第二次请求，expected 为整单复核摘要，reason 为 1 至 156 字单行依据，actions 恰好两项 | 返回 board 和 replayed。每项重算。新分工为原系列后继，引用各自实际采用的工位。两项确认同一原版发生竞争时，过期一方不会生成部分新版 |

每个 action 均有 prior（原工位引用或 null）、target、end、decision、reach、amendment。字段为空时明确传 null。reach 为 4 至 20 的数值或暂缓时的 null，必须等于选项报告里的原值，不由客户端另算。决策有以下约束。

| decision | 要求 | 写入方式 |
| --- | --- | --- |
| keep | 原位通过 | 原工位追加新件依据，保留硬点 |
| nearest | 重建可行且最接近原挡的方案与余量方案有别 | 使用近端报告续版 |
| margin | 重建可行 | 采用余量方案续版 |
| new | 已分配、确有独立可行设计、原工位无项目硬点 | 新工位第一版。原工位不变 |
| defer | 两项仍须对应到有效段。不得携带外伸或变更核准 | 新分工该项的 owner 和关联为空，原工位保留。最多暂缓一项 |

硬点变动时 amendment 放入规则的 updated 标识 rule、before、after 和 1 至 180 字单行 reason，其他情况传 null。每项还会核对旧工位的通道、预算、工具、原目标与端面、固定与父研究。原分工有显式指定时，暂缓只将新版留待落实。原先的分配可从该版换件复核及前版查看。

普通 `/plan` 与 `/save` 仍可按既有方式使用。新版分工继续编辑时保留 picks.installations 两组 side、reach、initialY。initialY 在 −8 至 8 之间，表示该工位的试算起点。沿用或调整复现原中点，独立新建或未落实按初始布置计算。继续引用工位须通过实际计算和匹配检查。改号时按新目标重建短句并核对顺序、职责、路线与委托限制。

#### 提交异常与恢复

1. 请求体大小、标识、目标和重复选择出错，按服务提示修正。写入意图不符为 403。格式错误或缺少所需任务为 422。依据、硬点、状态不符或操作号已用于另一请求为 409。依赖的原始对象不可用会阻断复核，实测为 503。
2. 在写前完成几何重算与对象版本准备。PG 短事务取得与普通分工相同的建议锁 (44129, 1)，对相关工位复查当前版并加锁。分工和新工位共享一次提交。数据库回滚后可能遗留未引用的对象版本。保留供后续审计，禁止凭空列表或一次失败推断可以删除。
3. 保存响应丢失时，用完全相同的操作号、请求和原文件重试。已有相同结果时返回原分工并标记 replayed。修改参数或改用新文件要重新复核。浏览器刷新丢失未保存试算，先从记录确认是否已落库。最新版有变化时重新核准，不自动覆盖。
4. 从本次各条工位引用分别提交出件，按原工位系列、版次、摘要与出件任务核对结果。交付资格、生成进度和实物复用分别记录。旧版仍可从历史入口取回已有包。没有自动下发、实物审批或自动清理。

#### 复验与重采集

已存证据可以离线核验。改参脚本只处理仓库中两份固定摘要的合成接手包，使用本机 SolidCraft CLI。服务测试用隔离环境。先按下文安装依赖。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_duty_change
python -m scripts.rebuild_duty_change
python -m pytest -q tests/test_duty_change_evidence.py tests/test_duty_change.py
npm.cmd --prefix web test
```

重采集需 Windows、Docker Desktop、Playwright、可供主机和容器共同访问的临时 PG 与版本化存储、独立的 v044 和 v059 服务镜像。提前按本文完成网页构建。逐步确认成功后再运行下一条。命令从仓库根目录运行，在新的测试目录写入合成证据。

```powershell
$run='.runtime/changed-stops-new'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh directory' }
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.duty_change_cases "$run/service"
python -m scripts.profile_duty_change "$run/cpu" --cpu
python -m scripts.profile_duty_change "$run/gl"
$env:CAD_CHANGE_PREVIOUS_IMAGE='cad-design-workbench:v044'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_LINUX_TEST='1'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_two_stop_change
if ($LASTEXITCODE -or (Test-Path -LiteralPath "$run/transfer")) { throw 'Check the test output' }
Copy-Item -LiteralPath "$run/linux/change" -Destination "$run/transfer" -Recurse
python -m scripts.check_duty_change $run
```

省略 CAD_CHANGE_PREVIOUS_IMAGE 只验证同版交接。完整核对要求实际 V0.44 起点。新运行的时间、操作号、缓存和档案散列都会变化。核对计算、原件、责任、版本、实物几何与文件关联。不可为了让改参程序执行外部文件而替换可信包摘要。

### V0.44　同一来件的两项测量职责

[工程师操作](DUTIES.md) · [分工和版本决定](decisions/ADR-0040.md) · [实测](evidence/EV-0081.md) · [试算](../server/duty_plan.py) · [保存](../server/duty_records.py) · [网页核对](../web/src/dutyStudy.ts)

#### 运行与升级

- 使用相同的工作台依赖和启动方式。未新增在线推理、共享账号或常驻计算器。受限中文解释与单工位研究均在工程服务运行。新建入口为 `/?practice=1&records=&duties=`，已存分工在 duties 后指定该版操作 UUID。保留 cpu 查询参数可复核降级视口。
- 升级前停止新提交，核查在途出件，保留同一时点的 PG 及所有引用的对象版本和配套旧程序。升级应用时同时升级静态资源。首次启动需允许服务建表及索引。只新增 cad_duty_plans 和 cad_duty_date。既有工位不需要补写分工。先读已知旧版，确认记录和约束，再在隔离副本复现下述接手路径。
- 每一版分工保存两项计算、文字与选面、版本和关联。新工位沿用既有原件保存与固定研究格式。分工不单独复制 STEP，允许从任一已关联工位取得相同原始字节。当前从第一个有引用的工位取回。读取失败时先恢复该版指定对象，不临时切换来源或用同名文件替代。
- 保存期间的事务级建议锁为 (44129, 1)。需要 PG 外键、唯一约束和正常的锁语义。两个工位与分工的数据库提交可以一同回滚。原件入库先于最终检查，未引用对象可能留在版本化存储。不要根据空列表手工删除原件。回退前停写并单独保全新增记录和对象。旧服务无法显示分工。用对应的整套备份恢复到隔离环境并核对后再切换。
- 保持与已有工位入口相同的私有部署边界。不要将 STEP 请求体、X-Cad-Placement 或分工响应记入反向代理日志。内含工程任务和依据。浏览器中的工位地址只提取 records 标识，读取仍在同一工作台。页面没有跨组织授权。

#### HTTP 合约

根路径 `/api/practice/duties`，写请求沿用 `X-Cad-Intent: local-workbench`。引用均为完整 id 和 seal。plan、save 发送 `application/octet-stream`，正文为一份未压缩的 STEP，Content-Length 必须为 1 至 2097152。X-Cad-Placement 为紧凑 ASCII JSON，中文用 JSON Unicode 转义。plan 限 4096 字符，save 限 6144。源文件名不参与校验。

| 操作 | 输入 | 返回 |
| --- | --- | --- |
| POST `/plan` | query 包含原始 sha256、size、brief 和 picks。brief 最多 144 字。picks 可为 null，否则含 basis、两个可空目标键 targets 及共同 side | report、fingerprint、workpiece、data、result 及与两项同序的 scenes。report 格式 cad-design/M12-duties-1，含 query、intent、tasks、advice。试算不写分工、原件或工位 |
| POST `/save` | operation、base、query、expected、axis、basis、title、reason、decision、duties。expected 是提案指纹。首版 base 为 null，续版引用所选版本。单行标题 1 至 40 字，依据 1 至 156 字 | board 及 replayed。服务从 STEP 重算并验证选择。相同操作号和相同表单重试可获得原分工 |
| GET 根路径 | 可带 before，取上一页末行的 id | items 与 more，按时间及 id 倒序，每页 30 条，包含历史版。损坏摘要仅显示 unavailable 和对应 id |
| GET `/{identity}` | 分工版本 UUID | ref、series、revision、created、title、source、decision、targets、owners、form、proof、links、stations、latest。每个已选工位有 item 和其系列当前 latest |
| POST `/source` | JSON 分工引用 | application/step。核对原件版本及所选工位。编辑时仍需两项复算，原件摘要变化不能直接沿用 |

duties 固定两项，依序含 target、end、owner 和 link。前两项是完整几何键。owner 只收 A、B 或 null。安排新工位时 link 为 null，沿用时指定准确工位版本。至少落实一个，未落实的一项不能挂工位。decision 根据分配分别为 split、relocate 或 partial。无明确分工时 A/B 为建议。intent 中显式的工位必须保持。先后由 ordered 单独表示。

advice.route 为 choose 时补目标，blocked 时查单项问题，incompatible 表示一次装夹与固定测线冲突，datum 表示换位时定位端不同。只有 split 或 relocate 允许进入分配确认。ends 按左、右端列出两区间、可用性、该端是否获准、交集、间隔及所选位移，单位 mm。可用性与委托许可分开。详见 [ADR-0040](decisions/ADR-0040.md)。

表单、语言、目标重复等返回 422，用户意图头不符返回 403，上传超限或无长度返回 413，不支持的正文格式返回 415。原件、依据、引用、版本或决策冲突返回 409，原件存储不可用或损坏可返回 503。连接中断时先核对已有分工或原样重放，不随意换操作号。若 409 涉及基版或工位已有后续版，重新读取后要求再次确认。分工详情展示的匹配数不能代替出件状态。出件、取消、重试与下载使用下节的工位版接口。

#### 复算与重新采集

在本地虚拟环境和仓库根目录运行。第一组读取已保存的证据。改参程序只打开已核对摘要的两个合成跨平台包，需要本机 SolidCraft CLI。其余自动化集成测试须提供独立临时 PG、版本化存储，网页需完成构建和 Playwright 安装。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_duties
python -m scripts.rebuild_duty_transfer
python -m pytest -q tests/test_duty_evidence.py tests/test_duties.py
npm.cmd --prefix web test
```

重采集需 Windows 和可访问同一隔离测试环境的 v043、v059 两个 Linux 镜像。每条命令成功后再继续。以下脚本用合成件，写入全新输出目录，避免覆盖保留的观测。

```powershell
$run='.runtime/duties-new'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh directory' }
python -m scripts.duty_cases "$run/service"
python -m scripts.profile_duties "$run/gl"
python -m scripts.profile_duties "$run/cpu" --cpu
python -m scripts.profile_duty_revision "$run/revision" --cpu
python -m scripts.probe_duty_reuse "$run/reuse"
$env:CAD_DUTY_PREVIOUS_IMAGE='cad-design-workbench:v043'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_LINUX_TEST='1'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_duty_handover
if ($LASTEXITCODE -or (Test-Path "$run/transfer")) { throw 'Check the test output' }
Copy-Item -LiteralPath "$run/linux/duties" -Destination "$run/transfer" -Recurse
python -m scripts.check_duties $run
```

未指定 CAD_DUTY_PREVIOUS_IMAGE 时仅验证同版接手。完整审查要求确实从 V0.43 过来。新采集会出现新的 UUID、时间、缓存和包摘要，对照关联关系与几何。不要解除改参脚本的包摘要限制去执行来自外部的文件。V0.44 换件探针调用单工位的核对接口，V0.45 已将两项原位判定集成到分工页。

### V0.43　异步提交与按版下载

[工位操作](BACKGROUND_EXPORT.md) · [并发与存储决策](decisions/ADR-0039.md) · [工程实测](evidence/EV-0080.md) · [接口处理](../server/retainer_exports.py) · [执行器](../server/retainer_worker.py) · [数据定义](../server/schema.sql) · [工作台](../web/src/ExportPanel.tsx)

#### 运行环境与恢复

用工作台本身启动队列，不需要另装调度服务。FastAPI 生命周期先执行已有的初始化，再启动每进程一个监督线程。使用当前 Python 解释器的 spawn 子进程，原生 CLI 需能从服务运行环境解析。自建 Python 启动脚本应按主模块约定保护入口，防止启动子进程时重复执行顶层逻辑。Windows 正常入口为 dev.py，Linux 为镜像默认的应用入口。

- PG 初始化增加 cad_retainer_exports 及索引，原有工位表不变。服务角色需要正常建表、索引、外键及建议锁权限。建议锁使用独立会话，勿通过不保留会话语义的事务池复用该连接。每个活跃队列实例另需一条持锁连接，读取工位时仍会使用短连接。
- 继续用原有版本化 S3 兼容存储，写入独立前缀 `cad-retainer/v1/{record}/{operation}/fixed.zip`，要求能写、读指定版本及查询版本控制。不要允许针对该前缀的自动过期策略破坏仍被引用的文件。系统不发出公共链接。
- 队列上限八项未终结任务，同一数据库一项后台几何计算。几何子进程启动前检查临时盘至少余 256 MiB。单次计算超时 360 秒。HTTP 提交不等子进程完成。服务关闭时未终结的任务保留，下次从头计算。同一尝试若已启动三次仍中断则标为失败。
- 下线前先停接新的后台出件，查看「出件记录」确认在途任务。备份 PG 与配套的原件和结果对象版本。升级应同时更新应用端和页面。旧服务没有后台队列，不能靠切回旧镜像恢复正在等待的结果。回退应使用对应数据库和对象备份，保留现有文件供复核。不要直接改表把失败项标为成功。
- 若长期停在同一阶段，核对应用是否仍在运行、原生 CLI 可用性、PG 会话和对象存储连通性。只按记录的具体任务查证。任务日志避免工程内容、签名链接、桶配置和凭据。若遇存储故障，先恢复配套版本，再验证原件和当前任务。手工清理孤立对象前需要完整引用盘点，本版未实现自动回收。

#### HTTP 合约

根路径 `/api/practice/exports`。POST 使用 JSON 和 `X-Cad-Intent: local-workbench`。API 均设置 no-store。引用 base 为工位记录已有的 id 和 seal。出件尝试的 id 与工位 id 分开。标题、摘要短标和版次只供识别。

| 操作 | 请求 | 结果 |
| --- | --- | --- |
| GET 根路径 | 可选 before，上一页末项的出件 id | items 和 more。每个工位版本只返回最近的尝试，按发起时间及 id 倒序，每页最多 30 个 |
| GET `/{recordId}` | 工位记录 UUID | 基版引用、series、revision、latest、source、design、land、datum、reach、unit、job。尚未发起时 job 为 null |
| POST 根路径 | base、operation、previous | 首次发起生成新 UUID，previous 显式传 null。失败或取消后用新 UUID，previous 传所选版本最近一次任务的 id。返回当前版本状态 |
| POST `/cancel` | base、id | 只取消指定尝试。已取消可重放，已完成或引用陈旧时冲突 |
| POST `/download` | base、id、sha256 | 仅就绪结果可下载。返回 application/zip，X-Cad-Export、X-Cad-Record、X-Cad-Seal、X-Cad-Sha256 分别绑定任务、记录、保存摘要和结果摘要 |

job 含 id、previous、attempt、runs、phase、failure、created、updated、file。只有 ready 时 file 含 size 与完整 sha256。阶段含义见[工程决策](decisions/ADR-0039.md)。任务状态按服务时钟保存带时区的时间，前端按浏览器当地时间呈现。客户端只轮询当前版本，不把列表里排在最前的任务当成本版结果。发起后可立即查到任一已经实际到达的阶段，客户端不应强制每个阶段都可见。

请求字段无效时返回 422，引用、动作或状态冲突返回 409，未带本地写意图返回 403，存储或凭据核对失败可返回 503。worker 失败保存在 job.failure。source 先查原件及设计，space 先查临时空间，storage、artifact 查结果存储，compute 核对建模和固定条件，timeout、interrupted 查运行时。网络断开后先查同一版本的状态。相同请求可按原操作号重发。若这次尝试已被后续命令取代，不自动追到下一次尝试执行旧命令。

#### 复现

先安装当前环境并构建网页。浏览器采集和服务用例需要合成文件、可用的本机 PG 测试容器、临时启用版本的对象存储和 CLI。严禁以业务库、桶替换测试夹具。离线验证只需已封存数据和几何依赖，原生件改参另需本机 CLI。二改脚本只打开已核对摘要的两个已知测试包。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_exports
python -m scripts.rebuild_export_transfer
python -m pytest -q tests/test_export_evidence.py tests/test_exports.py
npm.cmd --prefix web test
```

完整采集用同一个全新目录。准备 v042 与 v059 两个本地镜像。Linux 测试的临时存储须可从主机和容器共同访问。以下命令在仓库根目录的虚拟环境运行，每步成功后再进行下一步。

```powershell
$run='.runtime/export-new'
if (Test-Path -LiteralPath $run) { throw 'Use a fresh output directory' }
python -m scripts.export_cases "$run/service"
python -m scripts.profile_exports "$run/gl"
python -m scripts.profile_exports "$run/cpu" --cpu
$env:CAD_EXPORT_PREVIOUS_IMAGE='cad-design-workbench:v042'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_LINUX_TEST='1'
$env:CAD_SCREENSHOTS="$run/linux"
python -m pytest -q tests/test_linux.py::test_background_export_resume
if ($LASTEXITCODE -or (Test-Path "$run/transfer")) { throw 'Check the test output' }
Copy-Item -LiteralPath "$run/linux/exports" -Destination "$run/transfer" -Recurse
python -m scripts.check_exports $run
```

上述完整验收要求真实旧版和 Windows 客户端。未设置 CAD_EXPORT_PREVIOUS_IMAGE 时跨系统测试仍可演练同版恢复，但不会得到旧版升级证据。离线审查会检查服务及浏览器记录中第 5 版早于第 4 版出件完成的实际交叠。若机器上旧件完成太快，应保留本次时序，另行采集确有交叠的证据。不同运行的任务 UUID、压缩包字节、缓存内容和用时都可能不同，比较各自绑定关系与实际几何。

### V0.42　外伸范围、继承和显式变更

[工位操作](REACH_CONTROL.md) · [工程决策与坐标约定](decisions/ADR-0038.md) · [服务证据](evidence/EV-0079.md) · [条件与迁移](../server/reach_policy.py) · [存档](../server/retainer_records.py) · [换件计算](../server/workpiece_change.py) · [声明与比较](../web/src/ReachPanel.tsx) · [回执核对](../web/src/recordStudy.ts)

沿用原数据库和版本化对象引用，无新增表。前端和服务需一起更新。旧版本的读写程序不了解 control，不能用旧服务写入含新约束的库。升级前保留可配对的数据库与对象版本备份。本次从旧版读取后继续设计，未验证带新记录的原地降级。

#### 接口与调用顺序

下表为 POST，根路径 `/api/practice/records`，均要求 `X-Cad-Intent: local-workbench`。登记件命令与声明使用 JSON。本地文件沿用原始 STEP 正文和 ASCII JSON 请求头，详见下节。不要记录文件内容、输入依据和请求头。

| 相对路径 | 命令 | 用途 |
| --- | --- | --- |
| `/reach` | Declare | 基于已保存版补录、改变范围或明确解除硬点。追加同一几何版本 |
| `/compare`、`/files/compare` | Query、FileQuery | 显式选面后复核条件、原位、建议和影响，不写入 |
| `/adopt`、`/files/adopt` | Adopt、FileAdopt | 可沿用的硬点及无硬点冲突的普通采纳 |
| `/amend`、`/files/amend` | Amend、FileAmend | 仅用于换件确需调整生效硬点，并在新值上继续锁定 |

- Declare 传 operation、base、decision、previous、scope、side、reach、reason。operation 为本次新 UUID。base 为当前记录的 ref，含 id 和 seal。previous 必填，取当前 control.updated，没有时为 null。scope 取 trial、prefer、hard。原范围为 hard 时仅允许 release 并降低范围，其他情况用 declare。不能重复声明相同范围。side 取 left 或 right。reach 为当前外伸的 mm 数值。不得借声明另行传参。reason 为 1 至 180 字符的单行非空说明。
- 比较保留原 Query 和 FileQuery 字段。默认省略 strategy。需要比较最小改动时，不改轴向、选面和基版，加 `"strategy":"nearest"` 再提交。只有生效的 hard 或 prefer 可进入。默认报告没有额外的空策略字段，历史评估可重算。已可保持的方案不允许强行指定最近点。
- 生效时 report.control 描述原约束。report.impact.available 是可用外伸闭区间，nearest 为最接近旧值的格点。窗口未形成或没有格点时两者为 null。delta 为建议值减旧值，没有建议时为 null。requiresChange 仅在硬点冲突且形成可行重建提案时为真。仍需结合 outcome 判定，不能把 false 解读成允许保存。
- Amend 保留 operation、query、expected、title、reason、todo。query 使用最后一次明确确认的完整比较请求。expected 用该次响应的 fingerprint。decision 必须为 amend-reach。新增 amendment 对象，rule 为当前生效 control.updated，before 和 after 为原值及本次明确选择的建议值，reason 为独立变更依据。顶层 reason 仍说明测量职责。文件接口使用 `Content-Type: application/octet-stream`，正文为 1 字节至 2 MiB 的原始文件。X-Cad-Placement 头比较最多 4096 字符，采纳或变更最多 6144 字符。
- 写入响应为 record 和 replayed。先核对实际返回的操作标识、父版、装配、选面、来源及变化，成功才切换版本。操作结果不明时，可保持内容与操作标识原样重试。已存在后继、过期、动作错误或串用条件会冲突，错误字段可被校验层拒绝。不要自动重取最新头后覆盖提交。列表只给 scope，详情含 control。普通接续和另存不接受客户端指定 control。

#### 重现本次验证

使用本节开头所列隔离运行条件和已构建的本版 UI。以下在仓库根目录、已激活的虚拟环境中执行。复核已归档的合成包不需要在线模型。原生改参命令固定了两份已验证的输出摘要，不能对用户输入直接执行。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_reach
python -m scripts.rebuild_reach_transfer
npm.cmd --prefix web test
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS='.runtime/reach-new/rules'
python -m pytest -q tests/test_reach_policy.py tests/test_reach_evidence.py tests/test_reach_browser.py
```

全新采集使用单独的输出目录。首个命令产生 service 的两包和完整决策链。第二个脚本单独观察第 4 版导出与第 5 版变更交叠，记录请求时序，核对两版实际包，并在混用定位依据时检查拒绝。后两次浏览器操作各自建立新系列。测试用临时 PG、版本化对象存储和合成件，不要指向日常库或桶。下列两个镜像均须已构建并通过本机运行检查，两个版本通过同一组临时服务交接。未设置 CAD_PREVIOUS_IMAGE 时仅能验证同版往返。

```powershell
$run = '.runtime/reach-new/run'
if (Test-Path -LiteralPath $run) { throw 'Choose a new run directory' }
python -m scripts.reach_cases $run
python -m scripts.time_reach_export '.runtime/reach-new/overlap'
python -m scripts.profile_reach "$run/web"
python -m scripts.profile_reach "$run/cpu" --cpu
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v059'
$env:CAD_PREVIOUS_IMAGE='cad-design-workbench:v041'
$env:CAD_SCREENSHOTS='.runtime/reach-new/linux'
python -m pytest -q tests/test_linux.py::test_reach_cross_platform
if ($LASTEXITCODE -or (Test-Path "$run/transfer")) { throw 'Check the transfer run' }
Copy-Item -LiteralPath "$env:CAD_SCREENSHOTS/reach" -Destination "$run/transfer" -Recurse
python -m scripts.check_reach $run
```

只复算首组时加 `--service-only`。完整检查要同时有三个独立采集目录 web、cpu、transfer。使用仓库内 V0.41 原 STEP 和首版证据，按当前几何再认面、枚举 16001 个格点、复查不动位置及建议，核对六个固定件包。独立比较 UUID 关系及实际几何，不要求新旧运行生成相同 UUID 或缓存内容。测试输出目录不要与旧组复用。

### V0.41　工件与委托驱动的首版

[试用](STATION_START.md) · [技术决策](decisions/ADR-0037.md) · [证据](evidence/EV-0078.md) · [服务](../server/station_start.py) · [三维交互](../web/src/StationStart.tsx) · [请求类型](../web/src/startStudy.ts) · [响应一致性](../web/src/recordStudy.ts)

运行方式同下节本机来件。四个接口共用文件接收层，传输原始字节而非 JSON 文件内容。委托与控制条件包含工程信息，不得将请求头和正文写进日志。新建不接受已有版本号、样件名、文件路径或客户端报告。

| POST | X-Cad-Placement 的 ASCII JSON | 服务端结果 |
| --- | --- | --- |
| `/api/practice/records/files/plan` | Query，最多 4096 字符 | 首版报告、指纹、工件、居中和候选位置、显示模型。仅本次计算 |
| `/api/practice/records/files/create` | Accept，最多 6144 字符 | 复算成功后返回 record 和 replayed。独立系列第 1 版 |

Query 含 sha256、size、brief、locks。数值为 mm。初次读件用 locks = null。补充分段或条件时，locks 必须含 basis、target、side、drive、tool、reach。后五者允许 null，target 用具体圆柱面键。side 为 left 或 right，drive 为 separate 或 together。委托最多 160 字符。适用条件和数值范围见[手册](STATION_START.md)。下面把工程师操作标明为注释，不能将选择或采纳挪入自动回调。

```ts
const input = await readLocalPart(selectedFile, signal)
const query = inquiry(input, { ...initial, brief })
const view = await postPart<ProposalView>("plan", input, signal, query)
assertPlan(view, query)
// 用户核对工件、点选目标外圆、修改外伸等，controls 反映此时的实际输入。
const refined = inquiry(input, controls, view.report.basis)
const checked = await postPart<ProposalView>("plan", input, signal, refined)
assertPlan(checked, refined)
// 仅在 ready 且用户明确确认安装方向、两面和保存操作后进入。
const form = startCommand(checked, title, reason, todo)
const saved = await postPart<{record: Edition, replayed: boolean}>("create", input, signal, form)
assertCreated(saved.record, form, checked)
```

- `choose` 表示有多个同径候选尚未决定。保留居中模型，不能保存。`blocked` 表示计算有结论但存在冲突，显示原因与另一侧的结果。不得用另一端覆盖委托。`ready` 表示可送审。三者均为正常试算响应，未生成数据库记录。
- Accept 绑定 operation UUID、query、expected、decision = create、axis、confirm、title、reason、todo。confirm 含 basis、target、end。服务端重读相同字节，重算提案与固定件，核对选择。未知语句、条件冲突和不支持的工件返回 422，过期文件依据、面键不符、确认错位和同号异内容返回 409。其他传输与同源要求见下节。
- 若创建回执丢失，保留命令和原始文件，以同一个 operation 重试。保持快照中的 start、原件版本、操作请求摘要与已存工位一致。新建不需要数据库迁移。老服务不理解新版首版快照，降级前须另行验证读取与恢复。跨存储事务和硬点跨版继承限制见[决策](decisions/ADR-0037.md)。

#### 复现

在仓库根目录使用已安装的 CLI 和虚拟环境。先运行离线检查。涉及应用的用例需要临时 PostgreSQL、启用版本的隔离对象存储、已构建的 web/dist 和 Chromium。下方每次采集都用新目录，禁止指向业务实例。仅生成 6 个合成件可执行 `python -m scripts.station_cases .runtime/station-samples-new --samples-only`。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_station
python -m scripts.rebuild_station_transfer
python -m scripts.time_station_export .runtime/station-timing-new
npm.cmd --prefix web test
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS='.runtime/station-new/delay'
python -m pytest -q tests/test_station_start.py tests/test_station_evidence.py tests/test_station_axes.py tests/test_station_start_browser.py
python -m scripts.station_cases .runtime/station-new/run
python -m scripts.profile_station .runtime/station-new/run/gl
python -m scripts.profile_station .runtime/station-new/run/cpu --cpu
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v058'
$env:CAD_SCREENSHOTS='.runtime/station-new/linux'
python -m pytest -q tests/test_linux.py
```

镜像和主机须能连接同一套本次演练的隔离服务。上述完整采集成功后可将本次首版专用目录整理到新的 run 下复算。不要将上一版的 transfer 子目录与本次 from-file 混用。仅在目标目录尚不存在时复制。

```powershell
$run = '.runtime/station-new/run'
if ((Test-Path "$run/delay") -or (Test-Path "$run/transfer")) { throw 'Use a fresh run directory' }
Copy-Item -LiteralPath '.runtime/station-new/delay' -Destination "$run/delay" -Recurse
Copy-Item -LiteralPath '.runtime/station-new/linux/from-file' -Destination "$run/transfer" -Recurse
python -m scripts.check_station $run
```

离线脚本只核对上述已知合成工件和输出。核算坐标、直径段、端面、轴向预算、实体、测线、装入和工具，核对首版与换件后的实际包。CLI 改参实验单独固定两份已封存的输出包摘要，只在受信任的归档上执行。用户来件不靠摘要名单识别。复现时 UUID、对象版本、归档摘要和耗时可能变化，应比较各自内部的几何、引用与重放结果。

### V0.40　本机 STEP 换件

[试用](LOCAL_STEP.md) · [决策](decisions/ADR-0036.md) · [实测](evidence/EV-0077.md) · [请求](../web/src/localStep.ts) · [服务](../server/api.py) · [复算](../server/workpiece_change.py) · [存储](../server/retainer_records.py)

已有方案的登记件比较沿用 V0.39 接口。下面两个 POST 只接受单份 STEP 的原始字节，两次比较和最终采纳都提交相同内容。前端需在本机或 HTTPS 环境使用 Web Crypto。保留同源与请求意图检查。正文为二进制，元数据为单个 JSON 请求头。不要把文件路径、文件名、网格、报告内容或存储地址放入请求。部署代理须保留二进制长度，允许所需的头长度，避免将含工程信息的头与正文写入日志。

| 约束 | 首次对照、确认复算 | 明确采纳 |
| --- | --- | --- |
| 路径 | `/api/practice/records/files/compare` | `/api/practice/records/files/adopt` |
| `X-Cad-Placement` | 最多 4096 个字符，FileQuery | 最多 6144 个字符，FileAdopt |
| 返回 | 评估、指纹及显示用模型 | record 与 replayed |
| 状态 | 只在当前请求使用新字节 | 固定原始对象版本并在原系列追加 |

- `X-Cad-Intent: local-workbench`、`Content-Type: application/octet-stream`。不压缩，`Content-Length` 在 1 至 2097152 之间，等于收到的字节数和查询中的 size。浏览器用 Blob 自动带长度。头值按 JSON 序列化后，非 ASCII 字符按 UTF-16 码元写成 `\uXXXX`。正文接收上限 30 s。既有支承来件接口仍限 640 字符。
- 首读与复读都由[隔离进程](../server/incoming_worker.py)识别。每次进程调用上限 24 s，进程内存限制 1 GiB，输出上限 8 MiB。一次接口调用可能含多步运算，这些时间不能当作请求总时限。
- 下例使用 [readLocalPart、postPart](../web/src/localStep.ts)，`record.ref` 含 id 和 seal。中间两处注释表示独立的用户操作，须等待实际确认。重选时中止旧的读取，清空选面与审批，响应返回后仍应比较当前请求和文件身份。客户端校验见 [recordStudy](../web/src/recordStudy.ts)。

```js
const part = await readLocalPart(selectedFile, signal)
const initial = {
  base: record.ref, sample: "local", sha256: part.sha256, size: part.raw.size,
  axis: null, selection: null
}
const first = await postPart("compare", part, signal, initial)
const r = first.report
// 工程师已确认局部正轴、定位侧和图样所指的 chosen 外圆。
const query = {
  ...initial, axis: first.newPart.part.axis,
  selection: { basis: r.new.basis, target: chosen.land.key, end: r.current.end.key }
}
const trial = await postPart("compare", part, signal, query)
// 仅对 keep 或 rebuild，在工程师确认采纳后发送。丢回执时复用同一请求。
const form = {
  operation: crypto.randomUUID(), query, expected: trial.fingerprint,
  decision: "adopt", title, reason, todo
}
const saved = await postPart("adopt", part, signal, form)
```

轴名只允许 X、Y、Z，必须等于实际识别的正轴。标题 1 至 48 字、依据 1 至 180 字、待办 0 至 180 字，沿用记录文本规则。错误包括 403 请求来源或意图不符、408 传输超时、413 长度越界、415 编码或类型不符、422 输入或任务不支持、409 来件与声明、选面、父版或采纳依据冲突。收到冲突先重新查阅原版，不能自动更换文件或定位侧。

对象范围为 `M12-retainer/local/<采纳操作 UUID>`，外部逻辑名为 `workpiece.step`。读取绑定版本并核验长度与摘要。普通追加或分支继承原件来源。无数据库迁移。恢复时保留版本化对象、快照、依赖与对应服务。旧程序不能继续新格式的本机件。数据库和对象存储间没有分布式事务，孤立版本后续需按引用复核。对外提供服务之前还需单独做身份、权限和隔离设计。

#### 复现和回归

以下从仓库根目录执行。准备当前虚拟环境、SolidCraft CLI、临时 PostgreSQL、启用版本的隔离 MinIO、已构建的 web/dist 和 Chromium。每个采集目录用空的新路径。禁止在业务桶上执行。前两项只核对仓库内已审查的合成证据。原生重建命令只认两份已封存的输出包摘要，用户来件不走这个检查。生成的测试数据会含新的 UUID、时间和对象版本，比较对应实体与结论。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
python -m scripts.check_local_shaft
python -m scripts.rebuild_local_transfer
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS='.runtime/local-step-browser-new'
python -m pytest -q tests/test_local_shaft.py tests/test_local_shaft_browser.py tests/test_local_shaft_evidence.py
python -m scripts.local_shaft_cases .runtime/local-step-new
python -m scripts.profile_local_shaft .runtime/local-step-new/web
python -m scripts.profile_local_shaft .runtime/local-step-new/cpu --cpu
python -m scripts.check_local_shaft .runtime/local-step-new
```

仅需四个示例文件时可单独执行 `python -m scripts.local_shaft_cases .runtime/samples-new --samples-only`。服务与浏览器分别建隔离数据。Linux 镜像准备好后，另用 Docker Desktop 运行冷启动与跨平台往返。

```powershell
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v044'
$env:CAD_SCREENSHOTS='.runtime/local-step-linux-new'
python -m pytest -q tests/test_linux.py
```

### V0.39　工件换版影响评估

[操作](WORKPIECE_CHANGE.md) · [决策](decisions/ADR-0035.md) · [证据](evidence/EV-0076.md) · [接口](../server/api.py) · [计算](../server/workpiece_change.py) · [前端类型](../web/src/replacementStudy.ts) · [回执校验](../web/src/recordStudy.ts)

使用下节的 Ref 和记录系列，POST 仍需 `X-Cad-Intent: local-workbench`、同源请求和 JSON 正文。比较和采纳共用 Query。下例中的变量来自查阅或前一步返回，不接受客户端文件路径、网格、测量坐标、建议外伸或整份评估报告作为输入。

```js
const query = { base: record.ref, sample: "revision", selection: null }
const first = await post("/api/practice/records/compare", query)
const r = first.report
// chosen 是工程师在 r.choices 中选中的项。当前只允许保留定位侧。
const selection = { basis: r.new.basis, target: chosen.land.key, end: r.current.end.key }
const confirmed = { ...query, selection }
const trial = await post("/api/practice/records/compare", confirmed)
// 仅在用户确认测量职责和采纳后创建下列请求。首次发送前保存请求，重试时原样复用。
const adoption = {
  operation: crypto.randomUUID(), query: confirmed, expected: trial.fingerprint,
  decision: "adopt", title, reason, todo
}
const saved = await post("/api/practice/records/adopt", adoption)
```

- `sample` 允许 groove、revision、shoulder、narrow、translated，实际规格来自已存任务。先传必填字段 `selection: null`，再用选定的新依据、外圆与端面键复算。报告格式为 `cad-design/M12-replacement-1`，fingerprint 为服务按约定序列化报告的 SHA-256。独立模型和网格在报告之外，显示层在目标、版本、实例或姿态不匹配时中止。
- `changes` 用总装 Y 区间表示原位增减径，`choices` 给出重合量和实际命中。original、current、before、after 为移动前的测量与实体检查。limits 为确认目标后的原止挡限制，proposal 为重新验证的建议。长度 mm、接触面积 mm²、交叠体积 mm³。未确认时 limits、proposal 为空。只允许 keep 或 rebuild 追加版本，same、choose、fixing、blocked 均不可采纳。
- `title`、`reason`、`todo` 沿用普通记录约束。采纳返回 record 与 replayed，record.change 存 report、fingerprint。新版本保留原安装方向与固定点，默认到总装最后一步选中工件。换件限最新版本追加，历史记录仍按原封存规则读取。一般保存不接收 change。查询、复算、重新出件沿用下节接口。
- 输入错误、决策不成立或选了非任务直径会返回 422。版本冲突、过期依据、改装定位侧、报告指纹不匹配或同一操作号换内容会返回 409。遇到缺失的对象版本或存储异常，保留原版并检查服务，不能改用同名最新件。服务端重新核对原件与新件，复算后再用记录层事务追加。恢复时保留各自对象版本、表、登记样件与生成依赖，回滚之前只读核对旧记录。无需改表。

以下在本仓库根目录运行。先启用上文虚拟环境并设置 SolidCraft CLI，准备临时 PostgreSQL、版本化 MinIO、已构建的 web/dist 和 Playwright Chromium。使用尚未创建过的输出目录，勿给脚本配置业务存储。前两条验证既有输出，后四条用各自隔离的服务采集并核对新记录。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS='.runtime/workpiece-ui-new'
python -m pytest -q tests/test_workpiece_change.py tests/test_workpiece_evidence.py tests/test_workpiece_browser.py
python -m scripts.check_workpiece
python -m scripts.workpiece_cases .runtime/workpiece-new
python -m scripts.profile_workpiece .runtime/workpiece-new/web
python -m scripts.profile_workpiece .runtime/workpiece-new/cpu --cpu
python -m scripts.check_workpiece .runtime/workpiece-new
```

[对照件生成](../scripts/shifted_shaft.py)与 [STEP 输入](../server/shaft.py)配套。[服务案例](../scripts/workpiece_cases.py)保存原工位与 L2 方案。[跨浏览器采集](../scripts/profile_workpiece.py)产生 L4 包，支持 `--ui` 指定另一份前端构建。只在 WebGL 路径额外注入错误应答与丢回执。[独立复算](../scripts/check_workpiece.py)从登记 STEP、采纳前后的记录和下载包计算。脚本仅检查仓库内的受控演练数据。换容器另用 [Linux 测试](../tests/test_linux.py)。

### V0.38　工位方案的保存、查阅与复算

[操作演练](RECORDS.md) · [存储决策](decisions/ADR-0034.md) · [实测与反例](evidence/EV-0075.md) · [列表与查阅](../web/src/RecordBook.tsx) · [试改与保存](../web/src/RecordControls.tsx) · [记录服务](../server/retainer_records.py)

从 `/?practice=1&records=` 查阅，`records=<uuid>` 直达版本，追加 `&cpu` 走 Canvas2D。空库先点「新方案」，由下节的固定研究显式保存。现有工程的头版本、文件与审查记录不随此次保存改变。服务端保留工作台已有的同源校验。写请求须带 `X-Cad-Intent: local-workbench` 与 JSON 内容类型，禁止在请求中放入存储凭证。

下表路径相对 `/api/practice/records`。引用 Ref 含 id 和 seal，使用读取返回的完整版本 UUID 和摘要。job 含 request 和 expected，分别取当前固定报告里的 request 和对应的 fingerprint。不能拿父止挡摘要代替固定摘要。

| 接口 | 内容与作用 |
| --- | --- |
| GET 根路径 | 按最新优先，每次至多 30 条。网页下一页带 before，值为上页末条 UUID，按更早的时间与编号继续读。兼容按行号给 offset，默认 0，范围 0 至 2147483647，非零时不能与 before 并用。行号会受新增记录影响。要查看新记录主动刷新，筛选只覆盖已加载页 |
| GET /{id} | 只读该版，核对记录结构与摘要，无需读取原件。历史报告只反映上次保存时的结论 |
| POST 根路径 | 保存请求含 operation、base、mode、title、reason、todo、view 和 job。回传 record 和 replayed。原样重试可复用保存编号，不重复写入 |
| POST /reopen | 直接发送 Ref。强制重读原件，重算后返回 record、parent、result、design 和 data。前端核对请求与返回上下文后恢复视图 |
| POST /revise | base 为 Ref，setup 用下节固定参数的完整集合。返回重算后的设计与 delta。保留原工件和止挡请求，不产生新版 |
| POST /generate | base 为 Ref，另传 job。重新核实历史记录与当前请求后生成下节格式的出件包。可导出尚未保存的试改，不改变历史 |

- operation 是本次确认的随机 UUID，同时用作版本 id。mode 为 new 时 base 必须为 null。append 和 fork 均带 Ref。append 必须从系列最新版本追加。fork 可由旧版本产生独立系列，第一版保留原引用。相同编号对应不同内容、过期追加、依据变化均会拒绝。保存超时先用原始请求重试，再核对列表。
- title 为 1 至 48 字符，reason 为 1 至 180 字符，todo 最多 180 字符，可空，均为可打印单行文本。view.index 为原装入步骤的零基索引，reverse 表示是否反向浏览。mode 的 0、1、2 依次表示下方接口、总装、仰视。picked 允许 A、B、toolA、toolB、table、base、floor、jaw、shaft 或 null。实际可用值取决于动作及视图。
- [建表脚本](../server/schema.sql)新增 cad_retainer_records，格式 `cad-design/M12-history-1`。S3 兼容桶须开启版本控制。存储范围 `M12-retainer`，保留对象版本标识。恢复时连同项目专用的表、同一桶的相应版本、合成样件、生成种子和引擎一起还原，在隔离环境核对原始摘要。禁止用同名最新对象补缺或直接更新旧记录。存储或服务版本不一致时，仅在记录本身完好时允许查阅。恢复后用 /reopen 复验。

在仓库根目录准备好 CLI、构建好的网页、Chromium 和隔离的 PostgreSQL 与对象存储测试环境。使用未占用的输出路径。两次采集分别启动临时服务，使用不同浏览器上下文读回已存记录，无需向常用工作区写入。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS='.runtime/records-ui-new'
python -m pytest -q tests/test_retainer_records.py tests/test_record_browser.py tests/test_records_evidence.py
python -m scripts.check_records
python -m scripts.profile_records .runtime/records-new/web
python -m scripts.profile_records .runtime/records-new/cpu --cpu
python -m scripts.check_records .runtime/records-new
```

[采集脚本](../scripts/profile_records.py)采用受控故障模拟回执丢失、返回不符与出件失败。[复算脚本](../scripts/check_records.py)只读本仓库合成演练，按版本关系、输入、独立几何计算和下载包交叉检查。不能用来执行外部脚本或导入他人的文件。换容器另按上文运行 [Linux 用例](../tests/test_linux.py)，确认两次启动使用不同容器和同一组临时存储。

### V0.37　止挡固定与装卸

[操作演练](RETAINER.md) · [尺寸与假设](decisions/ADR-0033.md) · [数据](evidence/EV-0074.md) · [界面](../web/src/RetainerStage.tsx) · [求解器](../server/retainer_plan.py) · [出件](../server/retainer.py)

在下节的有效止挡方案中点「验证固定」，或直接打开 `/?practice=1&review=1&changeover&stepped&fence&hold`。追加 `&cpu` 强制 Canvas2D。沿用同源请求、`X-Cad-Intent: local-workbench`、单服务进程和 STEP 临时身份。父请求嵌套传递，不接收客户端几何或脚本。两个接口均无原工程写入。

| 路由 | 请求和响应 |
| --- | --- |
| `POST /api/practice/retainer/plan` | JSON 含 parent、setup。parent 结构与下节 fence/generate 请求一致，含止挡 request 和 expected 摘要。返回 report、fingerprint、meshes。夹口、底部边界与工具的网格由服务建立，和上一层装配网格组合 |
| `POST /api/practice/retainer/generate` | JSON 含 request 和 expected，分别取本次 report.request 和 fingerprint。服务先重算定位和止挡。无问题才生成。返回 Base64 的 archive、压缩字节的 sha256、manifest 和 checks。含原止挡源包、一份派生止挡和一份螺钉定义，后者实例化两次 |

setup 的字段均必需，额外字段拒绝。除 spread 外的尺寸用 mm，最多三位小数。它们只定义演练范围。

| 字段 | 类型与范围 | 默认演练 | 含义 |
| --- | --- | --- | --- |
| length | 8 至 16 | 11 | 头部顶面到平端的杆长 |
| diameter | 11 至 18 | 13 | 操作套筒外径 |
| setback | 0 至 20 | 12 | 工作台从基座两端各退让的距离 |
| drop | 12 至 50 | 33 | 从基座下表面向下的可达净深 |
| advance | 0 至 5 | 3 | 可用旋进行程 |
| spread | 整数 0 至 500 | 200 | 夹口偏差半宽，单位 μm |
| relief | 0 至 2 | 0.6 | 有效接合两端各扣除的长度 |
| drive | separate 或 together | separate | 一个工具依次操作或两处同时操作 |
| thread | 严格布尔值 | true | true 表示仅在派生候选采用同径螺纹包络，false 保留通孔并拒绝生成 |

report.path 依次包含 20 或 12 个位置。slide 为含方向的止挡外移，advance 按实例 A、B 排列，drivers 标记当前使用工具的零基下标，toolSlide 和 withdraw 指工具的侧向和竖直退回量。拆卸反序读。旋进中点采用转过 90° 的等效六角网格，未执行动画插值。checks 逐项记录 actual、required、slack 和 stage。limits 的长度、工具直径和台面条件分别有效。issues 非空时禁止出件。位置或上游版本过期返回 409。字段错误、父研究有问题或生成时条件未满足返回 422。provisional 固定为 true，几何成功不表示载荷或工艺合格。

在仓库根、现有本地开发环境运行。准备 CLI 和网页产物、Chromium，使用未占用的输出路径。不带 --isolated 的计时需服务监听 127.0.0.1 的 7310 端口。两个 --isolated 命令各自启动一个新进程和临时服务，测完释放，不共用进程内的几何缓存。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_BROWSER_TEST='1'
$env:CAD_SCREENSHOTS='.runtime/retainer-browser-new'
python -m pytest -q tests/test_retainer.py tests/test_retainer_evidence.py tests/test_retainer_browser.py
python -m scripts.check_retainer
python -m scripts.retainer_cases .runtime/retainer-new
Copy-Item -LiteralPath .runtime/retainer-browser-new/browser-retainer.zip -Destination .runtime/retainer-new
python -m scripts.check_retainer .runtime/retainer-new
python -m scripts.profile_retainer --output .runtime/retainer-profile-new.json
python -m scripts.profile_retainer --isolated webgl --output .runtime/retainer-profile-webgl-new.json
python -m scripts.profile_retainer --isolated cpu --output .runtime/retainer-profile-cpu-new.json
```

[取数脚本](../scripts/retainer_cases.py)只使用仓库样件与刚生成的原生文件。[独立检查](../scripts/check_retainer.py)只为这些合成样例设计，不执行归档脚本，不能当作通用 CAD 文件验证服务。换容器需重新读入工件，旧摘要不能直接作为编辑权限。

### V0.36　端面止挡和轴向尺寸链

[操作演练](FENCE.md) · [误差模型](decisions/ADR-0032.md) · [复测记录](evidence/EV-0073.md) · [界面](../web/src/FenceStage.tsx) · [尺寸链](../server/fence_plan.py) · [出件](../server/fence.py)

从下节轴段页选择目标外圆，点「设计止挡」。直达 `/?practice=1&review=1&changeover&stepped&fence` 预选公开样件上的 L1、F1，加 `&cpu` 走 Canvas2D。同源 POST 与下节相同。使用当前读入进程的临时身份，两条接口均不修改保存工程，拒绝多余字段。

| 路由 | 请求与响应 |
| --- | --- |
| `POST /api/practice/fence/plan` | 传 trial、checksum、end、access、reach、budget。trial 是下节 solve 返回的 study.request，必须有目标外圆。checksum 是同次 solve 的摘要。end 为当前外端面 key 或 null，null 时先遵循 trial.datumKey。access 取 both、left、right、none。reach 为 4 至 20 mm 的数值，最多六位小数，或 null 让服务从现位或推荐值推导。返回 report、fingerprint 和与姿态同序的 meshes |
| `POST /api/practice/fence/generate` | 传 request 和 expected，分别为前次 report.request 和 fingerprint。服务重算，要求摘要相同且 issues 为空。返回 manifest、checks、archive 与 sha256。archive 为 ZIP 的 Base64，先对解码后的字节验 SHA-256，再下载。可比对 [浏览器实例](evidence/data/v036/browser-fence.zip) |

budget 的六个值都是非负整数 μm。part、mount、cut、repeat、beam、common 依次为端面到台阶、安装残差、外伸制造、单向离挡、测点投影和全站共移。默认 400、100、100、100、50、200，最大 1000、500、500、500、200、1000。输入必须显式给出全部六项。真实工单不能直接使用上述假设值。

report 中 selected 和 preferred 分别表示本次采用端与按外伸比较的推荐端，前者取 0 或 1，后者可空。options 按负端、正端排序。conditions 和 window 是公称中点的允许 Y，limits 才是允许外伸。slack 是到限制边界的最小余量。poses 顺序为公称、负向极限、正向极限、落座前，缺少安装条件等情况可以为空。每个姿态含实际接触面、工件端面、中点、投影、支承和两束首交点。issues 非空时不得出件，部分状态仍有几何供排查。provisional 固定为 true。旧身份和不一致摘要返回 409。换服务后重新读入和确认，不能持旧的出件请求继续。

在启用 SolidCraft CLI 的本地开发环境执行。先构建网页并准备 Chromium。证据采集只在新建目录进行，最后一项需已运行的本机服务。检查器只认识仓库内公开样件，不要给它外来文件。它不执行包内的原生脚本。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_fence.py tests/test_fence_browser.py tests/test_fence_evidence.py
python -m scripts.check_fence
python -m scripts.fence_cases .runtime/new-fence
Copy-Item -LiteralPath docs/evidence/data/v036/browser-fence.zip -Destination .runtime/new-fence
python -m scripts.check_fence .runtime/new-fence
python -m scripts.profile_fence --output .runtime/new-fence-profile.json
```

第二次复核复用已归档的网页样本。如需复现新下载，先设置 CAD_SCREENSHOTS 指向另一个新目录，运行 test_fence_browser 后用该目录的 browser-fence.zip 替代上述复制源。原生往返由 [fence_cases](../scripts/fence_cases.py) 对自己的新建文件做参数编辑，检查脚本只读输出。归档内时间和压缩方式可能影响整包摘要，对比时先分解读数、STEP、原生内容和校验记录。

### V0.35　阶梯轴来件、测量段和试定位

[跟做](SHAFT.md) · [几何与边界](decisions/ADR-0031.md) · [实测](evidence/EV-0072.md) · [前端入口](../web/src/ShaftStage.tsx) · [服务](../server/shaft.py) · [隔离读入](../server/shaft_check.py)

从 `/?practice=1&review=1&changeover&stepped` 进入，追加 `&cpu` 可固定 Canvas2D 路径。从换型页进入继承当前规格、孔距、量程试案、交线偏差和挡片，轴向范围由新件给出。通过 `GET /api/practice` 获得 source。所有 POST 用同源及 `X-Cad-Intent: local-workbench`。只在受控本机演练。

| 路由 | 请求与结果 |
| --- | --- |
| `GET /api/practice/shaft/sample/{diameter}/{label}` | 仅 20 或 32 与 groove、revision、narrow、shoulder 的组合。发布字节受摘要约束。返回 STEP 附件 |
| `POST /api/practice/shaft/read` | 未压缩的 application/octet-stream，需 Content-Length，最多 2 MiB。X-Cad-Placement 是仅含 source、diameter、sha256 的 JSON，最后一项为当前字节的 SHA-256。无文件名和本地路径。返回 basis、part、mesh 以及输入元数据 |
| `POST /api/practice/shaft/solve` | JSON。重用读入的三项和 basis，加 pitch、microns、mode、delta、screen、target、datumKey、offset。前五项按下节换型约定。target 取 part.lands 中的 key 或 null。datumKey 取最左或最右 part.planes 的 key 或 null。offset 是总装 Y 上中点的绝对坐标，有限数值，范围 −8 至 8 mm。用端面输入时，界面先减去该端面的 at。不能传旧 axial、几何数据、成功标志或回执 |

返回 study 与 checksum。study.request 为本次条件，placement 存变换、端面坐标与自由度，support 分开接触、贴边与侵入，rays 按 P01、P02 排列，window.interval 是几何交集，datumRange 是相同窗口的端面坐标。inside 只说明位置是否落在该几何交集。blockers 保存未解决的 screen、range、height。suggested 为中点候选或 null。provisional 固定为 true。服务对 study 作有序紧凑 UTF-8 JSON 摘要，整数形式的浮点数先转整数。见[下载实例](evidence/data/v035/reading.json)。

工作进程通过 `-I -B` 启动，使用单独临时目录和最小环境，限时 24 秒，响应文件最大 8 MiB。与其他来件检查共用一个并发名额。并发占用或形状超限时给出失败，不回用旧模型。身份、缓存失效或来源不一致时返回 409，重新读取后复认。读入与求解须落在同一个服务进程。当前只以单进程服务验证，不保证多副本间共享。隔离子进程未提供操作系统级沙箱，不应开放给不受信任的外部用户。

下列命令在仓库根、现有开发环境运行。浏览器测试要求已构建网页和已安装 Chromium。最后一项需当前服务版本运行在 127.0.0.1 的 7310 端口，输出文件需使用新路径。脚本使用公开合成件，不要把生产来件放进证据目录。

```powershell
$env:CAD_ENABLE_DEEPSEEK='0'
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_shaft.py tests/test_shaft_browser.py tests/test_shaft_evidence.py
python -m scripts.shaft_cases .runtime/new-shaft-cases.json
python -m scripts.check_shaft .runtime/new-shaft-cases.json docs/evidence/data/v035/reading.json
python -m scripts.profile_shaft --output .runtime/new-shaft-profile.json
```

[独立验证](../scripts/check_shaft.py)只认识仓库的八根样轴，重读的是原始 STEP 和支承存档。几何复核不负责身份鉴权。需要调整生成器时先看[生成脚本](../scripts/make_shaft.py)，它会重写八份合成件。复核时运行测试即可在临时目录重建并比较字节，无需改样件。

### V0.34　固定头换型试算

[操作](CHANGEOVER.md) · [几何与极限](decisions/ADR-0030.md) · [复核](evidence/EV-0071.md) · [输入验证](../tests/test_changeover.py) · [浏览器](../tests/test_changeover_browser.py) · [独立反算](../tests/test_changeover_evidence.py)

从 `/?practice=1&review=1&changeover` 进入，可追加 `&cpu`。在整站内进入时沿用当前孔距与偏差，返回时不覆盖原条件。[前端](../web/src/Changeover.tsx) 只向同源发送下表的字段，POST 需沿用工作台意图头。服务端入口为 `POST /api/practice/changeover`。不接受自由文本、项目实体、客户端网格或文件地址。先取 `GET /api/practice` 返回的 source。

| 字段 | 允许输入与语义 |
|---|---|
| source | 当前合成 M12 集合的 SHA-256 |
| pitch | 21 或 22 mm，沿用指定孔距的安装件与基座 |
| diameter | 20 或 32 mm，选定正在显示的轴件和相切支承 |
| microns | 30 或 32，单边偏差的 μm 数，独立于装配 X 偏移 |
| axial | proxy72 以 Y 0 居中演示，unknown 隐藏轴件、撤回外圆首点 |
| screen | 严格布尔值，只控制合成反例挡片 |
| mode | extend 仅增加远端，shift 两端同时增加，均沿原测量方向 |
| delta | 有限数值，0 至 7 mm，表示两束的同一增量。填 0 复原 |

**响应和失败处理**　[服务计算](../server/changeover.py) 返回 trial、checksum 和当前场景需要的额外 meshes。trial.conditions 回显条件，cut 给出当前截面，other 为另一规格的范围比较。rays[].hit 指首个对象，length 与 point 可为空。distance、fixed、trial、coverage 分别表示无遮挡连续外圆的距离范围、原量程结论、假设量程、假设量程的距离结论。inWindow 只记录这组距离是否严格覆盖。遇到挡片、轴件未知或截面失败时，禁止用此字段判定通过。provisional 始终为真。导出的 [JSON](evidence/data/v034/window.json) 不含网格或签字。完整性摘要对 trial 递归将整值浮点数转换为整数，以排序键、紧凑 UTF-8 JSON 计算 SHA-256。摘要不能代替独立核查。

非法字段、猜测授权、负增量与冒用旧凭据返回 422，来源变化、丢失几何或解析命中与实体不一致返回 409。客户端校验回显条件、直径、两束身份与几何组合，失配时禁止导出，重读上次条件。撤销只影响量程。编辑框保留未试数值时，其余结果仍指上次已算条件。离开时取消在途请求。试算不会写 PG、对象存储或浏览器持久化数据。

**复核**　在仓库根目录并启用开发虚拟环境。以下操作只依赖公开样例。几何生成需在独立进程中，默认回归对生成字节与固定文件进行比较。直接执行 `python -m scripts.make_changeover` 会重写仓库中的合成网格，不用于日常查阅。若输入或内核变更，先比对姿态和各点实体命中，确认用途后再更新绑定摘要和证据。

```powershell
python -m scripts.check_changeover docs/evidence/data/v034/window.json
python -m pytest -q tests/test_changeover.py tests/test_changeover_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_changeover_browser.py tests/test_assessment_browser.py
```

在本机 7310 服务就绪后，`python -m scripts.profile_changeover --output <新的输出文件>` 用两条渲染路径测首个可见、正确拾取、调整、换径、撤销和旋转帧。脚本拒绝覆盖已有计时记录。Linux 隔离重开沿用下文部署与 tests/test_linux.py，选择本轮镜像标签 `cad-design-workbench:v034`。

### V0.33　双规格检测工位评审

[跟做](STATION_REVIEW.md) · [设计决策](decisions/ADR-0029.md) · [工程复算](evidence/EV-0070.md) · [服务测试](../tests/test_assessment.py) · [界面测试](../tests/test_assessment_browser.py)

从 `/?practice=1&review=1` 进入。追加 `&cpu` 可强制走 CPU 画布。操作同源且无远端模型调用。只读接口不接收项目编号、文件路径、任意 STEP 或执行许可。

| 接口 | 参数与行为 |
| --- | --- |
| GET `/api/practice` | 沿用现有练习，取得 source 与三维预览。核对六份原始输入，摘要变化须重新进入 |
| POST `/api/practice/assessment` | 请求携带 `X-Cad-Intent: local-workbench` 与 JSON 字段 source，可选 ticket 是已下载文件的完整文本。用[服务端实现](../server/assessment.py)计算两个截面条件和两个孔距的评审。禁止额外字段 |
| POST `/api/practice/plan` | 明确点击转入复验才调用。使用对应的减料试算委托，必须返回与评审相同的 preview 和可查的孔距、工具组合。不发送 confirmed |
| POST `/api/practice/check` | 在原装入页面重新确认后启动既有独立几何检查。不会将本轮的截面偏差套入原几何。核对对应回执后，评审才显示当次重建一致 |

**响应**　见[实际响应](evidence/data/v033/board.json)。sections 按 30、32 μm 分组，含现有截面极值、受影响规格、满足两规格的共角和条件性建议。variants 按 22、21 mm 孔距返回 choice 与 history。history.state 为 reference 时才返回留样回执、面积、体积、位置、底部净距、量程限制工况与未决项。missing、changed、stale 分别表示读不到文件、文件摘要不对及记录与当前计算不符。此时保留独立部分并暂停签出评审。initial 首次为空，重开时仅返回两个选择。所有来源均指合成练习。

**交接**　tickets 的四个键为两种孔距与两种偏差的组合。保存原始 UTF-8 文本，无需浏览器本地存储。重开只接收与服务端再次生成的同一记录相符的原文，外层空白除外。浏览器文件大小限制 8192 字节，服务器字段上限 8192 字符，实际规范文本远小于两者。来源或 ticket 冲突返回 409，结构错误按原请求校验处理。旧版装入 ZIP 和导向交接格式保持不变。

**重建留样**　[再生成脚本](../scripts/make_assessment.py)在新目录中重建两包，比较报告、原生文档、除特征计时以外的缓存与 STEP 的 DATA 段。也可使用隔离服务和[原任务](../server/lessons/task.json)，采用 `GET /api/practice` 返回的 intents.light 及 source 请求 plan。将 source、instruction、preview、pitch、driver=13 和 confirmed=true 传给 check。分别取 pitch=22 和 21。核对通过后解码 archive 的 Base64，保留原包，提取其中 review.json 的原始字节。对照 [M12-22](../server/studies/M12-22.json) 与 [M12-21](../server/studies/M12-21.json) 和 [检查器](../scripts/check_assessment.py)。ZIP 时间戳和 STEP 文件头可能不同，以报告、清单、实体验证和独立量值为依据。历史报告不放入旧的 lessons 目录，确保原指纹不变。

以下命令沿用上文已隔离的本机环境、可用 CLI 与浏览器。本机时延脚本访问 7310，不会保存工程。输出使用新的路径。

```powershell
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_assessment.py tests/test_assessment_evidence.py tests/test_assessment_browser.py
npm.cmd --prefix web test
python -m scripts.check_assessment
python -m scripts.make_assessment --output .runtime/station-rebuild
python -m scripts.profile_assessment --output .runtime/station-sample.json
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v034'
python -m pytest -q tests/test_linux.py
```

下节起保留每次交付时的镜像标签。复跑当前 Linux 测试使用本版本的镜像。

### V0.32　同一工位的导向方案比选

[跟做](GUIDE_OPTIONS.md) · [工程决策](decisions/ADR-0028.md) · [实测与边界](evidence/EV-0069.md) · [接口样例](../tests/test_guide_choices.py) · [约束与反例](../tests/test_guide_options.py)

沿用下一节的工位接手、选件和定位流程。练习和工程的 `/guide` 前缀、意图头和原件限制不变。两个前缀均新增 POST 后缀 `/compare`。不写入工程，不修改原有定位与旧版单向核对。

| 调用 | 必需内容 | 结果与动作 |
| --- | --- | --- |
| `/open` | 仍传对应 parent、confirmed=true 和 ticket 字符串。支持 `cad-design/guide-input-1` 和 `cad-design/guide-input-2` | 新版另返回 last 作为历史选择，request.links 仍指起始方向。重开不返回已签发结果或可用许可 |
| `/read` 与 `/solve` | 沿用原件摘要、session.source、历史 reference 和当前 links | 只采用本次实际读入的面号。先由工程师确认起始朝向、止靠和借孔，再继续 |
| `/compare` 预览 | 原销字节，`X-Cad-Placement` 载下述任务，不传 run | 返回 comparison、按方向索引的 models 和局部 beam。模型中 original、candidate、grip 分别用于对照、展示和随行程平移 |
| `/compare` 复验 | 原字节、同一任务，增加 run | 重算比较，整站仅重演选中方向。返回 report、ticket、archive 等。proof.checks 和每条测线均覆盖 sweep、beam、grip |

**请求**　看[输入留样](evidence/data/v032/reopen.json)中的 request。沿用下一节的 Task 字段，manual 留空，替换 instruction，追加 directions、axial、grip。字段按 [Pydantic 模型](../server/guide_plan.py)严格校验。STEP 原件与当前 SHA-256 必须一致。

- instruction 允许「沿用原孔」或「保留原孔」，可跟「优先不改料」或「尽量保留原件」，再明确「方向固定」「换向需协商」「方向可选」之一，最后明确「仅保留原件」「不许改料」「必要时只许缩短手柄」之一。不得靠识别一个关键词放宽权限。详见 [parse](../server/guide_choices.py)。
- directions 是一至四个不重复的方向值 `+X`、`-X`、`+Y`、`-Y`，包含起始方向。固定时仅限当前一个。轴向和朝向含义沿用下节。
- axial 为 drawing、stroke 来源文字，pinMin、pinMax 为轴伸两端，plateMin、plateMax 为板厚两端，travelMin、travelMax 为行程两端，recess 为最小销顶内缩。这些 pin 字段属于轴向组，原有 limits.pinMin 和 limits.pinMax 仍表示直径。
- grip 为 owner、bite、width、drop、overhang 和 window。window 顺序为总装系的 X 下限、Y 下限、X 上限、Y 上限。每组来源和数值齐全或整组用 null。窗口、工具位置和所有线性量均为 mm。无依据不提供推荐。
- comparison 中的 rules 保存起始方向、朝向权限和缩短许可。rows 各有 axis、state、issues、review、axial、grip、sweep、beforeGaps、adjacent、removed、margin、witness。order 只列可复验项，recommended 为可空首选，discuss 为待协商方向。局部 ready 仍须整站复验，ask 和 blocked 不可确认。
- run 需传 comparison.preview、实际选中方向 pick、该行 witness、本轮明确否决的方向数组 veto 及 confirmed、trial、remove 三个真值。不能用推荐行的摘要代替选中行，也不能沿用上版的 run。选择不符或过期通常返回 409，越权和条件未满足通常返回 422。不要自动变更被否决的方向、改输入重试或回退到旧流程。
- 新报告格式为 `cad-design/guide-2`。comparison.request 保留完整工程委托。行内 review.request 是转换后的单方向几何任务。guide.step 为总装系就位副本，工具只保留包络与扫掠证据。比较摘要及行摘要用于一致性校验，不提供身份认证。

**复现**　需下文的合成隔离依赖与匹配版本的本机服务。计时输出指定新文件。检查脚本不执行模型文件，固定样件不能替代实际交换件的几何校核。

```powershell
npm.cmd --prefix web test
npm.cmd --prefix web run build
python -m scripts.check_guide
python -m scripts.check_options
python -m pytest -q tests/test_guide_choices.py tests/test_guide_options.py tests/test_guide_station.py tests/test_options_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_direction_journey
python -m scripts.profile_options --output .runtime/options-sample.json
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v032'
python -m pytest -q tests/test_linux.py
```

下节保留 V0.31 当时的镜像标签。当前服务和换容器测试跟随最新版本。

### V0.31　临时导向销、装卸与工位保护

[试用指南](GUIDE_PIN.md) · [ADR-0027](decisions/ADR-0027.md) · [EV-0068](evidence/EV-0068.md) · [样例构造](../tests/test_guide.py) · [失败用例](../tests/test_guide_refusals.py)

入口沿用 V0.27 变更接手。先用 `changes/open` 接手定位记录并取得 source（将下方前缀末段 guide 替换为 changes/open），或按下表重开导向记录。前缀为练习 `/api/practice/guide` 或工程 `/api/projects/support/incoming/joint/guide`，全部 POST，使用 `X-Cad-Intent: local-workbench`。工程与练习的 parent 结构不同，沿用各自上游定位接手输入。实际路径及初始请求见 [test_changes.py](../tests/test_changes.py) 的 URL、start 和 [test_linux.py](../tests/test_linux.py)。

| 后缀 | 输入 | 响应 |
| --- | --- | --- |
| `/open` | JSON 含 parent、ticket 字符串、confirmed=true。ticket 为 `cad-design/guide-input-1` | 原工位复验后返回 session、request、reference、previous。使用 session.source 继续。旧阶段仅作历史信息，网页要求重新确认 |
| `/read` | STEP 与头字段 source、sha256，可带 reference 指向同一工位的历史 | 当前 tool、mesh、fixed 和可空 history。后者给 state、候选 sides 及唯一匹配时的 links |
| `/solve` | JSON 含 source、sha256、links。须先 read | 返回 free、slideFree、spinFree、axis、state、issue、matrix、center、clock、bore、side。只重算位姿，partial 和 conflict 都不可提交 |
| 空后缀 | 原 STEP 与完整任务头，不带 run | 预览返回 review、original、candidate、beam。review 包含输入、外形签名、plan、before、after、neighbor、state 和 preview 摘要 |
| 空后缀 | 原 STEP 与同一任务，增加 run | 通过正式复验后返回 report、ticket、archive 和 sha256 等。archive 是 Base64 编码的 ZIP |

STEP 请求的正文为 `application/octet-stream`，明确长度、未压缩、最多 2 MiB。头 `X-Cad-Placement` 是 ASCII 转义的 JSON，至多 4096 字符。[输入定义](../server/guide_plan.py)按字段严格解析。完整任务可读[复验记录](evidence/data/v031/reopen.json)的 request，实际调用须重新取得 source、确认阶段并使用本次原件的 SHA-256。

- links 里 pin/bore、shoulder/seat、side/clock 为三对当前面号，缺项可留空。slide 为 −20 至 50 mm，spin 为 ±360° 以内，dx、dy 分量各限 ±5 mm，flip 只用于判断方向。工位内同一工件的轴线、平面、方向不能互换。history.state 可能为 same、matched、changed、ambiguous。
- 任务含 edition、authority、instruction、phase、travel、length、area、radial、play、clearance、retain。phase 为 unconfirmed、occupied 或 temporary。limits 含 drawing、boreMin、boreMax、pinMin、pinMax。beam 为 owner 和总装系的 lo、hi 三元组，每维至少 0.01 mm。limits 或 beam 为 null 时保留未决。manual 缺省为自动，手填时精度至 0.001 mm。
- 任务状态 check 表示只检查，review 表示仍有问题，keep、manual、trim 才可能复验。run 必须含当次 preview，且 confirmed、remove、trial 均为真。仅 temporary 可以复验。正式检查仍可因工位冲突拒绝。输入无效或不满足要求一般返回 422，旧版、预览不符、会话淘汰或正在复验一般为 409。
- 两个进程内小目录各保留至多 16 项。目录丢失时重新选择文件，工位会话丢失时从记录重开。不要把旧许可自动应用到新请求。任何工程 STEP、工位记录和接口头都可能含工程信息，不记录到公开日志。

**复验**　在虚拟环境中使用下文的合成隔离环境。先构建网页，计时前另行启动本机 7310 服务。生成与计时使用新的输出位置。Linux 测试需要与当前代码一致的镜像。

```powershell
npm.cmd --prefix web test
npm.cmd --prefix web run build
python -m scripts.make_guide .runtime/guide-new
python -m scripts.check_guide
python -m pytest -q tests/test_guide.py tests/test_guide_refusals.py tests/test_guide_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_guide_journey
python -m scripts.profile_guide --output .runtime/guide-sample.json
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v031'
python -m pytest -q tests/test_linux.py
```

[独立核对器](../scripts/check_guide.py)用标准库复读五份固定归档，核对 STEP 顶点、圆柱、变换、搭接、尺寸极限、受阻段、工位对象清单、交接和失效例。仅覆盖本组固定格式，其他交换文件须走隔离几何读入。下节 V0.30 示例对应当时的镜像。当前 Linux 测试跟随最新版本。

### V0.30　基准定位、换件与装配复查

[试用指南](POSITION.md) · [ADR-0026](decisions/ADR-0026.md) · [EV-0067](evidence/EV-0067.md)

通过下节取得会话、原工位和托架方案。以下路径前缀为练习 `/api/practice/passage` 或工程 `/api/projects/support/incoming/joint/passage`。均为 POST，沿用本地工作台意图头 `X-Cad-Intent: local-workbench`。每轮核查要求当前工位版次和可用会话一致。完整构造可查 [test_datum.py](../tests/test_datum.py) 和 [test_linux.py](../tests/test_linux.py)。

| 后缀 | 请求 | 返回与用途 |
| --- | --- | --- |
| `/open` | JSON 含 parent、ticket 字符串、confirmed。ticket 支持 `cad-design/passage-input-1` 和 `-2` | 回放上游、复算旧输入自洽性。版次 2 另带 `datum.reference` 和 `datum.selection`。不恢复可下载结果 |
| `/datum` | STEP 原字节。头 `X-Cad-Placement` 中传 source、pose 和可选 reference | 提取 part、fixed、basis、本次局部 mesh 及可选 history。旧件 reference 取接手响应中的 datum.reference |
| `/solve` | JSON 含 source、basis、seed、pairs | seed 取本次 pose。允许空列表。返回 selection、pose、matrix、rank、free、dof、issues、rows、state 与 solution。无原件传输 |
| 空后缀 | 与 V0.29 相同的二进制请求，头内可增加 alignment 和 reference。正式请求再传 run | 预览只查当前输入。正式请求仍需装卸预览摘要与第二次确认。出包后依据见 `passage.json → review.registration` |

`pose` 含工位版次 base、原件 SHA-256 及 x/y/z/rx/ry/rz。一个配合项可写为 `{"part":4,"base":5,"rule":"反向偏置 10.35 mm"}`，这里的 base 是基座面编号。使用求解返回的原始 selection（seed、pairs），加上同次 basis、solution 和 confirmed=true 得到 alignment。把求得的六个数合入原 pose，不要覆盖原件摘要、版次，也不要改写 seed。切换来件后只转交历史 reference，不得复用上次 solution。保留原有字段 `request.parent` 指向托架预览，和装卸 `run.preview` 分开管理。

二进制请求要求 `application/octet-stream`、明确长度、无压缩、至多 2 MiB。使用 ASCII 转义 JSON 头，限 4096 字符。接手记录在生成时限 49152 字节。平面位于 OCCT 服务返回的 1 至 240 面编号空间内，每件限 1 至 24 张可选平面。来件外形每轴不超过 500 mm，局部边界绝对值不超过 2000 mm，体积大于 1e−6 mm³，三角形最多 80000。文件本身还须通过先前的单件、单位和拓扑检查。

- `partial` 可视但不允许确认。零自由度且无冲突才是 `located`。`conflict` 应定位到 issues 中的约束行，索引从零开始，−1 表示整体超出范围。网页行号从一开始。
- `same`、`frame`、`equivalent` 在唯一对应下允许明确载入。`ambiguous`、`changed`、`unknown` 需要重选。每次都重新确认。试摆与装卸确认是不同的用户动作。
- 参数、对象、朝向或确认不合法通常返回 422。会话淘汰、换基版、过期预览或来源不同通常返回 409。不要自动用手填、旧预览或新工位重试。没有新增持久表或桶。
- 目录过期后重新选件，进程迁移后重新调用 open。接手记录、约束和目录亦可能含工程信息。不可在外部日志或远程模型中复用。

**复现**　在虚拟环境中使用项目既有工具。浏览器计时需本机服务已运行。为输出指定新目录或新文件名。浏览器和 Linux 测试使用项目的隔离依赖。

```powershell
npm.cmd --prefix web test
npm.cmd --prefix web run build
python -m scripts.make_datum .runtime/datum-new
python -m scripts.check_datum
python -m pytest -q tests/test_registration.py tests/test_datum.py tests/test_datum_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_datum_journey
python -m scripts.profile_datum --output .runtime/datum-sample.json
$env:CAD_LINUX_TEST='1'
$env:CAD_LINUX_IMAGE='cad-design-workbench:v030'
python -m pytest -q tests/test_linux.py
```

仓库内的原始 STEP 与归档仅用于合成例子。独立核对器从文本重读单环平面件，核对顶点、直边、法向、总装坐标、历史与上游几何。该工具不接受任意客户交换文件。

### V0.29　调查现场边界、复验和换件

[试用路径](PASSAGE.md) · [几何与权限](decisions/ADR-0025.md) · [留样与计时](evidence/EV-0066.md)

沿用下文的定位接手与托架接口。工程师已经有一套在当前工位复验的双点定位和允许使用的托架条件。页面从托架结果进入，或使用下面的接手接口。服务只接受同一工位和可重算的方案。工程路径前缀为 `/api/projects/support/incoming/joint`，合成练习为 `/api/practice`。POST 均沿用 `X-Cad-Intent: local-workbench`。

**分析**　向前缀加 `/passage` 发送原始 STEP 字节。Content-Type 为 `application/octet-stream`，需有准确的 Content-Length，不接受压缩。单件 1 到 2,097,152 字节。头 `X-Cad-Placement` 用 ASCII 编码的 JSON，非 ASCII 需转义，最长 4096 字符。前端示例见 [passageData.ts](../web/src/passageData.ts)。以下三个摘要占位符需替换为 64 位小写十六进制值。

```json
{
  "source": "<定位接手返回的 source>",
  "design": {"width":"","depth":"4.5","side":"18","top":"53","owner":"工装 T21"},
  "parent":"<原托架 plan.preview>",
  "pose":{"base":1,"sha256":"<STEP 原始字节 SHA-256>","x":47,"y":13.35,"z":19,"rx":0,"ry":0,"rz":0},
  "owner":"总装","edition":"R1",
  "instruction":"不动横梁和原孔组，怎样让工装退出",
  "locked":false,"clearance":"0.1","manual":""
}
```

- `pose.base` 是工位修订号，姿态按固定轴 X、Y、Z 依次旋转后平移。平移和角度用 JSON 数字，分别限 ±1000 mm 与 ±360°。边界来源、版次必填，分别最多 64、32 个字符，禁止路径或密钥。尺寸是十进制字符串，净空 0.01 至 2，最多两位小数。手调在当前 minWidth 与原宽之间，最多一位小数。锁定与只检查均禁止手调。
- 受限委托不超过 96 字，忽略普通空格、中文句号、中英文问号和逗号。只读组支持「只检查装卸」「只检查干涉」「检查退出路径」「只检查能否退出」。允许试宽组支持「不动横梁和原孔组，怎样让工装退出」「保持横梁不动怎样退出」「保留原孔组让托架避开横梁」「只改托翼宽度」「保持硬点让工装退出」。未识别的要求返回 422。
- `boundary` 含来件字节摘要、局部和总装范围、变换矩阵。范围的前后三元组是最小与最大坐标。矩阵按行列出 3×4，末行隐含 (0,0,0,1)。`before`、`after` 给出整体粗筛、分区扫掠、首触区间、静态复查位和端点。位移从当前阶段起点沿行进方向为正。状态有 clear、margin、contact、interference。分别表示计入预留后满足、仅余量不足、公称接触、公称干涉。
- `advice` 为 keep、resize、blocked 或 review。`search` 是试宽记录，`proposed` 为自动最大可行值或空，`candidate` 是本次实际试案。手调时以后者为准。`negotiate` 如存在，给出总装 Y 方向的充分让位参考和上一档阻碍。单位 mm。正负号直接表示方向。此接口只证明限定的运动，未复验上游和固定对象。响应还含本次 `preview` 与用于显示的边界网格。
- 外来文件仅写入独立临时目录。共享单个外来件复核槽，独立子进程不继承服务凭据，单次上限 24 秒，输出限 8 MiB，显示限 8 万三角形。导入继承既有单位与拓扑限制。该机制用于受控环境的资源限制，不能替代外部文件的来源审查。

**复验**　同一地址和 STEP 字节，在原头对象中增加 `"run":{"preview":"<本次边界分析摘要>","confirmed":true,"trial":true,"grip":true}`。重新生成候选并核查最终实体。只检查委托不允许复验。成功沿用托架结果字段，再加 `passage` 和 UTF-8 文本 `ticket`。ZIP 的 `passage.json` 绑定运动、上游、通道及条件，`reopen.json` 只含输入、原定位记录、前次回执引用和校验。包内不携带来件 STEP。错误状态包括 403 缺意图、413 文件长度、415 传输类型、422 输入或几何不满足、409 版本或确认不一致。后台忙时返回可重试提示。服务恢复前，旧版页面可能需要刷新才能识别新入口。

**重开**　向前缀加 `/passage/open` 发送 JSON，含与 `/changes/open` 相同的 `parent` 对象、`confirmed:true` 与 `ticket` 文本，文件上限 48 KiB。接手页解析内层定位记录，服务重新校验整个票据与原工位。返回 session、plan、request、reference。没有现场网格和旧放行。重选来件后再分析。只保留小型接手上下文，不缓存外来几何或放行结论。切换服务进程或来源过期后需重开。服务端允许显式提交其他来件的新分析，交互端默认核对旧摘要并要求明确换件。

**重现**　在项目虚拟环境和既有授权依赖中执行。样件及计时输出都写入新的本地位置。计时脚本需先启动本机 7310 工作台。浏览器与 Linux 测试使用临时隔离数据库和桶，此版本使用 v029 镜像。当前换容器测试跟随最新版本。较重测试分组或串行运行。

```powershell
npm.cmd --prefix web test
npm.cmd --prefix web run build
python -m scripts.check_passage
python -m scripts.make_passage .runtime/passages-new
python -m pytest -q tests/test_passage.py tests/test_passage_evidence.py
python -m scripts.profile_passage --output .runtime/passage-timing.json
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_passage_journey
$env:CAD_LINUX_TEST='1'
python -m pytest -q tests/test_linux.py
```

### V0.28　可拆托架、夹持与交接

[操作](SADDLE.md) · [几何与动作](decisions/ADR-0024.md) · [实测](evidence/EV-0065.md)

先通过下节的接手接口复验初版或修订版，取得 source。使用 POST，沿用相同意图头。练习路径 `/api/practice/saddle`，工程路径 `/api/projects/support/incoming/joint/saddle`。

```json
{
  "source": "<已复验的 64 位 source>",
  "design": {"width":"","depth":"4.5","side":"18","top":"53","owner":"工装 T21"}
}
```

1. width 为沿 Y 总宽 16 至 40，留空采用整毫米建议。depth 为 X 厚度 3 至 8。side 是 Y 绝对值上限，top 是 Z 上限，各 1 至 99，四个数用 mm 的十进制字符串，最多一位小数。owner 是外部占用与工艺来源，缺失时仅预览。响应给出旧版推算依据 initial、继承项 control、剩余边距 edge、退出后余量 reserve、阻断项 issues、预览摘要 preview。输入无效 422，来源失效或跨工程 409，意图头错误 403。输入暂停约 140 ms 后自动请求，拖动作条不请求。
2. 确认时保持输入不变，加同层 run 对象。传回 preview 以及均为 true 的 confirmed、trial、grip。请求回到原工位逐版复验，在最后一次定位核查进程中同时读托架 STEP。复用的是本次计算中的实体和测量依据。占用其它工位复验、旧 preview 或工位已换版返回 409。确认不完整、超界或核查失败禁止下载。停止等待会取消前端请求，后台可能继续完成只读核查。
3. 通过时 state 为 conditional。archive 是 Base64 ZIP，sha256 覆盖 ZIP 原字节。沿用原定位包成员，额外包含 `saddle.sc`、`saddle.step`、`saddle-seed.json` 与 `saddle.json`。最后一项记录原件摘要、总装矩阵、外部工具盒、七阶段、量测结果和未证项。上版 `change.json` 可恢复定位来源，托架参数按 plan.inputs 手动恢复。只在应用自行生成的原生件上改参数，不执行外部脚本。
4. 计时脚本需先启动本机 7310 工作台，输出文件必须尚不存在。读回脚本只针对留样，使用标准库检查冻结输入、原始件、坐标、动作与测量。站内 OCCT 读回另有独立进程。两者都不会签发工艺许可。该版曾使用 v028 镜像，当前换容器测试已随最新版本更新。全量测试耗时较长，优先串行或分组运行，避免高负载干扰工位等待时间。

```powershell
npm.cmd --prefix web run build
npm.cmd --prefix web test
python -m scripts.check_saddle
python -m scripts.profile_saddle --output .runtime/saddle-local.json
python -m pytest -q tests/test_saddle.py tests/test_saddle_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_saddle_journey
$env:CAD_LINUX_TEST='1'
python -m pytest -q tests/test_linux.py
```

### V0.27　定位接手与逐版复验

[操作](CHANGES.md) · [设计计算](decisions/ADR-0023.md) · [实测](evidence/EV-0064.md)

变更根路径取 `/api/practice/changes` 或 `/api/projects/support/incoming/joint/changes`。每次均以 JSON 发送 POST 并带 `X-Cad-Intent: local-workbench`。以下字段大小写与代码一致。

1. 在根路径后加 `/open`。发送当前性能父案 parent、严格布尔 confirmed 和 record。parent 必须由同入口现有工位选择提供。刚核查的定位通过 source、setup 和 receipt 在原服务进程恢复。旧包在浏览器本地读取原始 decision 和 setting 两份 JSON，仅提取受限输入与摘要。新版只需要 `cad-design/change-1` 记录。重建通过后返回 source、原样下载文本 record、当前约束 control、带两块网格的 report、原装配网格 initial。重开不返回可下载副本。
2. 在根路径发送 source 与 action。instruction 是单项带单位的中文短句，owner 是要求来源，lockLand 和 lockSpacing 为严格布尔。manual 可填手调尺寸字符串，veto 取空串、reuse、process 或 pending。收到 outcome 为 keep、reshape、move 或 stop。preview 只绑定本提案，含原回执和上一版摘要。服务以进程内最近 16 个已接手的输入重算，不接收客户端几何判定。
3. 传回相同 source 和 action，加 run，含 preview、confirmed、preload、trial。三个布尔值必须同时为 true。服务从源工位开始逐代复验，再改当前副本。仅复验成功返回 report.archive 和 report.sha256。下载 change.json 时使用原样文本，不能用浏览器重新序列化替代。保存原版本可以从原版再次分支。
4. 形式或许可无效返回 422。意图头不符返回 403。原工位改变、回执不符、来源消失或正在核算返回 409。用户选择「停止等待」后前端忽略迟到响应。报错保留原记录，不能把旧确认沿用到新提案。一次接手最多 8 个已确认更新，达到上限后可只读复验。

```powershell
npm.cmd --prefix web run build
npm.cmd --prefix web test
python -m scripts.check_changes
python -m pytest -q tests/test_changes.py tests/test_change_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_change_journey tests/test_support_browser.py::test_joint_journey
python -m scripts.profile_changes --output .runtime/change-local.json
$env:CAD_LINUX_TEST='1'
python -m pytest -q tests/test_linux.py
```

读回检查只需 Python 标准库和仓库内留样。其余命令按本页配置 CLI、依赖和隔离服务。profile 要求本机 7310 服务已启动，目标文件尚不存在。该版使用 v027 镜像并真实更换容器，当前测试已随最新版本更新。大范围并发测试时建议分开做人工等待计时。

### V0.26　从保持方案派生可拆定位试算

[工程操作](LOCATOR.md) · [计算边界](decisions/ADR-0022.md) · [证据与局限](evidence/EV-0063.md)

练习入口为 `POST /api/practice/locator`，项目为 `POST /api/projects/support/incoming/joint/locator`。两者要求 `Content-Type: application/json` 和 `X-Cad-Intent: local-workbench`。由同一服务进程完成一次上游性能复验，取该次的 sha256 作为 source。不要把上游 JSON、路径、STEP 或压缩包作为请求传入。

1. 首次发送 source 和 setup。setup.permission 取 review、removable 或 modify。review 仅分析，modify 指向上游，只有 removable 可进入本分支重建。authority 表示临时占用许可，setup.source 表示能力来源。两者为最多 64 字符的短标签，受原有标签校验约束。space 为临时 X 上界，0 至 99 mm，最多两位小数。spacing 留空自动取值或填 8 至 32，land 取 4 至 10，均最多一位小数。method 取 stock 或 matched。transfer 仅配作计算使用。grind、seat、shift 分别是加工、贴合、紧固及撤离的偏差。四个误差各 0 至 1 mm，最多四位小数。均为十进制字符串，缺项不能推断为零。
2. 响应含 preview、basis、origins、blocks、issues、budget、bound、capacity、minSpacing、maxSpacing 和 advice。blocks 非空禁止执行。issues 非空可做诊断重建，不能下载。bound 是工艺预算给定时的保持上界，rawBound 仅用原始尺寸项作对照。advice 为 keep、pair 或 hold。仅从当前工位和当前通过的选案取数。分析不触发实体求解。
3. 保留原参数，另传 run，含 preview 和三项严格布尔 confirmed、trial、preload。前两项必须明确为 true。preload 为 false 时只诊断。只有 conditional 附带 archive 和 sha256，分别为 Base64 ZIP 和解码后字节的摘要。review 保留未证或超限项，fail 表示实体冲突。运行时的 meshes 不写进交接记录。冲突、重启后失去来源、工位变更或已有复验在运行返回 409。请求、输入或确认无效返回 422。缺本机意图头返回 403。
4. `setting.json` 用 receipt 核对除 receipt 外的规范 JSON，`plan.preview` 同理。保留原始字节，排序和浮点序列化不可改写。包中 manifest.json 为另外九项的 SHA-256。安装件与基座保留原局部坐标。只可在应用内根据原始委托重新生成，没有导入定位 ZIP 后执行脚本的入口。

在已配置开发依赖和 SolidCraft 的环境执行以下命令。读回使用标准库，仅读取已知的四份公开样本。浏览器测试要求已构建 UI，计时要求本机服务已启动且指定的输出文件不存在。最后两行另需本地 v026 Linux 镜像。

```powershell
npm.cmd --prefix web run build
npm.cmd --prefix web test
python -m scripts.check_locator
python -m pytest -q tests/test_launcher.py tests/test_locator.py tests/test_locator_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_locator_journey tests/test_support_browser.py::test_joint_journey
python -m scripts.profile_locator --output .runtime/locator-local.json
$env:CAD_LINUX_TEST='1'
python -m pytest -q tests/test_linux.py
```

Linux 隔离重开和 Windows 启动器对临时容器共用 `loopback_port`。按容器 ID 核对 7310/tcp 或 5432/tcp。Docker 还未发布绑定时最多查 12 次，间隔 0.25 秒。非回环、多绑定、格式错误或端口不合法立即失败。仍保留 HTTP 就绪检查和换容器后拒绝旧来源的断言。

### V0.25　性能委托、条件反求与复验

[操作](PERFORMANCE.md) · [许可与计算](decisions/ADR-0021.md) · [状态机与服务](../server/performance.py) · [整句解析与反求](../server/performance_plan.py) · [比较](../web/src/Performance.tsx) · [读回](../web/src/performanceData.ts) · [实测](evidence/EV-0062.md)

两个入口分别在 `/api/practice/performance` 和 `/api/projects/support/incoming/joint/performance`。沿用工作台意图头，POST 只读。练习的 parent 使用原装入核查请求。预选时 confirmed 为 false 且不传 expected，复算旧连接时为 true 并传旧回执。项目 parent 使用当前连接的导出参数。输入、输出都不新增持久化字段。

1. 传 parent 和 brief。brief 含 instruction、可选 point、kind、owner、process、travel、yaw、bestX、bestYaw、guard、rejected 与 objections。尺寸按十进制字符串传入，不接受非数、负数、科学计数或默认推断的量程目标。响应 params.needs 非空代表需补项，不读取 rows。完整响应包含预估摘要 preview、候选 rows、单项极限 limits、可能为空的 suggested。偏差、转角、目标和预留在 params、rows 与 limits 中为万分之一单位格点，proof、gap、spare 与三维视图为 mm 或度。
2. 传回相同 parent 和 brief，追加 run，包含 preview、key、confirmed、trial。原样保持用 keep，收紧 X 用 x，转角用 yaw，共同调整用 pair。可选 expected 校验原文件 SHA-256。study 只证明所选条件，record 为原始 UTF-8 JSON 文本，sha256 对应下载字节。从 JSON 重建对象再序列化会破坏一致性。
3. 看[接口测试](../tests/test_performance.py)和[浏览器操作](../tests/test_support_browser.py)。403 拒绝非工作台请求，422 拒绝无权、矛盾或无依据条件，409 表示忙、版本冲突或复验不一致。前端取消不杀几何进程。不能将主动取消、网络超时或工艺证据未知标为不通过或通过。

在已配置的开发环境运行以下命令。最后一条另需启动本机服务并指定未占用的输出文件。

```powershell
python -m scripts.check_performance
python -m pytest -q tests/test_performance.py tests/test_performance_evidence.py
npm.cmd --prefix web test
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_performance_journey tests/test_support_browser.py::test_joint_journey
python -m scripts.profile_performance --output .runtime/decision-profile.json
```

标准库校验器仅重算公开 M12 样本，不是任意工程的文件认证器。证据不含客户工程、凭证或模型服务请求。若修改了姿态定义、来源或摘要规则，保留原样本，增加新版本实测和兼容性测试。

### V0.24　装入后的姿态核查

[操作](ATTITUDE.md) · [依据与判定](decisions/ADR-0020.md) · [验收边界](changes/CHG-0048.md) · [实测](evidence/EV-0061.md)

应用版本 0.24.0。未修改数据库、已有交付包或浏览器练习索引。练习 GET 额外返回原安装偏差上限 `mount`。下列两个 POST 共享 `control`，都使用现有本地来源限制与请求头 `X-Cad-Intent: local-workbench`。不接受另传模型、投影矩阵、执行脚本或指向本机文件的路径。

| 入口 | parent | 从哪里取得上游 |
|---|---|---|
| `/api/practice/attitude` | 原 `/api/practice/check` 请求，必填 `expected` 为通过记录的 receipt | 练习六份固定输入、规范化委托、preview、pitch、driver 和 confirmed |
| `/api/projects/support/incoming/joint/attitude` | 原连接的 request 和 receipt，与连接导出请求相同 | 回查原评估、分工、边界、基座姿态、尺寸链、连接版本与授权。仅当前修订 |

最小试算条件使用十进制字符串，`budget` 是附加余量的来源，`reserve` 是单端余量。输入空白不表示零。对照实现 [attitude.py](../server/attitude.py)。

```json
{
  "datum": "pattern-midpoint",
  "kind": "trial",
  "source": "定位试算 L01",
  "travel": "0.04",
  "yaw": "0.24",
  "reserve": "0.24",
  "budget": "量程试算 M01",
  "confirmed": true,
  "compare": true
}
```

- `kind` 取 trial 或 declared，后者表示使用者声称有给定依据。切换类别须重填条件。未同意独立组合、父回执缺失、越过原安装偏差、只换工具却请求比较孔距均不能通过。未获准改连接时原有只查入口仍可用。服务以进程内互斥限制同时执行的姿态核查，不提供持久队列。
- 200 响应的 `state` 为 pass、fail 或 review。读取 `reasons`、`pending` 和 `proof`，不能只看 HTTP 成功。矩阵按行保存三行四列的刚体变换。显示网格已经在公称总装坐标，只有 head、carrier 要施加 `proof.frames[i].matrix`。同帧的两条射线已是最终总装坐标。视图和点选不重新请求几何。
- `proof.points[j].worst` 指向本点的最小余量姿态。`proof.critical` 指向全局控制点。`options` 的 cap 为带原安装偏差上限的标量筛选值或 null，不是新零件已通过核查。完整记录格式为 `cad-design/held-sight-1`。`record` 是 [JSON 原始下载文本](evidence/data/v024/held-sight.json)，不能通过 JS 解析再序列化替换。回执的哈希契约见 ADR-0020。
- 原有来源防护拒绝为 403，错版、原回执不匹配、核查忙碌或几何证明缺项为 409，未确认、越界及几何不适用为 422。浏览器停止等待只放弃该次结果。后台可能尚在复算，不能据此认定已释放计算资源。
- 项目姿态仅在本机评估。导出文件可能带有来源代号、局部尺寸与回执，应作为相应项目的受控材料。样本脚本只接受本仓库的固定合成案例。

以下在 Windows 已配置开发依赖和 CLI 的环境运行。前端与服务使用同一源码版本。profile 命令要求 7310 服务已启动，目标文件必须不存在。CPU 回退测试、软件 WebGL 和计时条件详见实测。

```powershell
npm.cmd --prefix web run build
npm.cmd --prefix web test
python -m scripts.check_practice
python -m scripts.check_attitude
python -m pytest -q tests/test_attitude.py tests/test_attitude_evidence.py
$env:CAD_BROWSER_TEST='1'
python -m pytest -q tests/test_support_browser.py::test_attitude_journey tests/test_support_browser.py::test_joint_journey
python -m scripts.profile_practice --attitude --output .runtime/attitude-local.json
$env:CAD_LINUX_TEST='1'
python -m pytest -q tests/test_linux.py
```

仅最后两行用到预先构建的 Linux 0.24.0 运行镜像。测试隔离创建 PostgreSQL 与对象存储，核对重启前后的同一练习回执、项目换版拒绝及历史连接包重开。默认标签为 cad-design-workbench:v024。离线 QA 使用本机已核验的上版依赖和几何程序，在隔离构建上下文内复制本轮服务和新前端。外网从空缓存构建须按前文另验。
