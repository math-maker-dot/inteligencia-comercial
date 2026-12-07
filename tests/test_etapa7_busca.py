"""Etapa 7: busca mais tempestiva, nomes pelo texto completo, mais fontes e BrasilAPI."""
from datetime import date, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text

from app import coletores
from app.coletores.diario_oficial import ColetorDiarioOficial
from app.coletores.eventos import ColetorEventos
from app.coletores.extracao import data_evento, extrair, ja_aconteceu
from app.coletores.noticias import ColetorNoticias, link_real, url_bing, url_google
from app.config import get_settings
from app.db import init_db
from app.models import Evento, Oportunidade
from app.services import brasilapi

CNPJ = "11222333000181"
RESPOSTA = {
    "cnpj": CNPJ, "razao_social": "SORRISO PLENO ODONTOLOGIA LTDA", "nome_fantasia": "SORRISO PLENO",
    "cnae_fiscal": 8630504, "cnae_fiscal_descricao": "Atividade odontológica",
    "cnaes_secundarios": [{"codigo": 8650099, "descricao": "Atividades de profissionais da área de saúde"}],
    "descricao_situacao_cadastral": "ATIVA", "natureza_juridica": "Sociedade Empresária Limitada",
    "data_inicio_atividade": "2026-10-01", "porte": "MICRO EMPRESA", "descricao_porte": "MICRO EMPRESA",
    "logradouro": "RUA HALFELD", "numero": "100", "bairro": "CENTRO", "municipio": "JUIZ DE FORA", "uf": "MG",
    "cep": "36010000", "ddd_telefone_1": "3232320000", "email": "contato@exemplo.com", "capital_social": 50000,
    "opcao_pelo_mei": False,
    "qsa": [{"nome_socio": "ANA PAULA RIBEIRO", "qualificacao_socio": "Sócio-Administrador",
             "data_entrada_sociedade": "2026-10-01"}],
}


@pytest.fixture
def cfg(monkeypatch):
    s = get_settings()
    yield lambda **kw: [monkeypatch.setattr(s, k, v) for k, v in kw.items()]


def _rss(itens, titulo="Tribuna de Minas"):
    corpo = "".join(
        f"<item><title>{t}</title><link>{l}</link><description>{d}</description>"
        f"<pubDate>{format_datetime(p)}</pubDate></item>" for t, l, d, p in itens)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>{titulo}</title>{corpo}</channel></rss>'


# ---------- extração ----------

def test_nome_vem_do_corpo_e_nao_so_da_manchete():
    x = extrair("Nova clínica odontológica é inaugurada no Centro de Juiz de Fora",
                "A Clínica Sorriso Pleno abriu as portas nesta segunda. A dentista Ana Paula Ribeiro, sócia da "
                "Clínica Sorriso Pleno, disse que a unidade terá 12 consultórios.")
    assert x.organizacao == "Clínica Sorriso Pleno"
    assert x.pessoa == "Ana Paula Ribeiro" and x.cargo
    assert x.confianca in ("media", "alta")


def test_orgao_publico_nao_vira_oportunidade():
    assert extrair("Prefeitura de Juiz de Fora anuncia obras", "A Prefeitura informou o cronograma.").nome is None


def test_datas_de_evento():
    ref = date(2026, 12, 7)
    assert data_evento("Encontro será no dia 12 de dezembro, às 8h30", ref) == datetime(2026, 12, 12, 8, 30)
    assert data_evento("Feira acontece em 15 de janeiro", ref) == datetime(2027, 1, 15)
    assert ja_aconteceu("O evento reuniu 300 empresários") and not ja_aconteceu("O evento vai reunir empresários")


# ---------- notícias ----------

def test_buscas_recentes_e_bing():
    assert "when%3A7d" in url_google('"Juiz de Fora" inaugura', 7)
    assert url_bing("x").startswith("https://www.bing.com/news/search?q=x&format=rss")
    assert link_real("https://www.bing.com/news/apiclick.aspx?ref=FexRss&url=https%3a%2f%2fportal.com%2fm") == "https://portal.com/m"


