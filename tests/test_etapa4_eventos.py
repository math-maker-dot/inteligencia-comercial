import json
from datetime import date, datetime, timedelta

from app import coletores
from app.coletores.eventos import ColetorEventos, eventos_de_html
from app.models import Evento
from app.services import eventos as svc
from app.services import tarefas

FUT = datetime.now().replace(microsecond=0) + timedelta(days=10)


def _html(evs):
    return f'<html><head><script type="application/ld+json">{json.dumps(evs)}</script></head><body></body></html>'


def test_avaliar():
    a = svc.avaliar("Café Empresarial ACIJF: networking para empreendedores", cidade="Juiz de Fora", inicio=FUT)
    assert a["relevancia"] >= 60 and "empreendedores" in a["publico"]
    b = svc.avaliar("Show de rock no Cultural", cidade="Juiz de Fora", inicio=FUT)
    assert b["relevancia"] < 20
    c = svc.avaliar("Workshop de gestão", cidade="Juiz de Fora", inicio=datetime.now() - timedelta(days=3))
    assert "já aconteceu" in c["justificativa"]


def test_jsonld():
    html = _html({"@context": "https://schema.org", "@graph": [
        {"@type": "BusinessEvent", "name": "Fórum de Inovação da Zona da Mata", "startDate": FUT.isoformat() + "-03:00",
         "location": {"@type": "Place", "name": "Centro de Convenções", "address": {"addressLocality": "Juiz de Fora"}},
         "organizer": {"name": "Sebrae Minas"}, "url": "https://ex.com/forum"},
        {"@type": "Organization", "name": "Não é evento"}]})
    evs = eventos_de_html(html, "https://ex.com/agenda")
    assert len(evs) == 1 and evs[0]["cidade"] == "Juiz de Fora" and evs[0]["organizador"] == "Sebrae Minas"


def test_coletor_e_fluxo_de_status(db):
    paginas = {"https://www.sympla.com.br/eventos/juiz-de-fora-mg": _html([
        {"@type": "Event", "name": "Encontro de Empresários e Networking", "startDate": FUT.isoformat(),
         "location": {"name": "Hotel X", "address": {"addressLocality": "Juiz de Fora"}}},
        {"@type": "Event", "name": "Festa infantil de verão", "startDate": FUT.isoformat(),
         "location": {"address": {"addressLocality": "Juiz de Fora"}}},
        {"@type": "Event", "name": "Congresso de negócios em Recife", "startDate": FUT.isoformat(),
         "location": {"address": {"addressLocality": "Recife"}}},
    ])}
    res = coletores.executar(db, ColetorEventos(paginas_html=paginas, feeds_xml={}))
    assert res.novos == 1
    ev = db.query(Evento).one()
    assert ev.titulo.startswith("Encontro de Empresários") and ev.objetivo and ev.plano
    svc.mudar_status(db, ev, "interesse")
    db.commit()
    titulos = [t.titulo for t in tarefas.pendentes(db)]
    assert any(t.startswith("Fazer inscrição") for t in titulos)
    assert any(t.startswith("Participar") for t in titulos)
    assert any(t.startswith("Preparar-se") for t in titulos)
    svc.mudar_status(db, ev, "interesse")  # não duplica
    svc.mudar_status(db, ev, "participou")
    db.commit()
    assert len(tarefas.pendentes(db)) == 4
    assert coletores.executar(db, ColetorEventos(paginas_html=paginas, feeds_xml={})).novos == 0


def test_telas(client):
    r = client.post("/eventos/novo", data={"titulo": "Palestra de liderança na ACIJF", "cidade": "Juiz de Fora",
                                           "inicio": FUT.strftime("%Y-%m-%dT%H:%M")})
    assert r.status_code == 200 and "Objetivo de networking" in r.text
    url = str(r.url).replace("http://testserver", "")
    r = client.post(url + "/status", data={"status": "inscrito"})
    assert "Participar: Palestra" in r.text
    assert "Comunidades para acompanhar" in client.get("/eventos").text
    assert "Palestra de liderança" in client.get("/").text
    r = client.get("/oportunidades/nova?fonte_tipo=evento&fonte_nome=Palestra")
    assert 'value="Palestra"' in r.text
