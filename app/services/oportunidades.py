"""Regras de negócio das oportunidades (CRM)."""
from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domain import ETAPAS_ATIVAS, Etapa, Nivel
from app.models import Interacao, Oportunidade

CAMPOS_EDITAVEIS = {
    "nome", "tipo", "organizacao", "cargo", "setor", "cidade", "cnpj", "fonte_tipo", "fonte_nome", "fonte_url",
    "identificada_em", "contexto", "fatos", "hipoteses", "justificativa", "servicos", "prioridade",
    "pontuacao", "confianca", "abordagem", "analise_origem", "etapa", "proxima_acao", "proxima_acao_data",
    "canais", "tags", "notas", "chave", "dados_brutos",
}

ORDEM_PRIORIDADE = {Nivel.ALTA: 0, Nivel.MEDIA: 1, Nivel.BAIXA: 2}


def criar(db: Session, **dados) -> Oportunidade:
    op = Oportunidade(**{k: v for k, v in dados.items() if k in CAMPOS_EDITAVEIS})
    db.add(op)
    db.flush()
    return op


def atualizar(db: Session, op: Oportunidade, **dados) -> Oportunidade:
    for k, v in dados.items():
        if k in CAMPOS_EDITAVEIS:
            setattr(op, k, v)
    db.flush()
    return op


def buscar_por_chave(db: Session, chave: str) -> Oportunidade | None:
    return db.scalar(select(Oportunidade).where(Oportunidade.chave == chave))


def listar(
    db: Session,
    *,
    texto: str | None = None,
    etapa: str | None = None,
    prioridade: str | None = None,
    servico: str | None = None,
    fonte: str | None = None,
    somente_ativas: bool = False,
) -> list[Oportunidade]:
    q = select(Oportunidade)
    if texto:
        like = f"%{texto}%"
        q = q.where(or_(
            Oportunidade.nome.ilike(like), Oportunidade.organizacao.ilike(like),
            Oportunidade.contexto.ilike(like), Oportunidade.setor.ilike(like),
        ))
    if etapa:
        q = q.where(Oportunidade.etapa == etapa)
    elif somente_ativas:
        q = q.where(Oportunidade.etapa.in_([e.value for e in ETAPAS_ATIVAS]))
    if prioridade:
        q = q.where(Oportunidade.prioridade == prioridade)
    if fonte:
        q = q.where(Oportunidade.fonte_tipo == fonte)
    itens = list(db.scalars(q))
    if servico:
        itens = [o for o in itens if servico in (o.servicos or [])]
    itens.sort(key=lambda o: (ORDEM_PRIORIDADE.get(o.prioridade, 9), -(o.pontuacao or 0), -o.id))
    return itens


def registrar_interacao(db: Session, op: Oportunidade, *, resumo: str, canal: str | None = None,
                        resultado: str | None = None, data: date | None = None) -> Interacao:
    it = Interacao(oportunidade=op, resumo=resumo, canal=canal, resultado=resultado, data=data or date.today())
    db.add(it)
    # Primeira interação real move a oportunidade adiante no funil.
    if op.etapa in (Etapa.IDENTIFICADA, Etapa.EM_PESQUISA, Etapa.PRONTA):
        op.etapa = Etapa.CONTATO
    db.flush()
    return it


def follow_ups_pendentes(db: Session, ate: date | None = None) -> list[Oportunidade]:
    ate = ate or date.today()
    q = select(Oportunidade).where(
        Oportunidade.proxima_acao_data.is_not(None),
        Oportunidade.proxima_acao_data <= ate,
        Oportunidade.etapa.in_([e.value for e in ETAPAS_ATIVAS]),
    ).order_by(Oportunidade.proxima_acao_data)
    return list(db.scalars(q))


def sem_contato_ha(db: Session, dias: int = 30) -> list[Oportunidade]:
    """Oportunidades em relacionamento sem interação registrada há `dias` dias."""
    limite = date.today() - timedelta(days=dias)
    res = []
    q = select(Oportunidade).where(Oportunidade.etapa.in_([Etapa.CONTATO, Etapa.RELACIONAMENTO, Etapa.REUNIAO]))
    for op in db.scalars(q):
        ultima = op.interacoes[0].data if op.interacoes else op.identificada_em
        if ultima and ultima <= limite:
            res.append(op)
    return res


def contagem_por_etapa(db: Session) -> dict[str, int]:
    cont = {e.value: 0 for e in Etapa}
    for etapa in db.scalars(select(Oportunidade.etapa)):
        cont[etapa] = cont.get(etapa, 0) + 1
    return cont
