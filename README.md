# TradeAI 企业试用版

TradeAI 是面向中小外贸团队的询盘、CRM、报价与销售跟进工作台。系统使用 FastAPI、React、PostgreSQL、LangGraph 和 RAG，将客户邮件转为结构化询盘，并在业务员审核后生成产品匹配、报价和英文回复。

> AI 输出仅供业务人员审核。系统不会自动发送邮件，也不承诺成交率、准确率或节省工时。

## 当前能力

- Gmail / Outlook OAuth 邮箱接入与邮件同步
- 按用户隔离的客户、询盘、产品、报价、销售任务、知识文档和审计日志
- PDF、DOCX、XLSX 真实解析、清洗、重叠切片和 Embedding
- 开发环境 Chroma、生产环境 PostgreSQL + pgvector
- 语义检索结果返回文件名、页码/Sheet、Chunk 原文和匹配分数
- `AI_MODE=mock` 的确定性本地 AI/Embedding
- `AI_MODE=real` 的 OpenAI 兼容结构化提取、客户摘要和邮件生成
- 规则驱动报价、历史报价分析与成交概率参考
- 报价版本、配置中心、导入导出、审计日志、Demo Reset 和 Onboarding
- Request ID、统一错误结构、上传校验、限流和安全响应头

## 架构

```mermaid
flowchart LR
    UI["React + TypeScript"] --> API["FastAPI + JWT"]
    API --> CRM["CRM / Inquiry / Quotation"]
    API --> WF["LangGraph Workflow"]
    WF --> LLM["Mock 或 OpenAI-compatible LLM"]
    WF --> RAG["RAG Service"]
    RAG --> Parser["PDF / DOCX / XLSX Parser"]
    Parser --> Embed["Deterministic 或 Real Embedding"]
    Embed --> Chroma["Chroma (开发)"]
    Embed --> PG["PostgreSQL + pgvector (生产)"]
    API --> Audit["Audit Logs"]
```

## 真实业务流程

```mermaid
flowchart TD
    Mail["客户邮件"] --> Inquiry["创建当前用户的客户与询盘"]
    Inquiry --> Analyze["结构化提取；缺失字段保持 null"]
    Analyze --> Search["按当前用户知识库做向量检索"]
    Search --> Sources["返回文档来源与匹配分数"]
    Sources --> Quote["规则计算报价，业务员审核"]
    Sources --> Reply["LLM 基于询盘与检索上下文生成草稿"]
    Quote --> CRM["保存报价、版本和审计记录"]
    Reply --> CRM
```

## Windows 本地启动

要求：Docker Desktop、WSL2、Git。

```powershell
cd C:\Users\topsun\Documents\github\TradeAI
.\scripts\setup_demo.ps1
```

