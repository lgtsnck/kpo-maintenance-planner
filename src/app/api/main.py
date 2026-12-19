"""Точка сборки приложения планировщика обслуживания."""

from asyncio import to_thread
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.problems import install_problem_handlers, problem_responses
from app.api.routes import health, systems, tasks, windows
from app.config import Settings
from app.db.session import make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await to_thread(engine.dispose)

    app = FastAPI(
        lifespan=lifespan,
        title="Планировщик обслуживания ИТ-систем",
        version="0.1.0",
        description=(
            "Учебный HTTP API. Идентификатор сотрудника служит для демонстрации ролей, "
            "а не для аутентификации. Только для работы с вымышленными данными."
        ),
        responses=problem_responses(500),
    )
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    install_problem_handlers(app)
    app.include_router(health.router)
    app.include_router(systems.router)
    app.include_router(windows.router)
    app.include_router(tasks.router)
    return app


app = create_app()
