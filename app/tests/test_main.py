import fakeredis
from fastapi.testclient import TestClient

import main


def test_poll_inicial_sin_votos(client):
    response = client.get("/api/poll")
    assert response.status_code == 200
    data = response.json()
    assert data["question"] == main.POLL_QUESTION
    assert [o["name"] for o in data["options"]] == main.POLL_OPTIONS
    assert all(o["votes"] == 0 for o in data["options"])


def test_votar_incrementa_conteo(client):
    opcion = main.POLL_OPTIONS[0]
    client.post("/api/vote", params={"option": opcion})
    response = client.post("/api/vote", params={"option": opcion})
    assert response.status_code == 200
    votos = {o["name"]: o["votes"] for o in response.json()["options"]}
    assert votos[opcion] == 2

    # El voto queda guardado: una lectura posterior lo devuelve.
    votos = {o["name"]: o["votes"] for o in client.get("/api/poll").json()["options"]}
    assert votos[opcion] == 2


def test_opcion_invalida_devuelve_400(client):
    response = client.post("/api/vote", params={"option": "Opción inexistente"})
    assert response.status_code == 400


def test_version_texto_plano(client):
    response = client.get("/version")
    assert response.status_code == 200
    assert response.text == main.APP_VERSION
    assert response.headers["content-type"].startswith("text/plain")


def test_header_version_en_todas_las_respuestas(client):
    for ruta in ["/", "/api/poll", "/version", "/healthz", "/readyz", "/static/styles.css", "/no-existe"]:
        response = client.get(ruta)
        assert response.headers["X-App-Version"] == main.APP_VERSION, ruta


def test_index_muestra_version(client):
    response = client.get("/")
    assert response.status_code == 200
    assert main.APP_VERSION in response.text
    assert "__APP_VERSION__" not in response.text


def test_index_v2_autocontenido(client):
    # v2: CSS y JS incrustados, para que la página venga entera del mismo pod.
    html = client.get("/").text
    for marcador in ["__STYLES__", "__SCRIPT__", "__THEME__"]:
        assert marcador not in html
    assert ".bar-fill" in html            # gráfico de barras en CSS
    assert "¡Gracias por votar!" in html  # mensaje tras votar
    assert 'id="total"' in html           # total de votos


def test_index_tema_rojo_con_bug(client, monkeypatch):
    monkeypatch.setattr(main, "SIMULATE_BUG", True)
    assert '<body class="theme-bug">' in client.get("/").text


def test_static_sigue_disponible_para_paginas_v1(client):
    # Las páginas v1 piden /static/* por separado; deben seguir funcionando
    # mientras conviven v1 y v2 en el canary.
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_healthz(client):
    assert client.get("/healthz").status_code == 200


def test_readyz_con_redis(client):
    assert client.get("/readyz").status_code == 200


def test_readyz_sin_redis_devuelve_503():
    # Servidor fake "desconectado": cualquier comando lanza ConnectionError.
    server = fakeredis.FakeServer()
    server.connected = False
    caido = fakeredis.FakeRedis(server=server, decode_responses=True)
    main.app.dependency_overrides[main.get_redis] = lambda: caido
    try:
        client = TestClient(main.app)
        assert client.get("/readyz").status_code == 503
        # La liveness no depende de Redis: el pod no debe reiniciarse por eso.
        assert client.get("/healthz").status_code == 200
    finally:
        main.app.dependency_overrides.clear()


def test_simulate_bug_rompe_solo_la_api(client, monkeypatch):
    monkeypatch.setattr(main, "SIMULATE_BUG", True)
    assert client.get("/api/poll").status_code == 500
    assert client.post("/api/vote", params={"option": main.POLL_OPTIONS[0]}).status_code == 500
    # Las probes y la UI siguen funcionando: Kubernetes ve el pod "sano".
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200
    assert client.get("/version").status_code == 200
    assert client.get("/").status_code == 200
