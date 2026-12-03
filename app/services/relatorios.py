"""Relatórios diário e semanal de prospecção e networking (Markdown, salvos no banco)."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta

import markdown as md
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import (ETAPAS_LABEL, FONTES_LABEL, NIVEL_LABEL, SERVICOS_LABEL, TAREFAS_LABEL, Etapa,
                        StatusEvento, label)
from app.models import ExecucaoColetor, Interacao, Oportunidade, Relatorio
from app.services import aprovacoes, eventos, tarefas
from app.services import oportunidades as ops


def _d(v) -> str:
    return v.strftime("%d/%m/%Y") if v else "-"


def _servicos(o: Oportunidade) -> str:
    return ", ".join(label(SERVICOS_LABEL, s) for s in (o.servicos or [])) or "a definir"


def bloco_oportunidade(o: Oportunidade) -> str:
    """Os 8 elementos pedidos para cada oportunidade."""
    origem = f"{label(FONTES_LABEL, o.fonte_tipo)}{' · ' + o.fonte_nome if o.fonte_nome else ''} · {_d(o.identificada_em)}"
    if o.fonte_url:
        origem += f" · [link]({o.fonte_url})"
    abordagem = (o.abordagem or "-").split("\n\nComo usar:")[0].replace("\n", " ")
    return "\n".join([
        f"### {o.nome}{' — ' + o.organizacao if o.organizacao and o.organizacao != o.nome else ''}",
        f"- **Origem:** {origem}",
        f"- **Contexto:** {(o.contexto or '-').replace(chr(10), ' ')[:400]}",
        f"- **Justificativa:** {(o.justificativa or '-').split(chr(10))[0]}",
        f"- **Serviço potencialmente pertinente (hipótese):** {_servicos(o)}",
        f"- **Prioridade:** {label(NIVEL_LABEL, o.prioridade)} ({o.pontuacao}/100)",
        f"- **Próxima ação:** {o.proxima_acao or '-'}{' (até ' + _d(o.proxima_acao_data) + ')' if o.proxima_acao_data else ''}",
        f"- **Sugestão de abordagem:** {abordagem}",
        f"- **Confiança da análise:** {label(NIVEL_LABEL, o.confianca)}",
        "",
    ])


def _novas(db: Session, desde: datetime) -> list[Oportunidade]:
    q = select(Oportunidade).where(Oportunidade.created_at >= desde)
    itens = list(db.scalars(q))
    return sorted(itens, key=lambda o: ({"alta": 0, "media": 1, "baixa": 2}.get(o.prioridade, 3), -(o.pontuacao or 0)))


def _tarefa(t) -> str:
    extra = f" — {t.oportunidade.nome}" if t.oportunidade else (f" — {t.evento.titulo}" if t.evento else "")
    return f"- [{label(NIVEL_LABEL, t.prioridade)}] {t.titulo}{extra} ({label(TAREFAS_LABEL, t.tipo)}, {_d(t.vencimento)})"


def _evento(e) -> str:
    quando = e.inicio.strftime("%d/%m %H:%M") if e.inicio else "data a confirmar"
    return f"- **{e.titulo}** — {quando}{', ' + e.cidade if e.cidade else ''} · relevância {e.relevancia} · {e.publico or ''}"


def _coletas(db: Session, desde: datetime) -> list[str]:
    linhas = []
    for ex in db.scalars(select(ExecucaoColetor).where(ExecucaoColetor.inicio >= desde).order_by(ExecucaoColetor.id)):
        st = "ok" if ex.status == "ok" else f"**{ex.status}**"
        linhas.append(f"- {ex.coletor}: {st}, {ex.itens_lidos} lidos, {ex.itens_novos} novos"
                      + (f" — {ex.mensagem[:200]}" if ex.status == "erro" and ex.mensagem else ""))
    return linhas


def diario(db: Session, dia: date | None = None) -> Relatorio:
    dia = dia or date.today()
    desde = datetime.combine(dia - timedelta(days=1), datetime.min.time())
    novas = _novas(db, desde)
    ag = tarefas.agenda(db, dia)
    fups = ops.follow_ups_pendentes(db, dia)
    pend = aprovacoes.pendentes(db)
    evs = [e for e in eventos.proximos(db) if e.status != StatusEvento.DESCARTADO and (e.inicio is None or e.inicio.date() <= dia + timedelta(days=7))]

    p = [f"# Relatório diário — {_d(dia)}", ""]
    p.append(f"**Resumo:** {len(novas)} oportunidades novas · {len(ag['atrasadas']) + len(ag['hoje'])} tarefas para hoje/atrasadas · "
             f"{len(fups)} follow-ups vencidos · {len(pend)} abordagens aguardando sua aprovação · {len(evs)} eventos nos próximos 7 dias.")
    p += ["", "## Prioridades de hoje"]
    hoje = ag["atrasadas"] + ag["hoje"]
    p += [_tarefa(t) for t in hoje[:15]] or ["- Nenhuma tarefa para hoje."]
    if fups:
        p += ["", "## Follow-ups vencidos"]
        p += [f"- {o.nome}: {o.proxima_acao or 'definir próxima ação'} (desde {_d(o.proxima_acao_data)})" for o in fups[:10]]
    p += ["", "## Abordagens aguardando aprovação"]
    p += [f"- {a.oportunidade.nome if a.oportunidade else '-'} · {a.canal}: \"{a.rascunho[:160]}…\"" for a in pend[:10]] or ["- Nenhuma."]
    p += ["", "## Oportunidades identificadas nas últimas 24h"]
    p += [bloco_oportunidade(o) for o in novas[:15]] or ["Nenhuma oportunidade nova."]
    if len(novas) > 15:
        p.append(f"_…e mais {len(novas) - 15} na tela Oportunidades._")
    p += ["", "## Eventos nos próximos 7 dias"]
    p += [_evento(e) for e in evs[:10]] or ["- Nenhum evento no radar."]
    coletas = _coletas(db, desde)
    if coletas:
        p += ["", "## Pesquisas automáticas (últimas 24h)"] + coletas
    p += ["", "_Serviços são hipóteses de oportunidade. Nenhuma mensagem foi enviada pelo sistema._"]
    return _salvar(db, "diario", dia, dia, "\n".join(p),
                   {"novas": len(novas), "tarefas_hoje": len(hoje), "follow_ups": len(fups), "aprovacoes": len(pend), "eventos": len(evs)})


def semanal(db: Session, fim: date | None = None) -> Relatorio:
    fim = fim or date.today()
    inicio = fim - timedelta(days=6)
    desde = datetime.combine(inicio, datetime.min.time())
    novas = _novas(db, desde)
    feitas = tarefas.concluidas_entre(db, inicio, fim)
    pend = tarefas.pendentes(db)
    inter = list(db.scalars(select(Interacao).where(Interacao.data >= inicio, Interacao.data <= fim)))
    funil = ops.contagem_por_etapa(db)
    ativas = ops.listar(db, somente_ativas=True)
    evs = [e for e in eventos.proximos(db) if e.status != StatusEvento.DESCARTADO and (e.inicio is None or e.inicio.date() <= fim + timedelta(days=14))]

    por_fonte = Counter(label(FONTES_LABEL, o.fonte_tipo) for o in novas)
    por_servico = Counter(label(SERVICOS_LABEL, s) for o in novas for s in (o.servicos or []))

    p = [f"# Relatório semanal — {_d(inicio)} a {_d(fim)}", ""]
    p.append(f"**Resumo:** {len(novas)} oportunidades novas · {len(inter)} interações registradas · "
             f"{len(feitas)} tarefas concluídas · {len(pend)} pendentes · {len(evs)} eventos no radar (14 dias).")
    p += ["", "## Funil", "| Etapa | Quantidade |", "|---|---|"]
    p += [f"| {ETAPAS_LABEL[e]} | {funil.get(e.value, 0)} |" for e in Etapa]
    if novas:
        p += ["", "## De onde vieram as oportunidades", "| Fonte | Novas |", "|---|---|"]
        p += [f"| {k} | {v} |" for k, v in por_fonte.most_common()]
        p += ["", "## Serviços mais pertinentes (hipóteses)", "| Serviço | Oportunidades |", "|---|---|"]
        p += [f"| {k} | {v} |" for k, v in por_servico.most_common()]
    p += ["", "## Prioridades de prospecção para a próxima semana"]
    top = [o for o in ativas if o.etapa in (Etapa.IDENTIFICADA, Etapa.PRONTA, Etapa.EM_PESQUISA)][:10]
    p += [bloco_oportunidade(o) for o in top] or ["Nenhuma oportunidade aberta. Rode as pesquisas em Fontes."]
    andamento = [o for o in ativas if o.etapa in (Etapa.CONTATO, Etapa.RELACIONAMENTO, Etapa.REUNIAO)]
    if andamento:
        p += ["", "## Relacionamentos em andamento"]
        p += [f"- {o.nome} — {ETAPAS_LABEL[Etapa(o.etapa)]} · próxima ação: {o.proxima_acao or 'definir'}" for o in andamento[:15]]
    p += ["", "## Eventos recomendados (próximos 14 dias)"]
    p += [_evento(e) for e in sorted(evs, key=lambda e: -e.relevancia)[:10]] or ["- Nenhum evento no radar."]
    p += ["", "## Atividades recomendadas"]
    rec = []
    if len(inter) < 5:
        rec.append("Poucas interações registradas na semana: reserve 20 minutos por dia para interagir e mandar as mensagens aprovadas.")
    if funil.get(Etapa.PRONTA.value, 0):
        rec.append(f"Há {funil[Etapa.PRONTA.value]} oportunidades prontas para abordagem: envie as mensagens aprovadas.")
    if not any(e.status in (StatusEvento.INTERESSE, StatusEvento.INSCRITO) for e in evs):
        rec.append("Nenhum evento marcado: escolha pelo menos 1 evento de networking para as próximas duas semanas.")
    if aprovacoes.contar_pendentes(db):
        rec.append(f"{aprovacoes.contar_pendentes(db)} abordagens aguardam sua aprovação.")
    rec.append("Mantenha a rotina: interações em publicações (ter/qui), um café de relacionamento (qui) e follow-ups (sex).")
    p += [f"- {r}" for r in rec]
    p += ["", "## Pesquisas automáticas da semana"] + (_coletas(db, desde) or ["- Nenhuma execução registrada."])
    return _salvar(db, "semanal", inicio, fim, "\n".join(p),
                   {"novas": len(novas), "interacoes": len(inter), "concluidas": len(feitas), "pendentes": len(pend)})


def _salvar(db: Session, tipo: str, ini: date, fim: date, texto: str, resumo: dict) -> Relatorio:
    r = Relatorio(tipo=tipo, periodo_inicio=ini, periodo_fim=fim, conteudo_md=texto, resumo=resumo)
    db.add(r)
    db.flush()
    return r


def html(r: Relatorio) -> str:
    return md.markdown(r.conteudo_md, extensions=["tables"])
