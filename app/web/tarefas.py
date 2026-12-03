"""Agenda de tarefas comerciais."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Tarefa
from app.services import tarefas as svc
from app.web.common import limpar, parse_date, redirect, render

router = APIRouter(prefix="/agenda")


def _get(db: Session, t_id: int) -> Tarefa:
    t = db.get(Tarefa, t_id)
    if not t:
        raise HTTPException(404, "Tarefa não encontrada")
    return t


@router.get("")
def agenda(request: Request, db: Session = Depends(get_session)):
    return render(request, "tarefas/agenda.html", grupos=svc.agenda(db))


@router.post("/nova")
async def criar(request: Request, db: Session = Depends(get_session)):
    form = await request.form()
    titulo = limpar(form.get("titulo"))
    if titulo:
        op_id = form.get("oportunidade_id")
        ev_id = form.get("evento_id")
        svc.criar(
            db, titulo=titulo, tipo=form.get("tipo") or "follow_up",
            descricao=limpar(form.get("descricao")), objetivo=limpar(form.get("objetivo")),
            prioridade=form.get("prioridade") or "media", vencimento=parse_date(form.get("vencimento")),
            oportunidade_id=int(op_id) if op_id else None, evento_id=int(ev_id) if ev_id else None,
        )
        db.commit()
    return redirect(form.get("voltar") or "/agenda")


@router.post("/rotina")
def gerar_rotina(db: Session = Depends(get_session)):
    from app.services import rotina
    rotina.gerar_semana(db)
    db.commit()
    return redirect("/agenda")


@router.post("/{t_id}/{acao}")
async def acao(request: Request, t_id: int, acao: str, db: Session = Depends(get_session)):
    t = _get(db, t_id)
    form = await request.form()
    if acao == "concluir":
        svc.concluir(db, t)
    elif acao == "reabrir":
        svc.reabrir(db, t)
    elif acao == "cancelar":
        svc.cancelar(db, t)
    elif acao == "adiar":
        nova = parse_date(form.get("vencimento"))
        if nova:
            t.vencimento = nova
    else:
        raise HTTPException(400, "Ação inválida")
    db.commit()
    return redirect(form.get("voltar") or "/agenda")
