# Vector database

本目录用于本地 Chroma 持久化数据（运行时生成，禁止提交）。开发环境通过
`VECTOR_STORE=chroma` 使用 Chroma；Docker/生产环境通过 `VECTOR_STORE=pgvector`
切换到 PostgreSQL + pgvector。上层业务只依赖 `RAGService`，切换存储不影响 API。
