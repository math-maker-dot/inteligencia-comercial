from datetime import date, timedelta

from app.services import analise
from app.services import oportunidades as ops
from app.services import tarefas

HOJE = date(2026, 12, 3)


def test_abertura_local_recente_e_alta():
    a = analise.analisar(
        nome="Clínica Sorriso Pleno", tipo="empresa", organizacao="Clínica Sorriso Pleno", cidade="Juiz de Fora",
        texto="A Clínica Sorriso Pleno inaugurou nesta semana sua nova unidade no bairro São Mateus.",
        fonte_tipo="noticia", fonte_nome="Tribuna de Minas", data_fato=HOJE - timedelta(days=2), tem_canal=True, hoje=HOJE,
    )
    codigos = {s.codigo for s in a.sinais}
    assert {"abertura", "expansao"} <= codigos
    assert a.prioridade == "alta" and a.pontuacao >= 60
    assert "empresarial" in a.servicos
    assert a.fatos and "inaugurou" in a.fatos[0]
    assert "equipe Clínica Sorriso Pleno" in a.abordagem
    assert "Tribuna de Minas" in a.abordagem
    assert a.proxima_acao_data == HOJE + timedelta(days=2)


def test_sem_sinal_e_baixa_e_confianca_baixa():
    a = analise.analisar(nome="João", texto="Bom dia a todos!", hoje=HOJE)
    assert a.sinais == [] and a.servicos == []
    assert a.prioridade == "baixa" and a.confianca == "baixa"


def test_nao_usa_vida_pessoal_nem_presume_renda():
    a = analise.analisar(
        nome="Pedro Lima", hoje=HOJE,
        texto="Comprei uma lancha nova! Meu casamento foi incrível e abrimos a empresa juntos no casamento.",
    )
    # a frase de casamento é descartada inteira; a lancha não vira sinal, gera alerta
    assert all("casamento" not in f.lower() for f in a.fatos)
    assert any("renda" in x for x in a.alertas)
    assert any("pessoal" in x for x in a.alertas)


def test_mudanca_de_cargo():
    a = analise.analisar(nome="Ana Paula Reis", organizacao="Hospital X", hoje=HOJE, fonte_tipo="linkedin",
                         texto="Ana Paula Reis assumiu a diretoria financeira do Hospital X.")
    assert a.sinais[0].codigo == "carreira"
    assert a.abordagem.startswith("Olá, Ana!")
    assert "planejamento" in a.servicos


def test_aplicar_preserva_preenchidos_e_cria_tarefa(db):
    op = ops.criar(db, nome="Maria Souza", organizacao="Café Bom", cidade="Juiz de Fora", fonte_tipo="linkedin",
                   contexto="Acabamos de abrir a segunda unidade do Café Bom!", servicos=["consorcio"],
                   identificada_em=date.today())
    analise.analisar_e_aplicar(db, op, sobrescrever=False)
    assert op.servicos == ["consorcio"]  # preservado
    assert op.abordagem and op.hipoteses and op.prioridade in ("alta", "media")
    t = analise.criar_tarefa_proxima_acao(db, op)
    assert t and t.origem == "agente" and t.oportunidade_id == op.id
    assert analise.criar_tarefa_proxima_acao(db, op) is None  # sem duplicar
    db.commit()
    assert len(tarefas.pendentes(db)) == 1


def test_fluxo_web_analise(client):
    r = client.post("/oportunidades/nova", data={
        "nome": "Construtora Alfa", "tipo": "empresa", "cidade": "Juiz de Fora", "fonte_tipo": "noticia",
        "contexto": "A Construtora Alfa anunciou investimento de R$ 20 milhões em nova sede própria.",
        "analisar": "1", "prioridade": "media", "confianca": "media", "etapa": "identificada",
    })
    assert r.status_code == 200
    assert "Fatos confirmados" in r.text and "Hipóteses a validar" in r.text
    assert "regras" in r.text
    url = str(r.url).replace("http://testserver", "")
    assert client.post(url + "/analisar").status_code == 200
    assert "Construtora Alfa:" in client.get("/agenda").text


def test_ia_refina_mas_nao_infla_confianca(db, monkeypatch):
    import types

    import anthropic

    from app.config import get_settings
    from app.services import ia

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "teste")

    class FakeMessages:
        def parse(self, **kw):
            assert "Nunca presuma renda" in kw["system"]
            out = ia.AnaliseIA(fatos=["Abriu a loja."], hipoteses=["Pode querer organizar o caixa."],
                               servicos=["empresarial", "inexistente"], justificativa="J", abordagem="Olá!",
                               proxima_acao="Comentar o post", confianca="alta")
            return types.SimpleNamespace(stop_reason="end_turn", parsed_output=out)

    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: types.SimpleNamespace(messages=FakeMessages()))
    op = ops.criar(db, nome="Loja Y", contexto="Bom dia", fonte_tipo="manual")
    a = analise.analisar_e_aplicar(db, op)
    assert a.origem == "regras+ia"
    assert op.servicos == ["empresarial"]
    assert op.confianca == "baixa"  # regras disseram baixa; IA não pode inflar