打开 [http://localhost:8080](http://localhost:8080)。

演示账号（仅 `DEMO_MODE=true` 时自动创建）：

- 邮箱：`demo@tradeai.com`
- 密码：`demo123`

## Docker 启动

Mock AI 演示环境：

```bash
docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build -d
```

生产环境：

```bash
export POSTGRES_PASSWORD='replace-me'
export SECRET_KEY='replace-with-a-long-random-secret'
export ALLOWED_ORIGINS='https://tradeai.example.com'
export AI_MODE='real'
export OPENAI_API_KEY='...'
export OPENAI_BASE_URL='https://api.openai.com/v1'
export OPENAI_MODEL='gpt-4.1-mini'
export EMBEDDING_MODEL='text-embedding-3-small'
docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d
```

不得提交 `.env` 或真实 API Key。

## Mock 与 Real AI

### Mock 模式

```env
AI_MODE=mock
```

- 不调用外部模型
- 使用可复现的规则提取和确定性 Embedding
- 页面明确显示 `Mock AI`
- 未在原文出现的数量、材料、交期和国家返回 `null`

### Real 模式

```env
AI_MODE=real
LLM_PROVIDER=openai-compatible
OPENAI_API_KEY=...
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4.1-mini
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
```

模型超时、Key 错误、模型不可用、Embedding 维度不匹配或结构化输出校验失败会返回明确错误，不会回退为 Mock 成功结果。`GET /api/ai/status` 不返回 API Key。

## RAG 使用

1. 在“产品知识库”上传 PDF、DOCX 或 XLSX。
2. 可选填写/关联属于当前用户的产品编码。
3. 后端完成文本解析、清洗、Chunk 切分和 Embedding。
4. `POST /api/knowledge/search` 返回真实 Chunk、来源和余弦相似度。
5. 删除文档会级联删除数据库 Chunk，并同步删除 Chroma 向量。

知识库 API：

- `POST /api/knowledge/documents`
- `GET /api/knowledge/documents`
- `DELETE /api/knowledge/documents/{id}`
- `POST /api/knowledge/search`
- `GET /api/knowledge/stats`

所有接口均要求 JWT，并按当前用户隔离。

## 数据库迁移

本轮新增：

```text
backend/migrations/007_trial_readiness_hardening.sql
```

迁移内容：

- `products.owner_user_id`
- `knowledge_documents`
- `knowledge_chunks`
- pgvector 扩展和 `embedding_vector vector(1536)`
- 用户、文档、Chunk、产品索引及级联删除
- 旧产品归属回填

后端在 PostgreSQL 启动时先创建缺失表，再幂等执行 007。也可手动运行：

```bash
export PSQL_DATABASE_URL='postgresql://tradeai:password@localhost:5432/tradeai'
./scripts/migrate.sh
```

## Gmail / Outlook OAuth

需要分别在 Google Cloud Console 或 Microsoft Entra 注册 OAuth 应用，并配置：

```env
GMAIL_CLIENT_ID=
GMAIL_CLIENT_SECRET=
GMAIL_REDIRECT_URI=http://localhost:8080/api/email/oauth/gmail/callback
FRONTEND_URL=http://localhost:8080
OUTLOOK_CLIENT_ID=
OUTLOOK_CLIENT_SECRET=
OUTLOOK_TENANT=common
```

Gmail 本地试用配置：

1. 在 Google Cloud 创建项目并启用 Gmail API。
2. 在 Google Auth Platform 配置 OAuth consent screen。
3. Audience 选择 External / Testing，并把需要绑定的 Gmail 地址加入 Test users。
4. Data Access 增加 `https://www.googleapis.com/auth/gmail.readonly`。
5. 创建 Web application 类型的 OAuth Client。
6. Authorized redirect URI 必须填写
   `http://localhost:8080/api/email/oauth/gmail/callback`。
7. 将 Client ID 和 Client Secret 写入项目根目录 `.env`，重建容器。
8. 登录 TradeAI，打开“系统设置 → Gmail 邮箱接入 → 连接 Gmail”。

Testing 状态的授权会受到 Google 测试用户和授权有效期限制；面向外部企业正式发布
`gmail.readonly` 时需要按 Google 要求完成 OAuth 验证和相应安全评估。

未配置时环境状态条显示“邮箱未配置”。系统不会伪装邮箱已经连接。

### 邮箱自动化与 AI 重试

Docker 试用环境默认每 5 分钟执行一次增量邮箱同步，并在服务启动后立即运行一轮：

- 首次同步只读取最近 30 天的 INBOX 邮件；
- 使用确定性业务关键词和附件类型过滤非询盘邮件，不调用 LLM 做伪分类；
- 每轮最多对 5 封新询盘执行 AI 分析，避免模型限流拖垮邮箱同步；
- 模型限流或不可用时保留 `analysis_pending`，后台每轮最多重试 3 条；
- 可通过 `POST /api/ai/retry-pending` 手动触发当前用户范围的重试；
- 所有 OAuth 回调访问日志只记录路径，不记录查询参数、授权码或 Token。

可通过以下环境变量调整：

```env
EMAIL_SYNC_LOOKBACK_DAYS=30
EMAIL_INQUIRY_FILTER_ENABLED=true
EMAIL_AUTO_SYNC_ENABLED=true
EMAIL_AUTO_SYNC_INTERVAL_SECONDS=300
EMAIL_SYNC_AI_MAX_MESSAGES=5
AI_RETRY_BATCH_SIZE=3
```

TradeAI 仍然不会自动发送客户邮件。生成的邮件状态为 `reply_draft`，业务员通过外部邮箱实际发送后，必须在页面确认，系统才会记录为 `replied`。

## 数据备份与恢复

```bash
./scripts/backup.sh
./scripts/restore.sh path/to/backup.sql
```

Windows 可在 WSL/Ubuntu 中运行，或使用等价的 `pg_dump`、`psql` 命令。

## 验证命令

```bash
cd backend
pytest
ruff check .
python -m compileall app

cd ../frontend
npm run typecheck
npm run build

cd ..
docker compose config
docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build -d
docker compose ps
```

## Current Limitations

- Demo 模式使用预置客户、产品、询盘和报价，并在页面标识“演示数据”。
- Mock AI 不调用真实模型，输出只用于流程演示和自动化测试。
- Gmail / Outlook 必须单独完成 OAuth 配置，当前不会自动发送邮件。
- RAG 效果依赖企业文档质量、产品编码关联和 Embedding 模型。
- 智能定价是规则驱动的业务参考，不是自动成交保证。
- 成交概率是解释性指标，不能替代业务判断。
- 所有 AI 输出均需人工审核。
- Real AI 的实际延迟、费用和质量取决于所配置的兼容服务。
- 当前仍是单组织、按用户归属隔离的试用架构，不包含多租户 SaaS 与计费。

## 常见问题

**上传后没有 Chunk？**

检查文件是否包含可提取文本、MIME 是否正确、向量库状态和后端错误响应。扫描版 PDF 目前不含 OCR。

**Real AI 返回未配置？**

确认 `AI_MODE=real` 且已设置 `OPENAI_API_KEY`、模型和兼容 Base URL。

**为什么页面是 0 或空状态？**

这是预期行为。API 无数据或失败时不会回填静态业务数据。

**为什么旧的 `/api/products/upload` 返回 410？**

该伪索引接口已停用，请使用 `/api/knowledge/documents`。
