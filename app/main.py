"""Ponto de entrada da aplicação web."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import agendador
from app.config import BASE_DIR
from app.db import init_db
from app.web import api, aprovacoes, eventos, fontes, oportunidades, painel, relatorios, tarefas


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    agendador.arquivar_eventos_passados()
    agendador.iniciar()
    yield
    agendador.parar()


def create_app() -> FastAPI:
    app = FastAPI(title="Inteligência Comercial", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")
    app.include_router(painel.router)
    app.include_router(oportunidades.router)
    app.include_router(tarefas.router)
    app.include_router(eventos.router)
    app.include_router(fontes.router)
    app.include_router(aprovacoes.router)
    app.include_router(relatorios.router)
    app.include_router(api.router)
    return app


app = create_app()
