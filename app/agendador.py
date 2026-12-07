"""Agendador interno: pesquisas, rotina e relatórios recorrentes (APScheduler).

Roda junto com a aplicação web. Para rodar sem a interface aberta, use o CLI
(`python -m app.cli ...`) no Agendador de Tarefas do Windows ou no cron.
"""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app import coletores
from app.config import get_settings
from app.db import SessionLocal

log = logging.getLogger(__name__)
_scheduler: BackgroundScheduler | None = None

# (id, descrição, cron). Notícias e eventos rodam várias vezes ao dia (IC_COLETA_FREQUENTE_HORAS).
AGENDA = (
    ("coletor:noticias", "Notícias (várias vezes ao dia)", dict(hour="frequente", minute=5)),
    ("coletor:eventos", "Eventos (várias vezes ao dia)", dict(hour="frequente", minute=25)),
    ("coletor:diario_oficial", "Diários oficiais", dict(hour=7, minute=0)),
    ("coletor:instagram", "Instagram (API oficial)", dict(hour=7, minute=10)),
    ("coletor:cnpj", "Empresas novas (CNPJ)", dict(day=8, hour=3, minute=0)),
    ("manutencao:eventos", "Arquivar eventos que já passaram", dict(hour=0, minute=10)),
    ("rotina:semanal", "Rotina comercial da semana", dict(day_of_week="mon", hour=6, minute=0)),
    ("relatorio:diario", "Relatório diário", dict(day_of_week="mon-fri", hour=7, minute=30)),
    ("relatorio:semanal", "Relatório semanal", dict(day_of_week="mon", hour=7, minute=40)),
)


def executar_job(job_id: str) -> str:
    from app.services import relatorios, rotina

    db = SessionLocal()
    try:
        tipo, nome = job_id.split(":", 1)
        if tipo == "coletor":
            r = coletores.executar(db, coletores.obter(nome))
            return f"{nome}: {r.lidos} lidos, {r.novos} novos"
        if job_id == "manutencao:eventos":
            from app.services import eventos
            n = eventos.arquivar_passados(db)
            db.commit()
            return f"eventos: {n} arquivados"
        if job_id == "rotina:semanal":
            n = rotina.gerar_semana(db)
            db.commit()
            return f"rotina: {n} tarefas criadas"
        if tipo == "relatorio":
            rel = relatorios.diario(db) if nome == "diario" else relatorios.semanal(db)
            db.commit()
            return f"relatório {nome} #{rel.id} gerado"
        raise ValueError(job_id)
    except Exception:
        db.rollback()
        log.exception("Falha no job %s", job_id)
        raise
    finally:
        db.close()


def arquivar_eventos_passados() -> None:
    try:
        executar_job("manutencao:eventos")
    except Exception:  # não impede a aplicação de abrir
        pass


def iniciar() -> BackgroundScheduler | None:
    global _scheduler
    cfg = get_settings()
    if not cfg.scheduler_enabled or _scheduler is not None:
        return _scheduler
    s = BackgroundScheduler(timezone=cfg.timezone)
    for job_id, nome, cron in AGENDA:
        if cron.get("hour") == "frequente":
            cron = {**cron, "hour": cfg.coleta_frequente_horas or "7-21/2"}
        s.add_job(executar_job, CronTrigger(timezone=cfg.timezone, **cron), args=[job_id], id=job_id, name=nome,
                  coalesce=True, max_instances=1, misfire_grace_time=6 * 3600)
    s.start()
    _scheduler = s
    log.info("Agendador iniciado com %d tarefas", len(AGENDA))
    return s


def parar() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def proximas_execucoes() -> list[tuple[str, object]]:
    if not _scheduler:
        return []
    return [(j.name, j.next_run_time) for j in _scheduler.get_jobs()]
