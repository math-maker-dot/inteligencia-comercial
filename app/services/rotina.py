"""Rotina comercial semanal: designa atividades práticas de prospecção e networking."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.domain import Nivel, TipoTarefa
from app.services import tarefas

# (dia da semana 0=segunda, título, tipo, prioridade, objetivo, descrição)
ROTINA = (
    (0, "Revisar oportunidades novas e a fila de aprovação", TipoTarefa.PESQUISA, Nivel.ALTA,
     "Decidir quais abordagens seguem nesta semana.",
     "Abra Aprovações: aprove, ajuste ou rejeite os rascunhos. Descarte oportunidades sem aderência."),
    (1, "Interagir com 5 publicações de contatos-alvo", TipoTarefa.INTERACAO, Nivel.MEDIA,
     "Ficar visível para quem você quer conhecer antes de qualquer mensagem.",
     "Comentários genuínos e específicos no LinkedIn/Instagram. Nada de mensagem comercial."),
    (2, "Enviar as mensagens aprovadas", TipoTarefa.CONEXAO, Nivel.ALTA,
     "Iniciar conversas de forma natural.",
     "Envie você mesmo as mensagens aprovadas e marque como enviadas na fila de aprovação."),
    (2, "Publicar 1 conteúdo educativo", TipoTarefa.CONTEUDO, Nivel.MEDIA,
     "Gerar autoridade e motivos para as pessoas puxarem conversa.",
     "Tema geral (planejamento, organização financeira, mercado), sem recomendação individual nem promessa de rentabilidade, seguindo as regras de comunicação aplicáveis."),
    (3, "Um café ou almoço de relacionamento", TipoTarefa.RELACIONAMENTO, Nivel.ALTA,
     "Aprofundar um relacionamento que já começou.",
     "Escolha alguém em 'Contato iniciado' ou 'Em relacionamento'. Ouça mais do que fala."),
    (3, "Interagir com mais 5 publicações de contatos-alvo", TipoTarefa.INTERACAO, Nivel.BAIXA,
     "Manter a presença constante.", None),
    (4, "Fazer os follow-ups e retomar relacionamentos parados", TipoTarefa.FOLLOW_UP, Nivel.ALTA,
     "Não deixar conversas esfriarem.",
     "Veja no painel 'Follow-ups vencidos' e 'Relacionamentos sem contato há 30+ dias'."),
    (4, "Escolher os eventos da próxima semana", TipoTarefa.EVENTO, Nivel.MEDIA,
     "Garantir pelo menos 1 evento de networking por semana ou quinzena.",
     "Abra Eventos, marque 'Tenho interesse' nos que valem a pena e faça a inscrição."),
)


def gerar_semana(db: Session, referencia: date | None = None) -> int:
    """Cria as tarefas da semana de `referencia` (sem duplicar). Retorna quantas foram criadas."""
    ref = referencia or date.today()
    segunda = ref - timedelta(days=ref.weekday())
    ano, semana, _ = segunda.isocalendar()
    criadas = 0
    for i, (dia, titulo, tipo, prio, objetivo, descricao) in enumerate(ROTINA):
        venc = segunda + timedelta(days=dia)
        if venc < ref:
            continue  # não cria tarefas já vencidas ao gerar no meio da semana
        t = tarefas.criar(db, titulo=titulo, tipo=tipo, prioridade=prio, vencimento=venc, objetivo=objetivo,
                          descricao=descricao, origem="rotina", chave=f"rotina:{ano}-{semana:02d}:{i}")
        criadas += 1 if t else 0
    db.flush()
    return criadas
