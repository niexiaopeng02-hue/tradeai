import os
from pathlib import Path
from sqlalchemy import inspect, text
from app.config import get_settings
from app.database.session import engine
from app.services.knowledge_service import KnowledgeService


async def health_snapshot(check_database: bool = True) -> dict:
    settings = get_settings()
    database = "unknown"
    migration_version = "unknown"
    if check_database:
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
                tables = await connection.run_sync(
                    lambda sync_connection: set(inspect(sync_connection).get_table_names())
                )
            database = "ok"
            phase5_tables = {"audit_logs", "quotation_versions", "system_settings"}
            migration_version = (
                settings.migration_version
                if phase5_tables.issubset(tables)
                else "outdated"
            )
        except Exception:
            database = "error"
            migration_version = "unknown"
    storage_path = Path(settings.email_upload_dir)
    try:
        storage_path.mkdir(parents=True, exist_ok=True)
        storage = "ok" if os.access(storage_path, os.W_OK) else "read_only"
    except OSError:
        storage = "error"
    email = "configured" if (
        settings.gmail_client_id or settings.outlook_client_id
    ) else "not_configured"
    llm = "mock" if settings.ai_mode == "mock" else (
        "configured" if settings.openai_api_key else "not_configured"
    )
    if settings.vector_store == "pgvector" and check_database and database == "ok":
        try:
            async with engine.connect() as connection:
                extension = await connection.scalar(
                    text("SELECT extversion FROM pg_extension WHERE extname='vector'")
                )
            vector = "ok" if extension else "not_initialized"
        except Exception:
            vector = "error"
    elif settings.vector_store == "chroma":
        vector = await KnowledgeService().vector_status()
    else:
        vector = "not_configured"
    healthy = (
        database in {"ok", "unknown"}
        and migration_version != "outdated"
        and storage == "ok"
        and vector in {"ok", "configured"}
    )
    return {
        "status": "healthy" if healthy else "degraded",
        "api": "ok",
        "database": database,
        "vector_store": vector,
        "llm": llm,
        "email": email,
        "file_storage": storage,
        "migration_version": migration_version,
        "environment": settings.environment,
    }
