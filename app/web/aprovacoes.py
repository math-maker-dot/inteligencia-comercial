"""Fila de aprovação: nada sai do sistema sem a sua decisão."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.domain import StatusAprovacao
from app.models import Aprovacao
from app.services import aprovacoes as svc
from app.web.common import limpar, redirect, render

router = APIRouter(prefix="/aprovacoes")


@router.get("")
def lista(request: Request, db: Session = Depends(get_session)):
    aprovadas = list(db.scalars(select(Aprovacao).where(Aprovacao.status == StatusAprovacao.APROVADA).order_by(Aprovacao.decidida_em.desc())))
    historico = list(db.scalars(select(Aprovacao).where(Aprovacao.status.in_([StatusAprovacao.EXECUTADA, StatusAprovacao.REJEITADA]))
                                .order_by(Aprovacao.decidida_em.desc()).limit(20)))
    return render(request, "aprovacoes.html", pendentes=svc.pendentes(db), aprovadas=aprovadas, historico=historico)


@router.post("/{ap_id}")
async def decidir(request: Request, ap_id: int, db: Session = Depends(get_session)):
    ap = db.get(Aprovacao, ap_id)
    if not ap:
        raise HTTPException(404)
    f = await request.form()
    status = f.get("status")
    if status not in {s.value for s in StatusAprovacao}:
        raise HTTPException(400)
    svc.decidir(db, ap, status, rascunho=limpar(f.get("rascunho")), observacao=limpar(f.get("observacao")))
    db.commit()
    return redirect("/aprovacoes")
