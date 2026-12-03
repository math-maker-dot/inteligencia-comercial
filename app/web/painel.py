"""Painel inicial: o que fazer hoje."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.services import oportunidades as ops
from app.services import eventos, tarefas
from app.web.common import render

router = APIRouter()


@router.get("/")
def painel(request: Request, db: Session = Depends(get_session)):
    ativas = ops.listar(db, somente_ativas=True)
    return render(
        request, "painel.html",
        grupos=tarefas.agenda(db),
        follow_ups=ops.follow_ups_pendentes(db),
        prioritarias=[o for o in ativas if o.prioridade == "alta"][:8],
        sem_contato=ops.sem_contato_ha(db, 30)[:8],
        contagem=ops.contagem_por_etapa(db),
        total_ativas=len(ativas),
        eventos=[e for e in eventos.proximos(db) if e.status != 'descartado'][:6],
    )
