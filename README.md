# TripMind（行知）第一阶段

一个可本地运行的旅行对话助手。它使用 FastAPI、LangGraph、Pydantic、SQLAlchemy 与 SQLite，完成需求提取、意图自适应回答、轻量参考方案、增量修改和会话持久化。当前只面向国内单城市、1～5 天旅行；可以给出未经实时核验的参考思路，但不会查询或编造天气、票务、临时开放、精确路线或预订结果。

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

- `POST /api/sessions`
- `GET /api/sessions?limit=50&offset=0`
- `GET /api/sessions/{session_id}`
- `GET /api/sessions/{session_id}/messages`
- `POST /api/sessions/{session_id}/messages`
- `GET /health`

消息提交接受 UUID `request_id`（幂等键）与可选 `expected_version`（乐观并发控制）。同进程内还按会话串行处理。需求快照按版本保留；消息与最新需求在同一事务中提交。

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

- 不调用地图、天气、地点、搜索或预订接口。
- 不生成声称已经核验可执行的正式行程；只提供明确标注、可对话调整的参考方案。
- 不安装 Redis、Celery、向量数据库、RAG 或地图 SDK。
- 不提供后台任务、SSE、登录、权限隔离或行程版本恢复。
- mock 提取器只用于本地演示和确定性测试；真实接口失败时不会自动降级并伪装成功。
