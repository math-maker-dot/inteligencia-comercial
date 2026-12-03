"""Ponto de entrada da aplicação web."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR
from app.db import init_db
from app.web import eventos, fontes, oportunidades, painel, tarefas


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Inteligência Comercial", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")
    app.include_router(painel.router)
    app.include_router(oportunidades.router)
    app.include_router(tarefas.router)
    app.include_router(eventos.router)
    app.include_router(fontes.router)
    return app


app = create_app()
