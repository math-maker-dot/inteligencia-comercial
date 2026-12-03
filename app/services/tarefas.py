"""Agenda de prospecção e networking."""
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import Nivel, StatusTarefa
from app.models import Tarefa

ORDEM = {Nivel.ALTA: 0, Nivel.MEDIA: 1, Nivel.BAIXA: 2}


def criar(db: Session, *, titulo: str, tipo: str, chave: str | None = None, **extra) -> Tarefa | None:
    """Cria a tarefa. Se `chave` já existir, não duplica e devolve None."""
    if chave and db.scalar(select(Tarefa.id).where(Tarefa.chave == chave)):
        return None
    t = Tarefa(titulo=titulo, tipo=tipo, chave=chave, **extra)
    db.add(t)
    db.flush()
    return t


def concluir(db: Session, t: Tarefa) -> None:
    t.status = StatusTarefa.FEITA
    t.concluida_em = datetime.now()
    db.flush()


def reabrir(db: Session, t: Tarefa) -> None:
    t.status = StatusTarefa.PENDENTE
    t.concluida_em = None
    db.flush()


def cancelar(db: Session, t: Tarefa) -> None:
    t.status = StatusTarefa.CANCELADA
    db.flush()


def _ordenar(ts):
    return sorted(ts, key=lambda t: (t.vencimento or date.max, ORDEM.get(t.prioridade, 9), t.id))


def pendentes(db: Session) -> list[Tarefa]:
    return _ordenar(db.scalars(select(Tarefa).where(Tarefa.status == StatusTarefa.PENDENTE)))


def agenda(db: Session, hoje: date | None = None) -> dict[str, list[Tarefa]]:
    """Agrupa tarefas pendentes em atrasadas, hoje, próximos 7 dias, depois e sem data."""
    hoje = hoje or date.today()
    grupos: dict[str, list[Tarefa]] = {"atrasadas": [], "hoje": [], "semana": [], "depois": [], "sem_data": []}
    for t in pendentes(db):
        if t.vencimento is None:
            grupos["sem_data"].append(t)
        elif t.vencimento < hoje:
            grupos["atrasadas"].append(t)
        elif t.vencimento == hoje:
            grupos["hoje"].append(t)
        elif (t.vencimento - hoje).days <= 7:
            grupos["semana"].append(t)
        else:
            grupos["depois"].append(t)
    return grupos


def concluidas_entre(db: Session, inicio: date, fim: date) -> list[Tarefa]:
    q = select(Tarefa).where(
        Tarefa.status == StatusTarefa.FEITA,
        Tarefa.concluida_em >= datetime.combine(inicio, datetime.min.time()),
        Tarefa.concluida_em <= datetime.combine(fim, datetime.max.time()),
    )
    return list(db.scalars(q))
