"""Relatórios diário e semanal."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Relatorio
from app.services import relatorios as svc
from app.web.common import redirect, render

router = APIRouter(prefix="/relatorios")


@router.get("")
def lista(request: Request, db: Session = Depends(get_session)):
    itens = list(db.scalars(select(Relatorio).order_by(Relatorio.id.desc()).limit(60)))
    return render(request, "relatorios/lista.html", itens=itens)


@router.post("/gerar/{tipo}")
def gerar(tipo: str, db: Session = Depends(get_session)):
    if tipo not in ("diario", "semanal"):
        raise HTTPException(400)
    r = svc.diario(db) if tipo == "diario" else svc.semanal(db)
    db.commit()
    return redirect(f"/relatorios/{r.id}")


def _get(db, r_id):
    r = db.get(Relatorio, r_id)
    if not r:
        raise HTTPException(404)
    return r


@router.get("/{r_id}")
def ver(request: Request, r_id: int, db: Session = Depends(get_session)):
    r = _get(db, r_id)
    return render(request, "relatorios/ver.html", r=r, html=svc.html(r))


@router.get("/{r_id}/md")
def baixar(r_id: int, db: Session = Depends(get_session)):
    r = _get(db, r_id)
    nome = f"relatorio-{r.tipo}-{r.periodo_fim.isoformat()}.md"
    return PlainTextResponse(r.conteudo_md, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{nome}"'})
