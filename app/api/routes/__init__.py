from app.api.routes.builds import router as builds_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.joins import router as joins_router
from app.api.routes.rejected import router as rejected_router
from app.api.routes.rows import router as rows_router
from app.api.routes.suggestions import router as suggestions_router
from app.api.routes.versions import router as versions_router

__all__ = [
    "builds_router",
    "jobs_router",
    "joins_router",
    "rejected_router",
    "rows_router",
    "suggestions_router",
    "versions_router",
]