def test_noticia_usa_texto_completo_e_prefere_pessoa(db, cfg):
    cfg(noticias_buscas="", noticias_feeds="https://t.com/feed")
    agora = datetime.now()
    feeds = {"https://t.com/feed": _rss([
        ("Nova unidade é inaugurada em Juiz de Fora", "https://t.com/1",
         "O empresário Carlos Henrique Souza, fundador da Alfa Engenharia Ltda, inaugura nova unidade em Juiz de Fora.",
         agora - timedelta(hours=2)),
        ("Notícia velha: Padaria Pão Dourado inaugura em Juiz de Fora", "https://t.com/2", "Antiga.",
         agora - timedelta(days=30)),
    ])}
    res = coletores.executar(db, ColetorNoticias(feeds_xml=feeds))
    assert res.novos == 1
    op = db.query(Oportunidade).one()
    assert op.nome == "Carlos Henrique Souza" and op.tipo == "pessoa"
    assert op.organizacao == "Alfa Engenharia Ltda" and op.cargo


def test_noticia_le_corpo_da_materia_quando_permitido(db, cfg):
    cfg(noticias_buscas="", noticias_feeds="https://t.com/feed", noticias_ler_pagina=True)
    feeds = {"https://t.com/feed": _rss([("Empresa inaugura nova sede em Juiz de Fora", "https://t.com/3",
                                          "Investimento de expansão no Distrito Industrial.", datetime.now())])}
    paginas = {"https://t.com/3": "<html><body><article><p>A Construtora Horizonte Azul inaugurou a nova sede em Juiz "
                                  "de Fora, segundo o diretor Marcos Vieira Lima, que comanda a expansão.</p></article></body></html>"}
    coletores.executar(db, ColetorNoticias(feeds_xml=feeds, paginas=paginas))
    op = db.query(Oportunidade).one()
    assert op.organizacao == "Construtora Horizonte Azul"
    assert "Trecho da matéria" in op.contexto


# ---------- eventos ----------

def test_eventos_de_noticia_so_futuros(db, cfg):
    cfg(eventos_paginas="")
    agora = datetime.now()
    futuro = agora + timedelta(days=12)
    passado = agora - timedelta(days=3)
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
             "novembro", "dezembro"]
    fmt = lambda d: f"{d.day} de {meses[d.month - 1]}"  # noqa: E731
    feeds = {"https://news.google.com/rss/search?q=x": _rss([
        ("Encontro de Empresários de Juiz de Fora", "https://n/1",
         f"A ACIJF promove o encontro em Juiz de Fora no dia {fmt(futuro)}, às 19h.", agora),
        ("Palestra sobre liderança em Juiz de Fora", "https://n/2",
         f"A palestra acontece em Juiz de Fora no dia {fmt(passado)}.", agora),
        ("Feira de negócios reuniu 300 empresários em Juiz de Fora", "https://n/3",
         "O evento reuniu empresários da região.", agora),
    ])}
    coletores.executar(db, ColetorEventos(paginas_html={}, feeds_xml=feeds))
    evs = db.query(Evento).all()
    assert [e.titulo for e in evs] == ["Encontro de Empresários de Juiz de Fora"]
    assert evs[0].inicio == datetime(futuro.year, futuro.month, futuro.day, 19, 0)


# ---------- BrasilAPI ----------

def _cliente(respostas):
    chamadas = []

    def handler(req):
        chamadas.append(req.url.path)
        st, corpo = respostas.pop(0)
        return httpx.Response(st, json=corpo, headers={"Retry-After": "0"})
    return httpx.Client(transport=httpx.MockTransport(handler)), chamadas


