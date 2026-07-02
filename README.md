# 能良电商 AI 中台复刻

> 复刻能良电商核心 AI 中台能力，采用**类 Claude Code 的 Agent Loop 架构**。
> 编排框架：[PocketFlow](https://github.com/The-Pocket/PocketFlow)（100 行图编排框架）。
> 架构采用**混合方案**：业务可变能力用 **Skill（markdown）**，稳定引擎与安全边界用**代码节点强制**。

详见 [`能良电商AI中台复刻-开发计划.md`](./能良电商AI中台复刻-开发计划.md)。

## 当前状态：Phase 3 ✅ 数据查询 Text2SQL

- [x] Phase 0：环境与脚手架
- [x] Phase 1：Agent Loop 内核（混合方案）
- [x] Phase 2：知识库与 RAG
- [x] Phase 3：数据查询 Text2SQL（稳定引擎层，代码节点）
  - SQLite 示例经营库（商品/库存/订单/退款）+ 指标口径层元数据
  - SQL 安全校验：仅 SELECT + 表白名单 + 禁写函数 + 强制 LIMIT + 禁多语句
  - Text2SQL 节点：NL→SQL + 自愈循环（失败→修正→重试）
  - query_data 工具接入 Agent Loop（只读，auto 免确认）
  - data-query skill 引导
  - 评测：查询准确率 + 自愈成功 + 写操作 100% 拦截
  - 真实 glm-5.2 验证：自主生成 SQL 查询，结果含数据来源与口径说明

## Text2SQL 使用

```bash
# 初始化示例数据库
python -m app.sql.schema

# 数据查询 demo
python flow_sql.py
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
