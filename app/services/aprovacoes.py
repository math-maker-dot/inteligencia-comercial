"""Fila de aprovação de ações externas.

O sistema NUNCA envia mensagens, faz contatos, inscrições ou integrações sozinho. Ele só
propõe rascunhos aqui. Você aprova (ou edita/rejeita), executa a ação por conta própria e
marca como executada; aí a interação entra no histórico da oportunidade.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import Etapa, StatusAprovacao, TipoFonte
from app.models import Aprovacao, Oportunidade
from app.services import oportunidades as ops

CANAL_SUGERIDO = {
    TipoFonte.LINKEDIN: "LinkedIn", TipoFonte.INSTAGRAM: "Instagram", TipoFonte.FACEBOOK: "Facebook",
    TipoFonte.EVENTO: "Presencial/LinkedIn", TipoFonte.INDICACAO: "Apresentação pelo contato em comum",
}


def propor_abordagem(db: Session, op: Oportunidade) -> Aprovacao | None:
    """Cria o rascunho da primeira mensagem para aprovação (uma pendente por oportunidade)."""
    if not op.abordagem or op.etapa in (Etapa.EM_PESQUISA, Etapa.CLIENTE, Etapa.DESCARTADA):
        return None
    existe = db.scalar(select(Aprovacao.id).where(Aprovacao.oportunidade_id == op.id,
                                                   Aprovacao.status == StatusAprovacao.PENDENTE))
    if existe:
        return None
    mensagem, _, orientacao = op.abordagem.partition("\n\nComo usar:")
    ap = Aprovacao(
        oportunidade=op, tipo="mensagem", canal=CANAL_SUGERIDO.get(op.fonte_tipo, "LinkedIn ou e-mail profissional"),
        rascunho=mensagem.strip(),
        motivo=(op.justificativa or "").split("\n")[0] + (f"\nComo usar:{orientacao}" if orientacao else ""),
    )
    db.add(ap)
    db.flush()
    return ap


def propor_integracao(db: Session, op: Oportunidade, destino: str = "ai-sdr-voice") -> Aprovacao | None:
    existe = db.scalar(select(Aprovacao.id).where(Aprovacao.oportunidade_id == op.id, Aprovacao.tipo == "integracao",
                                                   Aprovacao.status == StatusAprovacao.PENDENTE))
    if existe:
        return None
    ap = Aprovacao(oportunidade=op, tipo="integracao", canal=destino,
                   rascunho=f"Enviar a oportunidade '{op.nome}' (score {op.pontuacao}) para {destino} via webhook.",
                   motivo="Integração externa: o envio só acontece quando você aprovar, e pode gerar ações no outro sistema.")
    db.add(ap)
    db.flush()
    return ap


def pendentes(db: Session) -> list[Aprovacao]:
    q = select(Aprovacao).where(Aprovacao.status == StatusAprovacao.PENDENTE).order_by(Aprovacao.id)
    itens = list(db.scalars(q))
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    return sorted(itens, key=lambda a: (ordem.get(a.oportunidade.prioridade if a.oportunidade else "baixa", 3), a.id))


def contar_pendentes(db: Session) -> int:
    return db.scalar(select(func.count(Aprovacao.id)).where(Aprovacao.status == StatusAprovacao.PENDENTE)) or 0


def decidir(db: Session, ap: Aprovacao, status: str, *, rascunho: str | None = None, observacao: str | None = None) -> None:
    if rascunho:
        ap.rascunho = rascunho
    if observacao:
        ap.observacao = observacao
    ap.status = status
    ap.decidida_em = datetime.now()
    if ap.tipo == "integracao":
        if status == StatusAprovacao.APROVADA and ap.oportunidade:
            from app.services import integracao
            try:
                integracao.enviar_webhook(ap.oportunidade)
                ap.status = StatusAprovacao.EXECUTADA
            except Exception as e:  # mantém aprovada e registra o erro para nova tentativa
                ap.observacao = f"Falha no envio: {e}"[:500]
        db.flush()
        return
    if status == StatusAprovacao.APROVADA and ap.oportunidade and ap.oportunidade.etapa in (Etapa.IDENTIFICADA, Etapa.EM_PESQUISA):
        ap.oportunidade.etapa = Etapa.PRONTA
    if status == StatusAprovacao.EXECUTADA and ap.oportunidade and ap.tipo == "mensagem":
        ops.registrar_interacao(db, ap.oportunidade, canal=ap.canal, resumo=f"Mensagem enviada por você:\n{ap.rascunho}")
    db.flush()
