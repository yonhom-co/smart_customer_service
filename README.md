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
  - 二级路由：SkillRouter 先判意图域(customer/data/flow)再选 skill，解决 skill 爆炸
  - skill 加 domain 字段分组（customer/data/flow）
  - 客服 Guardrail：敏感话题/非业务问题拦截转人工（纯规则，0 LLM 调用）
  - FastAPI + SSE 流式：/chat 流式返回步骤事件+最终回复逐字，/health /skills 端点
  - AnthropicLLM.stream() 流式 token
  - 真实验证：二级路由正确判域(data)+选skill；Guardrail 拦截敏感(0 API)

## Text2SQL 使用

```bash
# 初始化示例数据库
python -m app.sql.schema

# 数据查询 demo
python flow_sql.py
```

## Web 服务（SSE 流式）

```bash
# 启动 FastAPI 服务
python -m app.web.app
# 或 uvicorn app.web.app:app --reload

# 健康检查
curl http://localhost:8000/health

# 列出 skill
curl http://localhost:8000/skills

# 流式对话（SSE）
curl -X POST http://localhost:8000/chat -H "Content-Type: application/json" \
  -d '{"message":"各品类销量多少"}'
```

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
