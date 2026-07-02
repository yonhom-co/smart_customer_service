# 能良电商 AI 中台复刻

> 复刻能良电商核心 AI 中台能力，采用**类 Claude Code 的 Agent Loop 架构**。
> 编排框架：[PocketFlow](https://github.com/The-Pocket/PocketFlow)（100 行图编排框架）。
> 架构采用**混合方案**：业务可变能力用 **Skill（markdown）**，稳定引擎与安全边界用**代码节点强制**。

详见 [`能良电商AI中台复刻-开发计划.md`](./能良电商AI中台复刻-开发计划.md)。

## 当前状态：Phase 3+ ✅ 数据查询 + 报表生成

- [x] Phase 0：环境与脚手架
- [x] Phase 1：Agent Loop 内核（混合方案）
- [x] Phase 2：知识库与 RAG
- [x] Phase 3：数据查询 Text2SQL
- [x] 报表生成扩展（C4 增量）
- [x] Phase 4：业务流程助手 + 人工确认边界（C5/C6）
- [x] Phase 5：多 Agent/监督路由 + 客服 Guardrail + 流式输出
- [x] Phase 6：评测体系与运营指标（C7）
- [x] Phase 7：安全权限收口与上线（C6 收口）
  - 权限与风险边界文档（docs/security-boundary.md）：三角色矩阵 + 风险分级
  - 全链路可观测性：audit 加 session_id 串联 + 落盘；/trace /roles /metrics 端点
  - Feature Flag：运行时开关 skill/工具，支持紧急下线与按角色灰度
  - 回滚预案 + 灰度发布策略（docs/rollback-and-release.md）
  - 上线 checklist + 培训文档（业务/运营/客服/运维）
  - 请求日志中间件 + 健康检查扩展

## Text2SQL 使用

```bash
# 初始化示例数据库
python -m app.sql.schema

# 数据查询 demo
python flow_sql.py
```

## 评测与指标

```bash
# 离线评测（全能力域，0 API）
python -m app.eval.cli eval

# 在线运营指标汇总
python -m app.eval.cli metrics

# LLM Judge 单条评分（调 API）
python -m app.eval.cli judge "手机能退货吗" "未激活可7天无理由..."
```

## Web 服务（异步 HITL）

```bash
python -m app.web.app
# 浏览器访问 http://localhost:8000
```

**异步 HITL 流程**（真实可用版）：
1. 用户发消息 → `/chat` 跑到高风险操作 → **暂停**，返回 `awaiting_confirmation`
2. 前端弹确认卡片 → 用户点批准/拒绝 → 调 `/pending/{id}/decide`
3. 后端注入决策恢复执行 → 返回结果

会话持久化（SQLite），跨请求/跨设备可恢复。

前端：对话区 + 步骤时间线 + HITL 确认卡片 + 角色切换 + skill 侧栏

API 端点：
- `GET /` 前端 · `POST /chat` 异步对话
- `GET /pending/{id}` 待确认项 · `POST /pending/{id}/decide` 决定
- `GET /sessions` 待确认会话列表（客服工作台）
- `GET /health` · `GET /skills` · `GET /roles` · `GET /metrics` · `GET /trace/{id}`

## 快速开始

```bash
# 1. 创建虚拟环境并安装依赖（用 uv，不用 base/pip）
uv sync                     # 按 pyproject.toml 复现 .venv
# 或仅装核心：uv pip install pocketflow pyyaml

# 2. 配置环境变量
cp .env.example .env        # 按需填 LLM_API_KEY；留空则自动 mock 模式

# 3. 运行 Hello Flow demo
python flow_demo.py

# 4. LLM 连通性自检
python -m app.llm.client    # 打印 health_check 结果

# 5. Skill 索引自检
python -c "from app.skills import load_skill_index; print(load_skill_index())"
```

> Phase 0 不接真实 LLM：未配 `LLM_API_KEY` 时自动走 mock 模式，连通性自检仍通过。真实 Provider 接入在 Phase 1。

## 目录结构

```
smart_customer_service/
├── app/                    # 源码
│   ├── config.py           # 配置加载（config.yaml + .env）
│   ├── llm/                # 统一 LLM 客户端（mock fallback）
│   ├── skills/             # Skill 加载器（业务可变层入口）
│   ├── nodes/              # PocketFlow 节点（Phase 1 填充）
│   ├── tools/              # ToolRegistry（Phase 1）
│   └── security/           # RiskGate 风险矩阵（Phase 1，代码强制层）
├── skills/                # skill markdown 文件（业务/运营自助迭代）
│   ├── _template.md        # skill 模板
│   └── README.md           # skill 编写规范
├── tests/                 # 测试
├── flow_demo.py            # Hello Flow demo
├── config.yaml            # 应用配置（运行时）
├── .env.example           # 环境变量模板（密钥）
├── pyproject.toml         # 依赖管理（uv）
└── 能良电商AI中台复刻-开发计划.md   # 开发计划（分阶段 + Gate）
```

## 混合方案分层

| 层 | 形态 | 承载 | 谁改 |
|---|---|---|---|
| 业务可变层 | `skills/*.md` | 客服/退款/改价等业务流程 | 业务/运营自助 |
| 稳定引擎层 | PocketFlow 节点 | Text2SQL/检索/工具/子流 | 研发 |
| 安全强制层 | 代码 RiskGate | 风险分级/权限/审计 | 研发（skill 绕不过） |

## 执行约定

- 分阶段推进，每阶段结束设 **Gate 确认检查点**，经确认后才进入下一阶段。
- Python 用 `uv` 管理 `.venv`，不污染全局；Git 版本控制，每阶段提交。
