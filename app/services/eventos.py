"""Eventos e networking: avaliação de relevância, objetivo, plano de execução e tarefas."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain import Nivel, StatusEvento, TipoTarefa
from app.models import Evento
from app.services import tarefas
from app.services.analise import _norm

# (padrão, peso, público esperado)
TEMAS = (
    (r"empreend|empresari|negocio|startup|inovacao|aceleracao|incubad", 25, "empreendedores e empresários"),
    (r"networking|rodada de negocio|encontro de|cafe com|happy hour empresarial|meetup", 25, "profissionais buscando conexões"),
    (r"gestao|lideranca|vendas|marketing|estrategia|financas empresariais|tributari|contabil", 15, "gestores e donos de empresa"),
    (r"\bmedic|odonto|saude|clinica|hospital", 15, "profissionais de saúde"),
    (r"advoca|juridic|\boab\b|direito", 15, "advogados"),
    (r"engenhar|arquitet|construc|imobiliar", 15, "engenheiros, arquitetos e setor imobiliário"),
    (r"agro|rural|cooperativ|leite", 12, "produtores e cooperativas"),
    (r"industria|fiemg|manufatura", 15, "industriais"),
    (r"feira|expo|congresso|forum|summit|semana", 12, "público amplo do setor"),
    (r"palestra|workshop|seminario|painel|talk", 10, "público interessado no tema"),
    (r"acijf|\bcdl\b|sebrae|rotary|lions|\bbni\b|associacao comercial|camara de comercio|sindicato", 20, "associados de entidades empresariais"),
    (r"investiment|financeir|economia|mercado de capitais|educacao financeira", 8, "interessados em finanças"),
)
NEGATIVOS = (r"\bshow\b|balada|festa|infantil|religios|culto|missa|corrida|maratona|campeonato|torneio|stand.?up", -30)


def avaliar(titulo: str, descricao: str | None = None, cidade: str | None = None, inicio: datetime | None = None,
            organizador: str | None = None, hoje: date | None = None) -> dict:
    """Pontua a relevância de networking (0-100) e explica o porquê."""
    hoje = hoje or date.today()
    cfg = get_settings()
    texto = _norm(" ".join(filter(None, [titulo, descricao, organizador])))
    pontos, publicos, motivos = 0, [], []
    for padrao, peso, publico in TEMAS:
        if re.search(padrao, texto):
            pontos += peso
            if publico not in publicos:
                publicos.append(publico)
    if re.search(NEGATIVOS[0], texto):
        pontos += NEGATIVOS[1]
        motivos.append("tema de lazer/entretenimento, pouco propício a networking profissional")
    alvo = _norm(" ".join(filter(None, [cidade, titulo, descricao])))
    if any(_norm(c) in alvo for c in cfg.cidades):
        pontos += 15
        motivos.append(f"acontece em {cidade or 'cidade da região'}")
    if inicio:
        dias = (inicio.date() - hoje).days
        if dias < 0:
            pontos -= 50
            motivos.append("já aconteceu")
        elif dias <= 45:
            pontos += 10
            motivos.append(f"acontece em {dias} dias")
    pontos = max(0, min(100, pontos))
    if publicos:
        motivos.insert(0, "público esperado: " + ", ".join(publicos[:3]))
    return {"relevancia": pontos, "publico": ", ".join(publicos[:3]) or None,
            "justificativa": "; ".join(motivos).capitalize() + "." if motivos else "Sem sinais claros de networking profissional."}


def objetivo_e_plano(ev: Evento) -> tuple[str, str]:
    publico = ev.publico or "participantes"
    objetivo = (f"Conhecer pelo menos 3 pessoas do público ({publico}) e sair com 2 conversas para continuar depois. "
                "Foco em relacionamento, não em venda.")
    plano = "\n".join([
        "Antes: veja quem palestra/organiza e se há conhecidos confirmados; prepare uma apresentação de 20 segundos sem pitch de produto.",
        "Antes: escolha 1 pergunta sobre o tema do evento para puxar conversa.",
        "Durante: chegue cedo, converse com organizadores e palestrantes, troque contatos de forma natural.",
        "Durante: anote 1 detalhe pessoal-profissional de cada conversa (para o follow-up ser específico).",
        "Depois (até 48h): registre as pessoas como oportunidades com fonte 'Evento' e envie uma mensagem citando a conversa.",
    ])
    return objetivo, plano


def registrar(db: Session, *, chave: str | None = None, titulo: str, **dados) -> Evento | None:
    """Cria o evento já avaliado. Retorna None se a chave já existir ou se a relevância for muito baixa."""
    if chave and db.scalar(select(Evento.id).where(Evento.chave == chave)):
        return None
    campos = {k: v for k, v in dados.items() if k in {"organizador", "inicio", "fim", "local", "cidade", "url", "fonte", "descricao", "status"}}
    av = avaliar(titulo, campos.get("descricao"), campos.get("cidade"), campos.get("inicio"), campos.get("organizador"))
    if av["relevancia"] < dados.pop("relevancia_minima", 20):
        return None
    ev = Evento(titulo=titulo[:300], chave=chave, relevancia=av["relevancia"], publico=av["publico"],
                justificativa=av["justificativa"], **campos)
    ev.objetivo, ev.plano = objetivo_e_plano(ev)
    db.add(ev)
    db.flush()
    return ev


def prioridade_de(ev: Evento) -> str:
    return Nivel.ALTA if ev.relevancia >= 60 else Nivel.MEDIA if ev.relevancia >= 35 else Nivel.BAIXA


def mudar_status(db: Session, ev: Evento, status: str) -> None:
    """Atualiza o status e transforma a decisão em tarefas práticas na agenda."""
    ev.status = status
    dia = ev.inicio.date() if ev.inicio else None
    prio = prioridade_de(ev)
    if status == StatusEvento.INTERESSE:
        tarefas.criar(db, titulo=f"Fazer inscrição: {ev.titulo}", tipo=TipoTarefa.EVENTO, prioridade=prio,
                      vencimento=min(date.today() + timedelta(days=2), dia) if dia else date.today() + timedelta(days=2),
                      evento_id=ev.id, origem="agente", objetivo="Garantir a vaga (a inscrição é feita por você).",
                      chave=f"ev{ev.id}:inscricao")
    if status in (StatusEvento.INTERESSE, StatusEvento.INSCRITO):
        if dia:
            tarefas.criar(db, titulo=f"Preparar-se para: {ev.titulo}", tipo=TipoTarefa.PESQUISA, prioridade=prio,
                          vencimento=dia - timedelta(days=1), evento_id=ev.id, origem="agente",
                          descricao="Ver lista de palestrantes/organizadores e definir quem quer conhecer.",
                          chave=f"ev{ev.id}:preparo")
            tarefas.criar(db, titulo=f"Participar: {ev.titulo}", tipo=TipoTarefa.EVENTO, prioridade=prio, vencimento=dia,
                          evento_id=ev.id, origem="agente", objetivo=ev.objetivo, descricao=ev.plano,
                          chave=f"ev{ev.id}:participar")
    if status == StatusEvento.PARTICIPOU:
        tarefas.criar(db, titulo=f"Follow-up dos contatos de: {ev.titulo}", tipo=TipoTarefa.FOLLOW_UP, prioridade=Nivel.ALTA,
                      vencimento=date.today() + timedelta(days=2), evento_id=ev.id, origem="agente",
                      objetivo="Registrar as pessoas que conheceu e mandar mensagem citando a conversa.",
                      chave=f"ev{ev.id}:followup")
    db.flush()


def proximos(db: Session, *, incluir_descartados: bool = False) -> list[Evento]:
    q = select(Evento)
    if not incluir_descartados:
        q = q.where(Evento.status != StatusEvento.DESCARTADO)
    evs = list(db.scalars(q))
    agora = datetime.now()
    futuros = [e for e in evs if e.inicio is None or e.inicio >= agora - timedelta(hours=12)]
    return sorted(futuros, key=lambda e: (e.inicio is None, e.inicio or agora, -e.relevancia))


# Organizações de networking conhecidas em Juiz de Fora. Servem de ponto de partida para
# acompanhar agendas; o sistema não inventa eventos delas.
COMUNIDADES = (
    ("ACIJF — Associação Comercial e Empresarial de Juiz de Fora", "Entidade empresarial com eventos, cafés e núcleos setoriais."),
    ("CDL Juiz de Fora", "Câmara de Dirigentes Lojistas: comércio e serviços."),
    ("Sebrae Minas — atendimento em Juiz de Fora", "Capacitações, feiras e encontros de empreendedores."),
    ("FIEMG Regional Zona da Mata", "Indústria regional: fóruns e encontros setoriais."),
    ("CRITT/UFJF", "Inovação e incubação de empresas de base tecnológica ligadas à UFJF."),
    ("OAB Subseção Juiz de Fora", "Eventos e cursos da advocacia local."),
    ("Rotary Clubs de Juiz de Fora", "Clubes de serviço com reuniões regulares de profissionais e empresários."),
)
