from datetime import date, timedelta

from app.domain import Etapa
from app.services import oportunidades as ops
from app.services import tarefas


def test_criar_e_listar_por_prioridade(db):
    ops.criar(db, nome="Baixa", prioridade="baixa")
    ops.criar(db, nome="Alta", prioridade="alta", pontuacao=80)
    ops.criar(db, nome="Media", prioridade="media")
    db.commit()
    assert [o.nome for o in ops.listar(db)] == ["Alta", "Media", "Baixa"]


def test_filtro_servico_e_texto(db):
    ops.criar(db, nome="Clínica Sorriso", servicos=["previdencia"], setor="saúde")
    ops.criar(db, nome="Loja X", servicos=["consorcio"])
    db.commit()
    assert [o.nome for o in ops.listar(db, servico="previdencia")] == ["Clínica Sorriso"]
    assert [o.nome for o in ops.listar(db, texto="saúde")] == ["Clínica Sorriso"]


def test_interacao_avanca_funil(db):
    op = ops.criar(db, nome="Ana")
    ops.registrar_interacao(db, op, resumo="Conversamos no evento da ACIJF", canal="Evento")
    db.commit()
    assert op.etapa == Etapa.CONTATO
    assert len(op.interacoes) == 1


def test_follow_ups_e_agenda(db):
    ops.criar(db, nome="Vencido", proxima_acao="Ligar", proxima_acao_data=date.today() - timedelta(days=1))
    ops.criar(db, nome="Futuro", proxima_acao="Ligar", proxima_acao_data=date.today() + timedelta(days=5))
    tarefas.criar(db, titulo="Atrasada", tipo="follow_up", vencimento=date.today() - timedelta(days=2))
    tarefas.criar(db, titulo="Hoje", tipo="evento", vencimento=date.today())
    t = tarefas.criar(db, titulo="Semana", tipo="conexao", vencimento=date.today() + timedelta(days=3))
    db.commit()
    assert [o.nome for o in ops.follow_ups_pendentes(db)] == ["Vencido"]
    g = tarefas.agenda(db)
    assert [x.titulo for x in g["atrasadas"]] == ["Atrasada"]
    assert [x.titulo for x in g["hoje"]] == ["Hoje"]
    tarefas.concluir(db, t)
    db.commit()
    assert tarefas.agenda(db)["semana"] == []


def test_tarefa_nao_duplica_com_chave(db):
    assert tarefas.criar(db, titulo="A", tipo="pesquisa", chave="x")
    assert tarefas.criar(db, titulo="A", tipo="pesquisa", chave="x") is None


def test_fluxo_web(client):
    assert client.get("/").status_code == 200
    r = client.post("/oportunidades/nova", data={
        "nome": "Maria Souza", "tipo": "pessoa", "organizacao": "Clínica Vida", "fonte_tipo": "linkedin",
        "contexto": "Anunciou a abertura da segunda unidade da clínica.", "servicos": ["empresarial", "protecao"],
        "prioridade": "alta", "confianca": "media", "etapa": "identificada", "identificada_em": "2026-12-01",
    })
    assert r.status_code == 200 and "Maria Souza" in r.text
    assert "Gestão de caixa" in r.text
    url = str(r.url).replace("http://testserver", "")
    r = client.post(url + "/interacao", data={"resumo": "Comentei o post da inauguração", "canal": "LinkedIn",
                                              "proxima_acao": "Convidar para café", "proxima_acao_data": "2026-12-10"})
    assert "Comentei o post" in r.text and "Contato iniciado" in r.text
    r = client.post("/agenda/nova", data={"titulo": "Café com Maria", "tipo": "relacionamento", "vencimento": "2026-12-10"})
    assert "Café com Maria" in r.text
    lista = client.get("/oportunidades?prioridade=alta")
    assert "Maria Souza" in lista.text
    for pagina in ["/oportunidades/nova", url + "/editar", "/agenda"]:
        assert client.get(pagina).status_code == 200


def test_nome_obrigatorio(client):
    r = client.post("/oportunidades/nova", data={"nome": " "})
    assert "Informe o nome" in r.text
