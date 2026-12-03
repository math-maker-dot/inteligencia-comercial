import zipfile
from datetime import date, datetime, timedelta

from email.utils import format_datetime

from app import coletores
from app.coletores.cnpj import ColetorCNPJ, FonteArquivos
from app.coletores.diario_oficial import ColetorDiarioOficial
from app.coletores.noticias import GOOGLE_NEWS, ColetorNoticias, extrair_entidade
from app.models import ExecucaoColetor, ItemColetado, Oportunidade
from app.services import tarefas

HOJE = date.today()


def _rss(itens):
    agora = format_datetime(datetime.now())
    corpo = "".join(f"<item><title>{t}</title><link>{l}</link><description>{d}</description><pubDate>{agora}</pubDate></item>"
                    for t, l, d in itens)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>Tribuna de Minas</title>{corpo}</channel></rss>'


def test_extrair_entidade():
    assert extrair_entidade("Clínica Sorriso Pleno inaugura unidade em Juiz de Fora - Tribuna de Minas") == "Clínica Sorriso Pleno"
    assert extrair_entidade("Grupo Bahamas anuncia expansão na Zona da Mata") == "Grupo Bahamas"


def test_noticias(db):
    feeds = {
        "https://tribunademinas.com.br/feed/": _rss([
            ("Padaria Pão Dourado inaugura segunda unidade em Juiz de Fora", "https://t.com/1", "Nova loja no Centro."),
            ("Chuva forte atinge Juiz de Fora", "https://t.com/2", "Defesa Civil em alerta."),
            ("Startup de Belo Horizonte abre escritório", "https://t.com/3", "Sem relação com a região."),
        ]),
    }
    col = ColetorNoticias(feeds_xml=feeds)
    res = coletores.executar(db, col)
    ops = db.query(Oportunidade).all()
    assert res.novos == 1 and len(ops) == 1
    op = ops[0]
    assert op.nome == "Padaria Pão Dourado" and op.fonte_tipo == "noticia" and op.fonte_url == "https://t.com/1"
    assert op.fonte_nome == "Tribuna de Minas" and op.abordagem and op.servicos
    assert len(tarefas.pendentes(db)) == 1
    # segunda execução não duplica
    res2 = coletores.executar(db, ColetorNoticias(feeds_xml=feeds))
    assert res2.novos == 0 and db.query(Oportunidade).count() == 1
    assert db.query(ExecucaoColetor).filter_by(status="ok").count() == 2


def test_noticias_fonte_fora_do_ar_nao_quebra(db):
    res = coletores.executar(db, ColetorNoticias(feeds_xml={}))
    assert res.novos == 0
    assert db.query(ExecucaoColetor).one().status == "ok"


def test_google_news_url():
    assert GOOGLE_NEWS.startswith("https://news.google.com/rss/search?q=")


def test_diario_oficial(db):
    resp = [{"total_gazettes": 1, "gazettes": [{
        "territory_name": "Juiz de Fora", "date": HOJE.isoformat(), "edition": "123", "url": "https://qd/x.pdf",
        "excerpts": ["Concede alvará para ampliação da sede da Metalúrgica Santa Cruz Ltda no Distrito Industrial.",
                     "Nomeia servidora para o cargo de assessora."],
    }]}]
    res = coletores.executar(db, ColetorDiarioOficial(respostas=resp))
    assert res.novos == 1
    op = db.query(Oportunidade).one()
    assert op.fonte_tipo == "diario_oficial" and op.etapa == "em_pesquisa"
    assert "Metalúrgica Santa Cruz" in op.nome


def _zip(pasta, nome, linhas):
    with zipfile.ZipFile(pasta / nome, "w") as z:
        z.writestr(nome.replace(".zip", ".CSV"), "\n".join(";".join(f'"{c}"' for c in l) for l in linhas).encode("latin-1"))


def _est(basico, ordem, fantasia, sit, inicio, cnae, mun, filial="1", bairro="CENTRO"):
    l = [""] * 30
    l[0], l[1], l[2], l[3], l[4], l[5] = basico, ordem, "10", filial, fantasia, sit
    l[10], l[11], l[17], l[19], l[20] = inicio.strftime("%Y%m%d"), cnae, bairro, "MG", mun
    l[27] = "privado@exemplo.com"  # e-mail não deve ser armazenado
    return l


def test_cnpj_pasta_local(db, tmp_path, monkeypatch):
    from app.config import get_settings
    mes = tmp_path / "2026-11"
    mes.mkdir()
    recente, antiga = HOJE - timedelta(days=10), HOJE - timedelta(days=400)
    _zip(mes, "Municipios.zip", [["4733", "JUIZ DE FORA"], ["4123", "BELO HORIZONTE"]])
    _zip(mes, "Cnaes.zip", [["8630504", "Atividade odontológica"], ["4712100", "Comércio varejista"]])
    _zip(mes, "Estabelecimentos0.zip", [
        _est("11111111", "0001", "SORRISO PLENO", "02", recente, "8630504", "4733"),
        _est("22222222", "0002", "", "02", recente, "4712100", "4733", filial="2"),
        _est("33333333", "0001", "MEI DO JOAO", "02", recente, "4712100", "4733"),
        _est("44444444", "0001", "ANTIGA", "02", antiga, "4712100", "4733"),
        _est("55555555", "0001", "BH LTDA", "02", recente, "4712100", "4123"),
        _est("66666666", "0001", "BAIXADA", "08", recente, "4712100", "4733"),
    ])
    _zip(mes, "Simples.zip", [["33333333", "S", "20260101", "", "S", "20260101", ""]])
    _zip(mes, "Empresas0.zip", [["11111111", "CLINICA SORRISO PLENO LTDA", "2062"], ["22222222", "MERCADO BOM PRECO SA", "2054"]])
    monkeypatch.setattr(get_settings(), "cnpj_pasta_local", str(tmp_path))
    res = coletores.executar(db, ColetorCNPJ(fonte=FonteArquivos(pasta_local=str(tmp_path))))
    nomes = sorted(o.nome for o in db.query(Oportunidade).all())
    assert nomes == ["MERCADO BOM PRECO SA", "SORRISO PLENO"], nomes
    assert res.novos == 2
    filial = db.query(Oportunidade).filter_by(nome="MERCADO BOM PRECO SA").one()
    assert "Nova filial" in filial.contexto and "filial" in filial.tags
    clinica = db.query(Oportunidade).filter_by(nome="SORRISO PLENO").one()
    assert clinica.setor == "Atividade odontológica" and clinica.cidade == "Juiz de Fora"
    assert "empresarial" in clinica.servicos and clinica.fonte_tipo == "cnpj"
    assert all("privado@exemplo.com" not in str(i.dados) for i in db.query(ItemColetado).all())
    assert all("privado@exemplo.com" not in (o.contexto or "") for o in db.query(Oportunidade).all())


def test_tela_fontes(client):
    r = client.get("/fontes")
    assert r.status_code == 200 and "Dados Abertos CNPJ" in r.text
