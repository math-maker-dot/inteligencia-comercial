"""Telas de eventos e networking."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.domain import StatusEvento
from app.models import Evento
from app.services import eventos as svc
from app.web.common import limpar, parse_datetime, redirect, render

router = APIRouter(prefix="/eventos")


def _get(db: Session, ev_id: int) -> Evento:
    ev = db.get(Evento, ev_id)
    if not ev:
        raise HTTPException(404, "Evento não encontrado")
    return ev


@router.get("")
def lista(request: Request, todos: int = 0, db: Session = Depends(get_session)):
    evs = svc.proximos(db, incluir_descartados=bool(todos))
    return render(request, "eventos/lista.html", eventos=evs, comunidades=svc.COMUNIDADES, todos=todos)


@router.post("/novo")
async def criar(request: Request, db: Session = Depends(get_session)):
    f = await request.form()
    titulo = limpar(f.get("titulo"))
    if not titulo:
        return redirect("/eventos")
    ev = svc.registrar(db, titulo=titulo, organizador=limpar(f.get("organizador")), inicio=parse_datetime(f.get("inicio")),
                       local=limpar(f.get("local")), cidade=limpar(f.get("cidade")), url=limpar(f.get("url")),
                       descricao=limpar(f.get("descricao")), fonte="cadastro manual", relevancia_minima=0,
                       permitir_passado=True)
    db.commit()
    return redirect(f"/eventos/{ev.id}")


@router.get("/{ev_id}")
def detalhe(request: Request, ev_id: int, db: Session = Depends(get_session)):
    return render(request, "eventos/detalhe.html", ev=_get(db, ev_id))


@router.post("/{ev_id}/status")
async def status(request: Request, ev_id: int, db: Session = Depends(get_session)):
    ev = _get(db, ev_id)
    f = await request.form()
    novo = f.get("status")
    if novo in {s.value for s in StatusEvento}:
        svc.mudar_status(db, ev, novo)
        db.commit()
    return redirect(f.get("voltar") or f"/eventos/{ev.id}")
