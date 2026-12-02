"""Plataforma de gestión para talleres de canto independientes (MVP).

Flask + SQLite. Módulos: alumnos, clases/asistencia, objetivos,
registro de práctica personal y evaluaciones.
"""
import hmac
import os
import sqlite3
from datetime import date

from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS alumno (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre        TEXT NOT NULL,
    email         TEXT,
    telefono      TEXT,
    fecha_ingreso TEXT NOT NULL,
    activo        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS clase (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    tema  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asistencia (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    clase_id  INTEGER NOT NULL REFERENCES clase(id) ON DELETE CASCADE,
    alumno_id INTEGER NOT NULL REFERENCES alumno(id) ON DELETE CASCADE,
    presente  INTEGER NOT NULL CHECK (presente IN (0, 1)),
    UNIQUE (clase_id, alumno_id)
);

CREATE TABLE IF NOT EXISTS objetivo (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    alumno_id      INTEGER NOT NULL REFERENCES alumno(id) ON DELETE CASCADE,
    descripcion    TEXT NOT NULL,
    estado         TEXT NOT NULL DEFAULT 'pendiente'
                   CHECK (estado IN ('pendiente', 'en_progreso', 'logrado')),
    fecha_creacion TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS practica (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    alumno_id      INTEGER NOT NULL REFERENCES alumno(id) ON DELETE CASCADE,
    fecha          TEXT NOT NULL,
    cancion        TEXT NOT NULL,
    logro          TEXT,
    por_reforzar   TEXT,
    autoevaluacion INTEGER NOT NULL CHECK (autoevaluacion BETWEEN 1 AND 5)
);

CREATE TABLE IF NOT EXISTS evaluacion (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    alumno_id  INTEGER NOT NULL REFERENCES alumno(id) ON DELETE CASCADE,
    fecha      TEXT NOT NULL,
    nota       REAL NOT NULL CHECK (nota >= 1.0 AND nota <= 7.0),
    comentario TEXT
);
"""

ESTADOS = ("pendiente", "en_progreso", "logrado")


# ---------------------------------------------------------------- base de datos
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    get_db().executescript(SCHEMA)


def seed_demo():
    """Carga datos de ejemplo (ficticios) solo si la base está vacía."""
    db = get_db()
    if db.execute("SELECT COUNT(*) FROM alumno").fetchone()[0]:
        return
    alumnos = [
        ("Camila Rojas", "camila@example.com", "+56 9 1111 1111", "2026-03-02"),
        ("Matías Soto", "matias@example.com", "+56 9 2222 2222", "2026-03-02"),
        ("Valentina Díaz", "vale@example.com", "+56 9 3333 3333", "2026-03-09"),
        ("Joaquín Reyes", "joaquin@example.com", "+56 9 4444 4444", "2026-03-16"),
    ]
    for a in alumnos:
        db.execute(
            "INSERT INTO alumno (nombre, email, telefono, fecha_ingreso) VALUES (?,?,?,?)", a
        )
    clases = [
        ("2026-03-05", "Respiración y postura"),
        ("2026-03-12", "Calentamiento vocal"),
        ("2026-03-19", "Afinación y registro"),
    ]
    for c in clases:
        db.execute("INSERT INTO clase (fecha, tema) VALUES (?,?)", c)
    presentes = {
        1: (1, 1, 1, 0),
        2: (1, 0, 1, 1),
        3: (1, 1, 0, 1),
    }
    for clase_id, fila in presentes.items():
        for alumno_id, p in enumerate(fila, start=1):
            db.execute(
                "INSERT INTO asistencia (clase_id, alumno_id, presente) VALUES (?,?,?)",
                (clase_id, alumno_id, p),
            )
    db.execute(
        "INSERT INTO objetivo (alumno_id, descripcion, estado, fecha_creacion) VALUES "
        "(1, 'Sostener una nota larga sin perder afinación', 'en_progreso', '2026-03-05'),"
        "(1, 'Cantar una canción completa sin pausas', 'pendiente', '2026-03-05'),"
        "(2, 'Mejorar el control de la respiración', 'logrado', '2026-03-05')"
    )
    db.execute(
        "INSERT INTO practica (alumno_id, fecha, cancion, logro, por_reforzar, autoevaluacion) "
        "VALUES (1, '2026-03-14', 'Canción de práctica', 'Llegué a la nota alta',"
        " 'Respiración en el estribillo', 4)"
    )
    db.execute(
        "INSERT INTO evaluacion (alumno_id, fecha, nota, comentario) VALUES "
        "(1, '2026-03-19', 5.8, 'Buen avance en afinación'),"
        "(2, '2026-03-19', 6.2, 'Muy buen control del aire')"
    )
    db.commit()


# ------------------------------------------------------------------- utilidades
def parse_fecha(valor):
    try:
        return date.fromisoformat((valor or "").strip()).isoformat()
    except ValueError:
        return None


def parse_entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def parse_nota(valor):
    try:
        nota = float((valor or "").strip().replace(",", "."))
    except ValueError:
        return None
    return nota if 1.0 <= nota <= 7.0 else None


def stats_asistencia(db, alumno_id):
    fila = db.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(presente), 0) AS presentes "
        "FROM asistencia WHERE alumno_id = ?",
        (alumno_id,),
    ).fetchone()
    pct = round(100 * fila["presentes"] / fila["total"], 1) if fila["total"] else None
    return {"total": fila["total"], "presentes": fila["presentes"], "porcentaje": pct}


def get_alumno_or_404(alumno_id):
    alumno = get_db().execute("SELECT * FROM alumno WHERE id = ?", (alumno_id,)).fetchone()
    if alumno is None:
        abort(404)
    return alumno


# -------------------------------------------------------------------- aplicación
def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-cambiar-en-produccion"),
        DATABASE=os.environ.get("DATABASE_PATH", os.path.join(app.instance_path, "taller.db")),
        APP_PASSWORD=os.environ.get("APP_PASSWORD", ""),
        SEED_DEMO=os.environ.get("SEED_DEMO", "") == "1",
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE"]) or ".", exist_ok=True)
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()
        if app.config["SEED_DEMO"]:
            seed_demo()

    # ------------------------------------------------------------ autenticación
    @app.before_request
    def requerir_login():
        if not app.config["APP_PASSWORD"]:
            return None
        if request.endpoint in ("login", "static"):
            return None
        if not session.get("auth"):
            return redirect(url_for("login"))
        return None

    @app.route("/login", methods=("GET", "POST"))
    def login():
        if request.method == "POST":
            clave = request.form.get("password", "")
            if hmac.compare_digest(clave.encode(), app.config["APP_PASSWORD"].encode()):
                session["auth"] = True
                return redirect(url_for("index"))
            flash("Contraseña incorrecta.", "error")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------------ inicio
    @app.route("/")
    def index():
        db = get_db()
        filas = db.execute(
            """
            SELECT a.id, a.nombre,
              (SELECT COUNT(*) FROM asistencia s WHERE s.alumno_id = a.id) AS total_clases,
              (SELECT COALESCE(SUM(presente), 0) FROM asistencia s WHERE s.alumno_id = a.id) AS presentes,
              (SELECT ROUND(AVG(nota), 1) FROM evaluacion e WHERE e.alumno_id = a.id) AS promedio,
              (SELECT COUNT(*) FROM objetivo o WHERE o.alumno_id = a.id AND o.estado = 'logrado') AS logrados,
              (SELECT COUNT(*) FROM objetivo o WHERE o.alumno_id = a.id) AS objetivos
            FROM alumno a WHERE a.activo = 1 ORDER BY a.nombre
            """
        ).fetchall()
        resumen = []
        for f in filas:
            pct = round(100 * f["presentes"] / f["total_clases"], 1) if f["total_clases"] else None
            resumen.append({**dict(f), "porcentaje": pct})
        total_clases = db.execute("SELECT COUNT(*) FROM clase").fetchone()[0]
        return render_template("index.html", resumen=resumen, total_clases=total_clases)

    # ----------------------------------------------------------------- alumnos
    @app.route("/alumnos", methods=("GET", "POST"))
    def alumnos():
        db = get_db()
        if request.method == "POST":
            nombre = request.form.get("nombre", "").strip()
            fecha = parse_fecha(request.form.get("fecha_ingreso")) or date.today().isoformat()
            if not nombre:
                flash("El nombre del alumno es obligatorio.", "error")
            else:
                cur = db.execute(
                    "INSERT INTO alumno (nombre, email, telefono, fecha_ingreso) VALUES (?,?,?,?)",
                    (
                        nombre,
                        request.form.get("email", "").strip(),
                        request.form.get("telefono", "").strip(),
                        fecha,
                    ),
                )
                db.commit()
                flash("Alumno creado.", "ok")
                return redirect(url_for("alumno", alumno_id=cur.lastrowid))
        lista = db.execute("SELECT * FROM alumno WHERE activo = 1 ORDER BY nombre").fetchall()
        return render_template("alumnos.html", alumnos=lista, hoy=date.today().isoformat())

    @app.route("/alumnos/<int:alumno_id>")
    def alumno(alumno_id):
        db = get_db()
        a = get_alumno_or_404(alumno_id)
        return render_template(
            "alumno.html",
            a=a,
            asistencia=stats_asistencia(db, alumno_id),
            objetivos=db.execute(
                "SELECT * FROM objetivo WHERE alumno_id = ? ORDER BY id DESC", (alumno_id,)
            ).fetchall(),
            practicas=db.execute(
                "SELECT * FROM practica WHERE alumno_id = ? ORDER BY fecha DESC, id DESC",
                (alumno_id,),
            ).fetchall(),
            evaluaciones=db.execute(
                "SELECT * FROM evaluacion WHERE alumno_id = ? ORDER BY fecha DESC, id DESC",
                (alumno_id,),
            ).fetchall(),
            estados=ESTADOS,
            hoy=date.today().isoformat(),
        )

    @app.route("/alumnos/<int:alumno_id>/editar", methods=("POST",))
    def editar_alumno(alumno_id):
        get_alumno_or_404(alumno_id)
        nombre = request.form.get("nombre", "").strip()
        if not nombre:
            flash("El nombre del alumno es obligatorio.", "error")
        else:
            db = get_db()
            db.execute(
                "UPDATE alumno SET nombre = ?, email = ?, telefono = ? WHERE id = ?",
                (
                    nombre,
                    request.form.get("email", "").strip(),
                    request.form.get("telefono", "").strip(),
                    alumno_id,
                ),
            )
            db.commit()
            flash("Ficha actualizada.", "ok")
        return redirect(url_for("alumno", alumno_id=alumno_id))

    # ---------------------------------------------------------- clases/asistencia
    @app.route("/clases", methods=("GET", "POST"))
    def clases():
        db = get_db()
        if request.method == "POST":
            fecha = parse_fecha(request.form.get("fecha"))
            tema = request.form.get("tema", "").strip()
            if not fecha or not tema:
                flash("La clase necesita una fecha válida (AAAA-MM-DD) y un tema.", "error")
            else:
                cur = db.execute("INSERT INTO clase (fecha, tema) VALUES (?,?)", (fecha, tema))
                db.commit()
                flash("Clase creada. Marca la asistencia.", "ok")
                return redirect(url_for("asistencia", clase_id=cur.lastrowid))
        lista = db.execute(
            """
            SELECT c.*, COALESCE(SUM(s.presente), 0) AS presentes, COUNT(s.id) AS registrados
            FROM clase c LEFT JOIN asistencia s ON s.clase_id = c.id
            GROUP BY c.id ORDER BY c.fecha DESC, c.id DESC
            """
        ).fetchall()
        return render_template("clases.html", clases=lista, hoy=date.today().isoformat())

    @app.route("/clases/<int:clase_id>/asistencia", methods=("GET", "POST"))
    def asistencia(clase_id):
        db = get_db()
        clase = db.execute("SELECT * FROM clase WHERE id = ?", (clase_id,)).fetchone()
        if clase is None:
            abort(404)
        activos = db.execute("SELECT id, nombre FROM alumno WHERE activo = 1 ORDER BY nombre").fetchall()
        if request.method == "POST":
            presentes = set(request.form.getlist("presente"))
            for al in activos:
                db.execute(
                    "INSERT INTO asistencia (clase_id, alumno_id, presente) VALUES (?,?,?) "
                    "ON CONFLICT(clase_id, alumno_id) DO UPDATE SET presente = excluded.presente",
                    (clase_id, al["id"], 1 if str(al["id"]) in presentes else 0),
                )
            db.commit()
            flash("Asistencia guardada.", "ok")
            return redirect(url_for("clases"))
        registros = {
            r["alumno_id"]: r["presente"]
            for r in db.execute("SELECT alumno_id, presente FROM asistencia WHERE clase_id = ?", (clase_id,))
        }
        return render_template("asistencia.html", clase=clase, alumnos=activos, registros=registros)

    # ---------------------------------------------------- objetivos / progreso
    @app.route("/alumnos/<int:alumno_id>/objetivos", methods=("POST",))
    def nuevo_objetivo(alumno_id):
        get_alumno_or_404(alumno_id)
        descripcion = request.form.get("descripcion", "").strip()
        if not descripcion:
            flash("Describe el objetivo.", "error")
        else:
            db = get_db()
            db.execute(
                "INSERT INTO objetivo (alumno_id, descripcion, fecha_creacion) VALUES (?,?,?)",
                (alumno_id, descripcion, date.today().isoformat()),
            )
            db.commit()
            flash("Objetivo agregado.", "ok")
        return redirect(url_for("alumno", alumno_id=alumno_id))

    @app.route("/objetivos/<int:objetivo_id>/estado", methods=("POST",))
    def estado_objetivo(objetivo_id):
        db = get_db()
        obj = db.execute("SELECT * FROM objetivo WHERE id = ?", (objetivo_id,)).fetchone()
        if obj is None:
            abort(404)
        estado = request.form.get("estado")
        if estado not in ESTADOS:
            flash("Estado de objetivo no válido.", "error")
        else:
            db.execute("UPDATE objetivo SET estado = ? WHERE id = ?", (estado, objetivo_id))
            db.commit()
            flash("Estado del objetivo actualizado.", "ok")
        return redirect(url_for("alumno", alumno_id=obj["alumno_id"]))

    # ------------------------------------------------- registro de práctica
    @app.route("/alumnos/<int:alumno_id>/practicas", methods=("POST",))
    def nueva_practica(alumno_id):
        get_alumno_or_404(alumno_id)
        fecha = parse_fecha(request.form.get("fecha")) or date.today().isoformat()
        cancion = request.form.get("cancion", "").strip()
        auto = parse_entero(request.form.get("autoevaluacion"))
        if not cancion:
            flash("Indica qué canción o ejercicio practicaste.", "error")
        elif auto is None or not 1 <= auto <= 5:
            flash("La autoevaluación debe ser un número entre 1 y 5.", "error")
        else:
            db = get_db()
            db.execute(
                "INSERT INTO practica (alumno_id, fecha, cancion, logro, por_reforzar, autoevaluacion) "
                "VALUES (?,?,?,?,?,?)",
                (
                    alumno_id,
                    fecha,
                    cancion,
                    request.form.get("logro", "").strip(),
                    request.form.get("por_reforzar", "").strip(),
                    auto,
                ),
            )
            db.commit()
            flash("Práctica registrada.", "ok")
        return redirect(url_for("alumno", alumno_id=alumno_id))

    # ---------------------------------------------------------- evaluaciones
    @app.route("/alumnos/<int:alumno_id>/evaluaciones", methods=("POST",))
    def nueva_evaluacion(alumno_id):
        get_alumno_or_404(alumno_id)
        nota = parse_nota(request.form.get("nota"))
        fecha = parse_fecha(request.form.get("fecha")) or date.today().isoformat()
        if nota is None:
            flash("La nota debe estar entre 1.0 y 7.0.", "error")
        else:
            db = get_db()
            db.execute(
                "INSERT INTO evaluacion (alumno_id, fecha, nota, comentario) VALUES (?,?,?,?)",
                (alumno_id, fecha, nota, request.form.get("comentario", "").strip()),
            )
            db.commit()
            flash("Evaluación registrada.", "ok")
        return redirect(url_for("alumno", alumno_id=alumno_id))

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
