import json
from datetime import datetime

from app import coletores
from app.coletores.instagram import ColetorInstagram
from app.config import get_settings
from app.models import Aprovacao, Oportunidade
from app.services import aprovacoes, integracao
from app.services import oportunidades as ops

AGORA = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+0000")


def test_instagram_perfis_e_hashtags(db, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "instagram_perfis", "padariapao")
    monkeypatch.setattr(cfg, "instagram_hashtags", "inauguracaojf")
    fake = {
        "perfil:padariapao": {"name": "Padaria Pão Dourado", "website": "https://pao.com", "media": {"data": [
            {"caption": "Inauguramos hoje nossa segunda unidade no Alto dos Passos!", "permalink": "https://ig/p/1", "timestamp": AGORA},
            {"caption": "Promoção de pão de queijo", "permalink": "https://ig/p/2", "timestamp": AGORA},
        ]}},
        "hashtag:inauguracaojf": [{"caption": "Abrimos o novo consultório em Juiz de Fora #inauguracaojf",
                                   "permalink": "https://ig/p/3", "timestamp": AGORA}],
    }
    res = coletores.executar(db, ColetorInstagram(respostas=fake))
    assert res.novos == 2
    perfil = db.query(Oportunidade).filter_by(fonte_nome="@padariapao").one()
    assert perfil.chave == "instagram:@padariapao" and "Instagram: @padariapao" in perfil.canais
    tag = db.query(Oportunidade).filter_by(fonte_nome="#inauguracaojf").one()
    assert tag.etapa == "em_pesquisa"
    # nova publicação do mesmo perfil atualiza em vez de duplicar
    fake["perfil:padariapao"]["media"]["data"].append(
        {"caption": "Estamos contratando 10 pessoas para a expansão!", "permalink": "https://ig/p/4", "timestamp": AGORA})
    coletores.executar(db, ColetorInstagram(respostas=fake))
    assert db.query(Oportunidade).filter_by(fonte_nome="@padariapao").count() == 1
    db.refresh(perfil)
    assert "https://ig/p/4" in perfil.notas


def test_instagram_sem_configuracao_nao_faz_nada(db):
    assert ColetorInstagram().coletar(db) == []


def test_lead_schema(db):
    o = ops.criar(db, nome="Ana", servicos=["previdencia"], pontuacao=70, prioridade="alta")
    lead = integracao.lead(o)
    assert lead["schema"] == "inteligencia-comercial/lead@1" and lead["score"] == 70
    assert lead["servicos"][0]["nome"].startswith("Previdência")


def test_integracao_exige_aprovacao(db, monkeypatch):
    enviados = []
    monkeypatch.setattr(integracao, "enviar_webhook", lambda o: enviados.append(o.id))
    o = ops.criar(db, nome="Ana")
    ap = aprovacoes.propor_integracao(db, o)
    assert enviados == []  # nada enviado ao propor
    assert aprovacoes.propor_integracao(db, o) is None
    aprovacoes.decidir(db, ap, "aprovada")
    assert enviados == [o.id] and ap.status == "executada"


def test_integracao_falha_fica_registrada(db, monkeypatch):
    def falha(o):
        raise RuntimeError("fora do ar")
    monkeypatch.setattr(integracao, "enviar_webhook", falha)
    o = ops.criar(db, nome="Ana")
    ap = aprovacoes.propor_integracao(db, o)
    aprovacoes.decidir(db, ap, "aprovada")
    assert ap.status == "aprovada" and "fora do ar" in ap.observacao


def test_assinatura_webhook(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_token", "segredo")
    assert len(integracao.assinatura(b"{}")) == 64


def test_api(client, monkeypatch):
    r = client.post("/api/v1/oportunidades", json={
        "nome": "Bruno Melo", "organizacao": "Construtora Melo", "cidade": "Juiz de Fora", "fonte_tipo": "indicacao",
        "contexto": "Bruno Melo iniciou as obras da nova sede própria da Construtora Melo.", "chave_externa": "sdr-42"})
    assert r.status_code == 201
    lead = r.json()
    assert lead["score"] > 0 and lead["servicos"]
    assert client.post("/api/v1/oportunidades", json={"nome": "x", "chave_externa": "sdr-42"}).json()["id"] == lead["id"]
    r = client.post(f"/api/v1/oportunidades/{lead['id']}/interacoes", json={"resumo": "Ligação do SDR: pediu contato em janeiro",
                                                                            "canal": "Telefone", "proxima_acao": "Ligar em janeiro"})
    assert r.json()["etapa"] == "contato_iniciado" and r.json()["proxima_acao"] == "Ligar em janeiro"
    assert client.get("/api/v1/oportunidades").json()["total"] == 1
    assert client.get("/api/v1/tarefas").status_code == 200
    assert client.get("/api/v1/eventos").status_code == 200
    monkeypatch.setattr(get_settings(), "api_token", "abc")
    assert client.get("/api/v1/oportunidades").status_code == 401
    assert client.get("/api/v1/oportunidades", headers={"Authorization": "Bearer abc"}).status_code == 200


def test_telas(client):
    r = client.post("/oportunidades/nova", data={"nome": "Lia", "contexto": "Lia abriu o escritório.", "analisar": "1"})
    url = str(r.url).replace("http://testserver", "")
    r = client.post(url + "/integrar")
    assert "Enviar a oportunidade" in r.text
    csv = client.get("/oportunidades/exportar.csv")
    assert csv.status_code == 200 and "Lia" in csv.text
