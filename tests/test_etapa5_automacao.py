from datetime import date, datetime, timedelta

from app import coletores
from app.agendador import AGENDA, executar_job
from app.cli import main as cli
from app.coletores.noticias import ColetorNoticias
from app.models import Aprovacao, Interacao, Oportunidade, Relatorio
from app.services import analise, aprovacoes, relatorios, rotina, tarefas
from app.services import oportunidades as ops


def _op(db, **kw):
    dados = dict(nome="Ana Reis", organizacao="Clínica Vida", cidade="Juiz de Fora", fonte_tipo="linkedin",
                 contexto="Ana Reis inaugurou a segunda unidade da Clínica Vida.", identificada_em=date.today())
    dados.update(kw)
    op = ops.criar(db, **dados)
    analise.analisar_e_aplicar(db, op)
    return op


def test_fluxo_aprovacao(db):
    op = _op(db)
    ap = aprovacoes.propor_abordagem(db, op)
    assert ap and ap.canal == "LinkedIn" and "Ana" in ap.rascunho and "Como usar" not in ap.rascunho
    assert aprovacoes.propor_abordagem(db, op) is None  # uma pendente por oportunidade
    assert aprovacoes.contar_pendentes(db) == 1
    aprovacoes.decidir(db, ap, "aprovada", rascunho="Olá, Ana! Parabéns pela nova unidade.")
    assert op.etapa == "pronta_para_abordagem" and db.query(Interacao).count() == 0  # aprovar não envia nada
    aprovacoes.decidir(db, ap, "executada")
    db.commit()
    assert op.etapa == "contato_iniciado"
    assert "Parabéns pela nova unidade" in db.query(Interacao).one().resumo


def test_em_pesquisa_nao_gera_rascunho(db):
    op = _op(db, etapa="em_pesquisa")
    assert aprovacoes.propor_abordagem(db, op) is None


def test_coletor_propoe_abordagem_so_para_media_e_alta(db):
    agora = datetime.now().strftime("%a, %d %b %Y %H:%M:%S +0000")
    xml = ('<?xml version="1.0"?><rss version="2.0"><channel><title>Tribuna</title>'
           f'<item><title>Padaria Pão Dourado inaugura segunda unidade em Juiz de Fora</title><link>https://t/1</link><pubDate>{agora}</pubDate></item>'
           '</channel></rss>')
    coletores.executar(db, ColetorNoticias(feeds_xml={"https://tribunademinas.com.br/feed/": xml}))
    op = db.query(Oportunidade).one()
    assert op.prioridade in ("alta", "media")
    assert db.query(Aprovacao).filter_by(oportunidade_id=op.id).count() == 1


def test_rotina_semana(db):
    segunda = date(2026, 12, 7)
    assert rotina.gerar_semana(db, segunda) == len(rotina.ROTINA)
    assert rotina.gerar_semana(db, segunda) == 0  # idempotente
    db.commit()
    quinta = date(2026, 12, 17)  # outra semana, no meio: não cria tarefas de dias passados
    n = rotina.gerar_semana(db, quinta)
    assert 0 < n < len(rotina.ROTINA)


def test_relatorios(db):
    op = _op(db)
    aprovacoes.propor_abordagem(db, op)
    tarefas.criar(db, titulo="Ligar para Ana", tipo="follow_up", vencimento=date.today())
    db.commit()
    r = relatorios.diario(db)
    txt = r.conteudo_md
    for campo in ("**Origem:**", "**Contexto:**", "**Justificativa:**", "**Serviço potencialmente pertinente (hipótese):**",
                  "**Prioridade:**", "**Próxima ação:**", "**Sugestão de abordagem:**", "**Confiança da análise:**"):
        assert campo in txt, campo
    assert "Ligar para Ana" in txt and "aguardando sua aprovação" in txt
    s = relatorios.semanal(db)
    assert "## Funil" in s.conteudo_md and "Atividades recomendadas" in s.conteudo_md
    assert "<table>" in relatorios.html(s)


def test_jobs_e_cli(db, capsys):
    ids = {j for j, _, _ in AGENDA}
    assert {"coletor:noticias", "coletor:cnpj", "relatorio:diario", "relatorio:semanal", "rotina:semanal"} <= ids
    assert "relatório diario" in executar_job("relatorio:diario")
    assert cli(["rotina"]) == 0 and "rotina:" in capsys.readouterr().out
    assert db.query(Relatorio).count() == 1


def test_telas(client):
    client.post("/oportunidades/nova", data={"nome": "Carlos Lima", "fonte_tipo": "linkedin", "analisar": "1",
                                             "contexto": "Carlos Lima assumiu a diretoria da Metalúrgica JF.",
                                             "prioridade": "media", "confianca": "media", "etapa": "identificada"})
    r = client.get("/aprovacoes")
    assert "Carlos" in r.text and 'class="badge-n">1<' in r.text
    r = client.post("/relatorios/gerar/diario")
    assert r.status_code == 200 and "Relatório diário" in r.text
    url = str(r.url).replace("http://testserver", "")
    assert client.get(url + "/md").headers["content-type"].startswith("text/markdown")
    assert "Gerar rotina" in client.post("/agenda/rotina").text
    assert "Automação" in client.get("/fontes").text
