"""API REST v1 para integrações (ex.: ai-sdr-voice). Documentação interativa em /docs.

Autenticação: cabeçalho `Authorization: Bearer <IC_API_TOKEN>`. Sem token configurado, a API só
aceita chamadas do próprio computador (localhost).
"""
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.models import Oportunidade, Relatorio
from app.services import analise, aprovacoes, brasilapi, eventos, integracao, tarefas
from app.services import oportunidades as ops


def autenticar(request: Request, authorization: str | None = Header(default=None)):
    token = get_settings().api_token
    if token:
        if authorization != f"Bearer {token}":
            raise HTTPException(401, "Token inválido")
    elif request.client and request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(403, "Configure IC_API_TOKEN para acesso remoto")


router = APIRouter(prefix="/api/v1", tags=["integração"], dependencies=[Depends(autenticar)])


class NovaOportunidade(BaseModel):
    nome: str
    tipo: str = "pessoa"
    organizacao: str | None = None
    cargo: str | None = None
    setor: str | None = None
    cidade: str | None = None
    cnpj: str | None = Field(None, description="Se informado, os dados cadastrais são completados pela BrasilAPI")
    fonte_tipo: str = "indicacao"
    fonte_nome: str | None = None
    fonte_url: str | None = None
    contexto: str | None = None
    canais: str | None = None
    tags: list[str] = Field(default_factory=list)
    chave_externa: str | None = Field(None, description="ID no sistema de origem, para não duplicar")
    analisar: bool = True


class NovaInteracao(BaseModel):
    resumo: str
    canal: str | None = None
    resultado: str | None = None
    data: date | None = None
    proxima_acao: str | None = None
    proxima_acao_data: date | None = None


@router.get("/oportunidades")
def listar(etapa: str | None = None, prioridade: str | None = None, desde: date | None = None,
           db: Session = Depends(get_session)):
    itens = ops.listar(db, etapa=etapa, prioridade=prioridade, somente_ativas=not etapa)
    if desde:
        itens = [o for o in itens if o.identificada_em and o.identificada_em >= desde]
    return {"schema": integracao.SCHEMA, "total": len(itens), "itens": [integracao.lead(o) for o in itens]}


@router.get("/oportunidades/{op_id}")
def obter(op_id: int, db: Session = Depends(get_session)):
    o = db.get(Oportunidade, op_id)
    if not o:
        raise HTTPException(404)
    return integracao.lead(o)


@router.post("/oportunidades", status_code=201)
def criar(body: NovaOportunidade, db: Session = Depends(get_session)):
    dados = body.model_dump(exclude={"chave_externa", "analisar"})
    if body.chave_externa:
        chave = f"api:{body.chave_externa}"
        existente = ops.buscar_por_chave(db, chave)
        if existente:
            return integracao.lead(existente)
        dados["chave"] = chave
    dados["cnpj"] = brasilapi.limpar_cnpj(dados.get("cnpj")) or None
    o = ops.criar(db, **dados)
    if o.cnpj:
        try:
            brasilapi.enriquecer(db, o)
        except brasilapi.ErroBrasilAPI:
            pass  # a oportunidade é criada mesmo sem os dados cadastrais; use /enriquecer depois
    if body.analisar:
        analise.analisar_e_aplicar(db, o, sobrescrever=False)
        analise.criar_tarefa_proxima_acao(db, o)
        aprovacoes.propor_abordagem(db, o)
    db.commit()
    return integracao.lead(o)


@router.post("/oportunidades/{op_id}/enriquecer")
def enriquecer(op_id: int, cnpj: str | None = None, db: Session = Depends(get_session)):
    """Completa a oportunidade com razão social, CNAE, sócios, endereço, abertura e porte (BrasilAPI)."""
    o = db.get(Oportunidade, op_id)
    if not o:
        raise HTTPException(404)
    try:
        brasilapi.enriquecer(db, o, cnpj=cnpj, forcar=True)
    except brasilapi.CNPJInvalido as e:
        raise HTTPException(422, str(e))
    except brasilapi.CNPJNaoEncontrado as e:
        raise HTTPException(404, str(e))
    except brasilapi.LimiteExcedido as e:
        raise HTTPException(429, str(e))
    except brasilapi.ErroBrasilAPI as e:
        raise HTTPException(502, str(e))
    db.commit()
    return integracao.lead(o)


@router.post("/oportunidades/{op_id}/interacoes", status_code=201)
def registrar_interacao(op_id: int, body: NovaInteracao, db: Session = Depends(get_session)):
    o = db.get(Oportunidade, op_id)
    if not o:
        raise HTTPException(404)
    ops.registrar_interacao(db, o, resumo=body.resumo, canal=body.canal, resultado=body.resultado, data=body.data)
    if body.proxima_acao:
        o.proxima_acao, o.proxima_acao_data = body.proxima_acao, body.proxima_acao_data
    db.commit()
    return integracao.lead(o)


@router.get("/eventos")
def listar_eventos(db: Session = Depends(get_session)):
    return [integracao.evento(e) for e in eventos.proximos(db)]


@router.get("/tarefas")
def listar_tarefas(db: Session = Depends(get_session)):
    return [integracao.tarefa(t) for t in tarefas.pendentes(db)]


@router.get("/relatorios/ultimo")
def ultimo_relatorio(tipo: str = "diario", db: Session = Depends(get_session)):
    r = db.scalar(select(Relatorio).where(Relatorio.tipo == tipo).order_by(Relatorio.id.desc()))
    if not r:
        raise HTTPException(404)
    return {"tipo": r.tipo, "periodo_inicio": r.periodo_inicio, "periodo_fim": r.periodo_fim,
            "gerado_em": r.gerado_em, "markdown": r.conteudo_md, "resumo": r.resumo}
