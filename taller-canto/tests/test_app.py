import re

import pytest

from app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db"), "APP_PASSWORD": ""})
    return app.test_client()


def id_desde_location(respuesta):
    return int(re.search(r"/(\d+)(?:/|$)", respuesta.headers["Location"]).group(1))


def crear_alumno(client, nombre="Ana Pérez"):
    r = client.post(
        "/alumnos",
        data={"nombre": nombre, "email": "ana@example.com", "telefono": "", "fecha_ingreso": "2026-03-01"},
    )
    assert r.status_code == 302
    return id_desde_location(r)


def crear_clase(client, fecha="2026-03-05", tema="Respiración"):
    r = client.post("/clases", data={"fecha": fecha, "tema": tema})
    assert r.status_code == 302
    return id_desde_location(r)


# ---------------------------------------------------------------- alumnos
def test_inicio_responde(client):
    assert client.get("/").status_code == 200


def test_crear_alumno_y_ver_ficha(client):
    alumno_id = crear_alumno(client, "Camila Rojas")
    r = client.get(f"/alumnos/{alumno_id}")
    assert r.status_code == 200
    assert "Camila Rojas" in r.get_data(as_text=True)


def test_crear_alumno_sin_nombre_se_rechaza(client):
    r = client.post("/alumnos", data={"nombre": "   "}, follow_redirects=True)
    assert "El nombre del alumno es obligatorio" in r.get_data(as_text=True)


def test_alumno_inexistente_da_404(client):
    assert client.get("/alumnos/999").status_code == 404


def test_editar_alumno(client):
    alumno_id = crear_alumno(client)
    client.post(f"/alumnos/{alumno_id}/editar", data={"nombre": "Ana María", "email": "", "telefono": ""})
    assert "Ana María" in client.get(f"/alumnos/{alumno_id}").get_data(as_text=True)


# ------------------------------------------------------------- asistencia
def test_asistencia_calcula_porcentaje(client):
    a1 = crear_alumno(client, "Presente")
    a2 = crear_alumno(client, "Ausente")
    clase_id = crear_clase(client)
    client.post(f"/clases/{clase_id}/asistencia", data={"presente": [str(a1)]})
    assert "100.0%" in client.get(f"/alumnos/{a1}").get_data(as_text=True)
    pagina_ausente = client.get(f"/alumnos/{a2}").get_data(as_text=True)
    assert "0.0%" in pagina_ausente and "100.0%" not in pagina_ausente


def test_asistencia_se_puede_corregir(client):
    a1 = crear_alumno(client)
    clase_id = crear_clase(client)
    client.post(f"/clases/{clase_id}/asistencia", data={})
    client.post(f"/clases/{clase_id}/asistencia", data={"presente": [str(a1)]})
    assert "100.0%" in client.get(f"/alumnos/{a1}").get_data(as_text=True)


def test_clase_con_fecha_invalida_se_rechaza(client):
    r = client.post("/clases", data={"fecha": "31-02-2026", "tema": "X"}, follow_redirects=True)
    assert "fecha válida" in r.get_data(as_text=True)


# ------------------------------------------------------------ evaluaciones
def test_evaluacion_valida_se_guarda(client):
    alumno_id = crear_alumno(client)
    client.post(f"/alumnos/{alumno_id}/evaluaciones", data={"nota": "5,5", "comentario": "Buen avance"})
    html = client.get(f"/alumnos/{alumno_id}").get_data(as_text=True)
    assert "5.5" in html and "Buen avance" in html


@pytest.mark.parametrize("nota", ["8", "0.5", "abc", ""])
def test_nota_fuera_de_rango_se_rechaza(client, nota):
    alumno_id = crear_alumno(client)
    r = client.post(
        f"/alumnos/{alumno_id}/evaluaciones",
        data={"nota": nota, "comentario": "no debe guardarse"},
        follow_redirects=True,
    )
    html = r.get_data(as_text=True)
    assert "entre 1.0 y 7.0" in html
    assert "no debe guardarse" not in html


# ------------------------------------------------------ objetivos y práctica
def test_objetivo_y_cambio_de_estado(client):
    alumno_id = crear_alumno(client)
    client.post(f"/alumnos/{alumno_id}/objetivos", data={"descripcion": "Sostener una nota"})
    html = client.get(f"/alumnos/{alumno_id}").get_data(as_text=True)
    assert "Sostener una nota" in html
    objetivo_id = int(re.search(r"/objetivos/(\d+)/estado", html).group(1))
    r = client.post(f"/objetivos/{objetivo_id}/estado", data={"estado": "logrado"}, follow_redirects=True)
    assert 'value="logrado" selected' in r.get_data(as_text=True)


def test_estado_de_objetivo_invalido_se_rechaza(client):
    alumno_id = crear_alumno(client)
    client.post(f"/alumnos/{alumno_id}/objetivos", data={"descripcion": "Meta"})
    html = client.get(f"/alumnos/{alumno_id}").get_data(as_text=True)
    objetivo_id = int(re.search(r"/objetivos/(\d+)/estado", html).group(1))
    r = client.post(f"/objetivos/{objetivo_id}/estado", data={"estado": "inventado"}, follow_redirects=True)
    assert "Estado de objetivo no válido" in r.get_data(as_text=True)


def test_practica_valida_se_guarda(client):
    alumno_id = crear_alumno(client)
    client.post(
        f"/alumnos/{alumno_id}/practicas",
        data={"cancion": "Ejercicio de escalas", "logro": "Llegué a la nota alta",
              "por_reforzar": "Respiración", "autoevaluacion": "4"},
    )
    html = client.get(f"/alumnos/{alumno_id}").get_data(as_text=True)
    assert "Ejercicio de escalas" in html and "4/5" in html


@pytest.mark.parametrize("auto", ["0", "6", "x", ""])
def test_practica_con_autoevaluacion_invalida_se_rechaza(client, auto):
    alumno_id = crear_alumno(client)
    r = client.post(
        f"/alumnos/{alumno_id}/practicas",
        data={"cancion": "No guardar", "autoevaluacion": auto},
        follow_redirects=True,
    )
    html = r.get_data(as_text=True)
    assert "entre 1 y 5" in html
    assert "No guardar" not in html


# -------------------------------------------------------------- seguridad
def test_con_password_se_exige_login(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "s.db"), "APP_PASSWORD": "clave123"})
    c = app.test_client()
    r = c.get("/alumnos")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert "incorrecta" in c.post("/login", data={"password": "mala"}).get_data(as_text=True)
    assert c.post("/login", data={"password": "clave123"}).status_code == 302
    assert c.get("/alumnos").status_code == 200


def test_texto_con_html_se_escapa(client):
    alumno_id = crear_alumno(client, "<script>alert(1)</script>")
    html = client.get(f"/alumnos/{alumno_id}").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
