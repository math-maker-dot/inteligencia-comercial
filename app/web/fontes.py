"""Tela de fontes/coletores: status, histórico e execução manual."""
import threading

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import coletores
from app.db import SessionLocal, get_session
from app.models import ExecucaoColetor, ItemColetado
from app.web.common import redirect, render

router = APIRouter(prefix="/fontes")
_rodando: set[str] = set()
_lock = threading.Lock()


def rodar_em_segundo_plano(nome: str) -> bool:
    with _lock:
        if nome in _rodando:
            return False
        _rodando.add(nome)

    def alvo():
        db = SessionLocal()
        try:
            coletores.executar(db, coletores.obter(nome))
        finally:
            db.close()
            with _lock:
                _rodando.discard(nome)

    threading.Thread(target=alvo, daemon=True, name=f"coletor-{nome}").start()
    return True


@router.get("")
def fontes(request: Request, db: Session = Depends(get_session)):
    info = []
    for nome, cls in coletores.REGISTRO.items():
        ultimas = list(db.scalars(select(ExecucaoColetor).where(ExecucaoColetor.coletor == nome)
                                  .order_by(ExecucaoColetor.id.desc()).limit(5)))
        info.append({"nome": nome, "cls": cls, "ultimas": ultimas, "rodando": nome in _rodando})
    itens = list(db.scalars(select(ItemColetado).order_by(ItemColetado.id.desc()).limit(40)))
    from app import agendador
    return render(request, "fontes.html", coletores=info, itens=itens, agenda=agendador.proximas_execucoes())


@router.post("/{nome}/executar")
def executar(nome: str):
    if nome not in coletores.REGISTRO:
        raise HTTPException(404)
    rodar_em_segundo_plano(nome)
    return redirect("/fontes")