def test_brasilapi_consulta_e_erros(monkeypatch):
    monkeypatch.setattr(brasilapi.time, "sleep", lambda s: None)
    c, chamadas = _cliente([(200, RESPOSTA)])
    assert brasilapi.consultar("11.222.333/0001-81", client=c)["razao_social"].startswith("SORRISO")
    assert chamadas == [f"/api/cnpj/v1/{CNPJ}"]
    with pytest.raises(brasilapi.CNPJInvalido):
        brasilapi.consultar("11.222.333/0001-00")
    c, _ = _cliente([(404, {"message": "não encontrado"})])
    with pytest.raises(brasilapi.CNPJNaoEncontrado):
        brasilapi.consultar(CNPJ, client=c)
    c, chamadas = _cliente([(429, {}), (429, {}), (429, {})])
    with pytest.raises(brasilapi.LimiteExcedido):
        brasilapi.consultar(CNPJ, client=c)
    assert len(chamadas) == 3
    c, _ = _cliente([(503, {}), (200, RESPOSTA)])
    assert brasilapi.consultar(CNPJ, client=c)["cnpj"] == CNPJ


def test_enriquecer_preenche_sem_presumir(db):
    op = Oportunidade(nome="Empresa 11.222.333/0001-81", tipo="empresa", fonte_tipo="manual", chave="t1")
    db.add(op)
    db.flush()
    e = brasilapi.enriquecer(db, op, CNPJ, dados=RESPOSTA)
    assert op.cnpj == CNPJ and op.organizacao == "SORRISO PLENO ODONTOLOGIA LTDA"
    assert op.setor == "Atividade odontológica" and e.abertura == date(2026, 10, 1)
    assert "não indica faturamento, renda ou patrimônio" in op.fatos
    assert "Ana Paula Ribeiro" in op.notas and "cnpj-verificado" in op.tags and op.nome == "Sorriso Pleno"
    # telefone, e-mail e capital social não são guardados
    cache = op.dados_brutos["brasilapi"]
    assert "email" not in cache and "ddd_telefone_1" not in cache and "capital_social" not in cache
    assert "contato@exemplo.com" not in (op.fatos + op.notas)
    # segunda consulta usa o cache (sem rede) e não duplica o bloco
    brasilapi.enriquecer(db, op)
    assert op.fatos.count("Dados cadastrais") == 1


def test_tela_e_api_de_enriquecimento(client, monkeypatch):
    monkeypatch.setattr(brasilapi, "consultar", lambda c, **kw: RESPOSTA)
    r = client.post("/oportunidades/nova", data={"nome": "Sorriso Pleno", "tipo": "empresa", "cnpj": "11.222.333/0001-81"})
    assert r.status_code == 200 and "Dados cadastrais" in r.text and "11.222.333/0001-81" in r.text
    url = str(r.url).split("?")[0].replace("http://testserver", "")
    assert "Dados cadastrais" in client.post(url + "/enriquecer").text
    op_id = url.rsplit("/", 1)[1]
    j = client.post(f"/api/v1/oportunidades/{op_id}/enriquecer").json()
    assert j["cnpj"] == CNPJ

    def falha(c, **kw):
        raise brasilapi.LimiteExcedido("Limite de consultas da BrasilAPI atingido.")
    monkeypatch.setattr(brasilapi, "consultar", falha)
    assert client.post(f"/api/v1/oportunidades/{op_id}/enriquecer").status_code == 429
    assert "Não foi possível consultar" in client.post(url + "/enriquecer").text


def test_coletor_enriquece_cnpj_citado(db, cfg, monkeypatch):
    cfg(brasilapi_auto=True)
    monkeypatch.setattr(brasilapi, "consultar", lambda c, **kw: RESPOSTA)
    resp = [{"gazettes": [{"territory_name": "Juiz de Fora", "date": date.today().isoformat(), "url": "https://qd/y.pdf",
                           "excerpts": [f"Concede alvará de funcionamento para ampliação da Clínica Sorriso Pleno, "
                                        f"CNPJ 11.222.333/0001-81, no Centro."]}]}]
    coletores.executar(db, ColetorDiarioOficial(respostas=resp))
    op = db.query(Oportunidade).one()
    assert op.cnpj == CNPJ and "cnpj-verificado" in op.tags


def test_migracao_adiciona_coluna_cnpj(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/antigo.db")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE oportunidades (id INTEGER PRIMARY KEY, nome VARCHAR(200))"))
    init_db(eng)
    assert "cnpj" in {col["name"] for col in inspect(eng).get_columns("oportunidades")}
