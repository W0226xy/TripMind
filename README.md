# TripMind（行知）第二阶段

一个可本地运行的旅行对话助手，使用 FastAPI、LangGraph、Pydantic、SQLAlchemy 与 SQLite，支持需求提取、参考方案、增量修改、会话持久化，以及地点、路线、天气和公开信息查询。当前面向国内单城市、1～5 天旅行；参考方案仍未经过完整调度和可行性验证。

## 快速启动（Windows PowerShell）

需要 Python 3.11～3.14 与 [uv](https://docs.astral.sh/uv/)。项目默认显式启用确定性 mock 模式，不需要密钥：

```powershell
uv sync
Copy-Item .env.example .env
uv run uvicorn tripmind.main:app --host 127.0.0.1 --port 8000
```

另开一个 PowerShell 窗口启动 React 开发服务器：

```powershell
Set-Location apps/web
pnpm install
pnpm dev
```

访问 <http://127.0.0.1:5173>。Vite 会把 `/api` 和 `/health` 代理到 `127.0.0.1:8000`。数据库表在后端启动时自动初始化，默认数据库为 `tripmind.db`。

生产构建后也可以只由 FastAPI 提供前端文件：

```powershell
Set-Location apps/web
pnpm build
Set-Location ../..
uv run uvicorn tripmind.main:app --host 127.0.0.1 --port 8000
```

此时访问 <http://127.0.0.1:8000>。也可使用 `uv run python main.py` 启动后端。

真实 OpenAI 兼容接口模式需在 `.env` 中设置：

```dotenv
TRIPMIND_LLM_MODE=openai
TRIPMIND_OPENAI_API_KEY=your-key
TRIPMIND_OPENAI_BASE_URL=https://your-provider.example/v1
TRIPMIND_OPENAI_MODEL=your-model
TRIPMIND_OPENAI_STRICT_SCHEMA=false
```

默认使用兼容性更好的非严格 JSON Schema 输出，再由本地 Pydantic 完整校验。只有确认服务支持 OpenAI 严格结构化输出且 Schema 满足其严格子集时，才启用 `TRIPMIND_OPENAI_STRICT_SCHEMA=true`。接口调用失败或输出不符合结构时返回 502，不会偷偷回退到 mock。不要提交 `.env`。

## 测试

```powershell
uv sync --dev
uv run pytest
```

前端类型检查和生产构建：

```powershell
Set-Location apps/web
pnpm typecheck
pnpm build
```

## 结构

第一阶段采用紧凑的单包结构，每个模块对应一个明确职责。当前没有为了未来功能预建空的 `planning`、`tools`、`knowledge` 或 `worker` 包；当相应阶段开始且模块数量增长后，再在保持公开接口稳定的前提下拆分子包。

- `src/tripmind/main.py`：应用工厂、API、错误映射和生产前端托管
- `src/tripmind/schemas.py`：HTTP 请求与响应模型
- `src/tripmind/graph.py`：LangGraph 短期请求工作流
- `src/tripmind/domain.py`：领域模型和 typed patch
- `src/tripmind/requirements.py`：需求原子合并、校验、就绪规则与追问策略
- `src/tripmind/llm.py`：mock 与 OpenAI 兼容适配器
- `src/tripmind/service.py`：会话用例、事务边界、幂等和并发控制
- `src/tripmind/db.py`：SQLAlchemy 模型、连接配置与持久化查询
- `apps/web/src/api/`：统一的前端 API 客户端、超时和错误处理
- `apps/web/src/components/`：会话侧栏、消息区、输入区和旅行需求面板
- `apps/web/src/App.tsx`：会话恢复、切换、发送、幂等重试和 URL 状态协调
- `tests/`：核心行为与 API 测试

依赖方向保持为：API 调用业务服务，业务服务调用 LangGraph 和持久化层。LangGraph 采用 `decide → merge → assess → respond`：一次模型调用同时决定响应策略、提取 typed patch、生成自然回复和可选参考方案；程序随后原子合并明确需求，并独立判断当前回答是否真的需要澄清。数据库中的 `SessionRecord`、`Message`、`RequirementVersion` 和轻量 `ReferencePlan` 是长期状态的权威来源，LangGraph 状态仅存在于单次请求中。

## API

## 第二阶段工具配置与数据边界

供应商申请入口：[高德控制台](https://console.amap.com/dev/key/app)、[Tavily](https://app.tavily.com/)。高德需要 Web 服务类型 Key，并确认账号开通了所需接口权限及额度。

```dotenv
TRIPMIND_TOOLS_MODE=real
TRIPMIND_AMAP_API_KEY=your-web-service-key
TRIPMIND_TAVILY_API_KEY=your-tavily-key
```

LLM 与工具模式独立。无密钥演示请明确设置 `TRIPMIND_LLM_MODE=mock` 和 `TRIPMIND_TOOLS_MODE=mock`；所有工具替身结果标记“演示数据”。真实工具模式缺少 Key 返回 unavailable，不自动降级。新增配置全部列于 `.env.example`，修改后重启服务。现有 PowerShell 启动及测试命令保持不变。

`tools.py` 隔离供应商适配、类型、缓存与结果格式化。决策结果新增 `tool_queries`（最多3个）；图按参数检查、地点搜索、候选确认、路线查询的依赖顺序执行，每轮最多8次逻辑查询。请求超时默认8秒，仅网络错误重试一次，全局同时最多4个工具请求。成功结果按参数缓存，容量128；地点3600秒、路线120秒、天气300秒、搜索600秒，TTL可配置。失败不缓存。缓存为每进程独立缓存。

实现依据：[高德官方 MCP 快速接入](https://lbs.amap.com/api/mcp-server/gettingstarted)、[Tavily 官方 MCP](https://github.com/tavily-ai/tavily-mcp)、[官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk)。已移除高德/Tavily业务 HTTP 客户端。使用 MCP initialize → tools/list → tools/call；结果按业务结构归一化。路线仍以米和秒展示，天气只展示服务实际返回的日期。

消息响应及历史消息新增可选 `tool_results`：status、data、source、source_url、queried_at、cached、demo、notes。旧消息默认空列表；SQLite 启动自动添加 revision 和 tool_context_json 字段（升级前建议备份数据库）。候选选择按钮填入输入框，用户确认发送；确认的地点支持“从那里去…”引用。候选结果不自动成为必去地点。

来源显示原查询时间，缓存命中不冒充新查询。搜索结果属于未核验的摘要，保留标题、URL、可用发布时间；未知时间和有效性明确提示。搜索追加“官方”检索词，但不把搜索排名当成官方认证。当前没有通用页面提取，不抓取来源 URL；仅允许安全 HTTP(S) 链接。外部摘要只进入结果格式化，永不作为模型指令。路线和天气来自查询条件下的供应商估计，不保证预约余量或行程可执行性。

新增离线测试使用 httpx.MockTransport，不依赖公网或真实密钥。本轮使用当前配置尝试真实 MCP 联调，高德返回超时，Tavily 返回连接失败，未取得真实结果；真实模型配置沿用第一阶段。后续仍需账号权限、额度及实际城市数据联调。多日调度、预算优化、地图、RAG、票务预订仍留在后续阶段。

## 接口列表

第二阶段流程为 `decide → merge → assess → tools → respond`。不需要外部数据时直接使用首轮回复；存在成功工具结果时，真实模型额外调用一次，基于结构化证据组织自然回答，并由程序附加证据清单。mock 使用确定性证据格式化。工具结果不直接放入系统指令；实时库存仍无法通过公开摘要确认。当前查询按依赖顺序串行执行，未做独立查询并发优化。

本轮验证结果见下方 MCP 验证记录。

- `POST /api/sessions`
- `GET /api/sessions?limit=50&offset=0`
- `GET /api/sessions/{session_id}`
- `GET /api/sessions/{session_id}/messages`
- `POST /api/sessions/{session_id}/messages`
- `GET /health`

消息提交接受 UUID `request_id`（幂等键）与可选 `expected_version`（需求版本）。同进程内按会话串行处理；独立的数据库 `revision` 覆盖每一轮消息，在写入前原子比较更新，跨进程竞争失败返回 409；同一 request_id 已完成则直接返回已保存响应。需求、工具上下文、消息在同一事务提交。多进程仍可能重复查询外部供应商，但不会静默覆盖会话。SQLite 适用于本地单用户、小规模多进程；生产部署需迁移 PostgreSQL 和正式迁移工具。

真实模型默认最多等待 90 秒（可通过 `TRIPMIND_LLM_TIMEOUT_SECONDS` 调整）。前端为消息生成保留 120 秒，普通读取仍采用 30 秒快速超时；若消息请求在网络层超时，页面会在约 10 秒的恢复窗口内使用原 `request_id` 轮询已提交结果。手动重试同样复用该 ID，不会重复追加消息。

## 数据语义和边界

日期、预算和交通分别保存 `unknown`、`known`、`unspecified`，所以“还不知道”不会与空列表或零混淆。人数组成必须明确；“一家三口”只记录总数并继续追问。每人预算会继续询问整次旅行所有人的总预算。歧义日期只作为待确认项展示。

`Session` 表示一次持续的规划对话，`Message` 表示其中的消息，`TravelRequirements` 只保存用户明确确认的事实。`ReferencePlan` 单独保存按天组织的参考方案、临时假设、来源 request_id 和 `reference_only` 状态；它不是经过工具验证的正式 `Itinerary`。需求的 `ready` 只保留为资料完整度，不再决定当前问题能否回答。`Place`、正式 `Itinerary`、`ItineraryVersion`、`Activity`、`Evidence` 和 `PlanningTask` 尚未实现。

每轮响应还分别返回：

- `response_strategy`：探索、咨询、参考规划、具体规划、修改、一般对话或工具受限。
- `answerable`：当前信息是否足以给出有用回答。
- `required_clarifications`：当前回答必须确认的问题，最多一个。
- `optional_fields`：以后可提高个性化程度、但不阻塞当前回答的信息。
- `reference_plan`：可对话调整但未经实时数据验证的参考方案。

这是本地单用户开发版本，没有登录和权限隔离。SQLite 连接由 `TRIPMIND_DATABASE_URL` 配置，为后续 PostgreSQL 迁移保留连接配置边界，但本阶段没有数据库迁移脚本。

## 完整项目路线

1. **当前阶段**：需求理解、多轮追问、需求修改、确认和会话持久化。
2. 接入地点、路线、天气及公开信息搜索工具，并保留来源和查询时间。
3. 实现多日行程生成、时间/预算/约束校验；随后加入带来源元数据的旅游知识 RAG。
4. 完善地图展示、行程管理、后台任务及 SSE 进度反馈。
5. 实现对话式局部重规划、行程版本、撤销和恢复。
6. 完善鉴权、测试与部署，并扩展自驾路线、停车场、充电站及沿途服务。

后续信息来源保持三条独立链路：路线耗时和天气等时效信息来自实时接口；景点介绍、预约指南、设施说明和官方资料进入可追溯的 RAG 知识库；时间安排、费用汇总和约束验证由程序计算。不会把所有外部数据都塞入向量库，也不会让模型补造未知信息。

## 当前明确不做

- 已支持地点、天气、路线和公开搜索；不提供预订或实时库存保证。
- 不生成声称已经核验可执行的正式行程；只提供明确标注、可对话调整的参考方案。
- 不安装 Redis、Celery、向量数据库、RAG 或地图 SDK。
- 不提供后台任务、SSE、登录、权限隔离或行程版本恢复。
- mock 提取器只用于本地演示和确定性测试；真实接口失败时不会自动降级并伪装成功。

## MCP 接入（替代原业务 HTTP 适配）

采用官方 `mcp==1.30.0`（依赖约束 >=1.26,<2），`jsonschema==4.26.0` 校验发现的 inputSchema。选用直接 SDK 是因为现有 LangGraph 只需要受控工具调用，无需额外 LangChain Agent 抽象；当前实际 LangGraph 为 1.2.24。运行 `uv sync` 安装锁定版本。

高德默认 Streamable HTTP：`https://mcp.amap.com/mcp`，后端单独读取 Key 并在连接时加入 key 查询参数。Tavily 默认 Streamable HTTP：`https://mcp.tavily.com/mcp/`，采用 Authorization Bearer。不要把带密钥 URL 填进环境变量或发到聊天。URL 配置拒绝查询参数、用户密码和片段；仅接受 HTTPS。保留 sse 传输选项供已确认支持的自建/兼容端点使用，默认官方端点不自动切换协议。

```dotenv
TRIPMIND_TOOLS_MODE=real
TRIPMIND_AMAP_API_KEY=your-key
TRIPMIND_TAVILY_API_KEY=your-key
TRIPMIND_AMAP_MCP_URL=https://mcp.amap.com/mcp
TRIPMIND_TAVILY_MCP_URL=https://mcp.tavily.com/mcp/
TRIPMIND_AMAP_MCP_TRANSPORT=streamable_http
TRIPMIND_TAVILY_MCP_TRANSPORT=streamable_http
TRIPMIND_AMAP_MCP_ENABLED=true
TRIPMIND_TAVILY_MCP_ENABLED=true
TRIPMIND_TOOL_TIMEOUT_SECONDS=8
TRIPMIND_TOOL_ROUND_TIMEOUT_SECONDS=45
```

后端 `mcp_client.py` 管理连接与协议，每次调用在同一异步任务内连接、初始化、分页发现、校验、调用、关闭；不跨任务共享 SDK 上下文，不在应用启动时强制连接，服务离线不妨碍普通对话。连接失败或超时最多重新建立连接一次，认证、参数和工具缺失不重试。每次重新发现工具，可适应服务端变化。服务端新增工具不自动授权。整轮包括依赖查询与答案生成限45秒；超时返回明确提示。

白名单映射：
- places → maps_text_search（keywords/city）
- nearby → maps_around_search（keywords/location/radius），坐标取自已确认地点
- detail → maps_search_detail（id）
- route → maps_direction_walking、maps_direction_driving、maps_direction_transit_integrated（origin/destination，公交另带city/cityd）
- weather → maps_weather（city），程序过滤目标日期
- search → tavily-search（query/max_results）

参数映射受运行时发现的工具 schema 校验，工具不存在返回 tool_missing，协议变化不静默调用。当前不启用 Tavily extract/map/crawl：摘要无法确定时请用户核对官方页面。SDK支持 structuredContent 或文本 JSON，非结构化文本返回 invalid_output，不让模型猜测结构。必要原始结果引用保存为 provider/tool/内容摘要哈希，不保存密钥或大段原始响应。

新增错误状态 not_configured、authentication_failed、connection_failed、tool_missing、tool_not_allowed、invalid_output；原有响应字段兼容，tool_results 增加 raw_reference。日志记录供应商、工具、错误分类，不打印连接 URL、密钥或异常堆栈；底层网络日志经过密钥/查询参数过滤。前端保持统一结果展示，不直连 MCP。

真实模式无密钥不会调用 mock。测试通过可注入 MCP 会话和官方 SDK 的内存 MCP Server 验证 initialize/list/call 协议，不依赖公网。检测到两项密钥配置后已进行最小远程 MCP 联调（高德查询拙政园、Tavily查询苏州博物馆预约）：高德在解析响应时出现错误并最终 timeout；Tavily 为 connection_failed。各自最多重试一次，未取得结果，demo=false，没有降级。尚未确认认证成功、真实结果形状和实际配额；需要继续排查网络/代理、密钥及服务权限。
最终离线验证：53项 pytest 通过；其中官方 SDK 内存 MCP Server 覆盖工具发现与实际协议调用。TypeScript 检查、Vite 生产构建、Python 编译检查通过。前端沿用第二阶段已验证的地点候选、路线和来源恢复界面；本轮未重复浏览器 UI 操作。

### 真实 MCP 返回兼容修复

高德关键词搜索可能只返回 POI ID、名称、地址和 typecode，不含坐标；路线计算前按 ID 调用 maps_search_detail 补齐可信坐标及真实城市。路线查询已允许跨城，实际结果以供应商支持能力为准。maps_weather 的 forecasts 支持官方 MCP 扁平每日列表，也兼容 casts 嵌套列表；缺日期时展示服务实际返回的日期范围，不再一律断言超出预测范围。“今天/明天”查询日期由后端时区确定。

同轮查询及结果去重，中文卡片状态替代技术枚举；真实模型正文不再追加重复的完整证据列表，来源及查询时间保留在卡片中。已保存旧消息正文保持原样，新请求应用修复。

更新验证：56项后端测试通过，TypeScript与生产构建通过。真实高德 MCP：扬州当天天气 success（1条），玄武湖详情 success（含坐标）。这两项通过不代表跨城路线、所有交通方式或 Tavily 均已完成真实联调。

### 跨城路线查询

路线查询不再限制起终点同城。ToolQuery 增加可选 origin_city、destination_city，各端分别检索地点；跨城公交按已解析地点城市传入 city/cityd。驾车、步行同样允许提交跨城查询，距离上限和覆盖范围由高德服务决定。无结果时提示本次接口无路线及可尝试的其他方式，不推断两地不可通行。跨城公共交通不保证列车班次、票价、余票或换乘可行性；旅行需求和参考多日行程的范围保持原有边界。

本次验证：60项后端测试通过，包含跨城步行、驾车、公交参数传递和无结果处理。跨城路线未执行真实供应商联调。

跨城真实结果解析修复：高德 MCP 路线可直接返回顶层 transits/paths，也可能包在 route 中，现已兼容两种结构。只有明确返回空路线列表才记为 empty；结构不识别记为 invalid_output。公交摘要提取步行指引、公交线路及站点、接口返回的城际段；未提供的距离保持未知，不推算补齐。真实复测扬州大学扬子津校区至南京城墙景区玄武门，业务适配层 success，返回2条公交方案及换乘摘要。最新后端测试64项通过。

