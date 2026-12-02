# Plataforma de Gestión para Talleres de Canto Independientes

Proyecto APT — Capstone (PTY4614), Duoc UC.

Aplicación web para que un profesor de canto independiente gestione en un solo lugar a sus alumnos, la asistencia, los objetivos de cada uno, el registro de práctica personal y las evaluaciones, en vez de depender de WhatsApp, planillas y cuadernos.

## Descripción

- **Qué hace:** centraliza ficha de alumno, asistencia por clase, objetivos/progreso, registro de práctica personal (canción practicada, logro, qué reforzar, autoevaluación 1-5) y evaluaciones con nota (escala 1.0–7.0) y comentario.
- **A quién va dirigido:** profesores de talleres de canto independientes con pocos alumnos, que hoy usan herramientas informales y para quienes un LMS institucional resulta sobredimensionado.
- **Qué problema resuelve:** registro de asistencia desordenado y dificultad para ver el avance de cada alumno más allá de la opinión del profesor.
- **Validación:** requerimientos levantados mediante entrevista con una profesora de talleres de canto independiente (usuaria real). Ella propuso el registro de práctica personal estilo journaling.

## Tecnologías

| Capa | Tecnología |
|---|---|
| Lenguaje / framework | Python 3.12, Flask |
| Base de datos | SQLite (modelo relacional) |
| Frontend | HTML (plantillas Jinja2) + CSS, sin dependencias externas |
| Servidor de aplicación | Gunicorn |
| Contenedores | Docker y Docker Compose |
| Pruebas | pytest |

## Cómo ejecutar el proyecto

### Con Docker (recomendado)

```bash
docker compose up --build
```

Abrir <http://localhost:8000>. Contraseña de demostración: `profe123`. Por defecto se cargan datos de ejemplo ficticios (`SEED_DEMO=1`).

Para cambiar la contraseña y la clave de sesión, crear un archivo `.env` junto a `docker-compose.yml`:

```
APP_PASSWORD=mi_clave_segura
SECRET_KEY=una_clave_larga_y_aleatoria
SEED_DEMO=0
```

Los datos se guardan en el volumen `taller_data`, así que persisten entre reinicios.

### Local, sin Docker

```bash
python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install -r requirements.txt
SEED_DEMO=1 flask --app app run
```

Abrir <http://127.0.0.1:5000>. Sin `APP_PASSWORD` definida, la app no pide contraseña (útil solo para desarrollo).

### Pruebas

```bash
pytest -q
```

## Integrantes y roles

| Integrante | Rol |
|---|---|
| José Soto Zúñiga | Proyecto individual: gestión del proyecto, diseño de datos, desarrollo y pruebas |

## Metodología de trabajo

Marco ágil adaptado a trabajo individual (Kanban), con iteraciones cortas alineadas a las tres fases de la asignatura. Cada módulo se considera terminado (Definition of Done) cuando cumple su objetivo específico, pasa sus pruebas funcionales y se muestra a la usuaria real para retroalimentación.

## Arquitectura de la solución

Aplicación monolítica cliente-servidor, desplegada en un contenedor. Se eligió un monolito simple por el tamaño del problema (un profesor, pocos alumnos) y el tiempo disponible: reduce la complejidad operativa a cambio de menor escalabilidad horizontal.

```mermaid
flowchart LR
    U[Profesor / navegador] -->|HTTP| G[Gunicorn]
    subgraph Contenedor Docker
        G --> F[Aplicación Flask<br/>rutas + validaciones]
        F --> T[Plantillas Jinja2<br/>HTML/CSS]
        F -->|SQL parametrizado| D[(SQLite)]
    end
    D --- V[(Volumen Docker<br/>taller_data)]
```

### Flujo principal: registrar asistencia

```mermaid
sequenceDiagram
    actor P as Profesor
    participant W as Flask
    participant DB as SQLite
    P->>W: POST /clases (fecha, tema)
    W->>DB: INSERT clase
    W-->>P: Redirige a la lista de asistencia
    P->>W: POST /clases/{id}/asistencia (alumnos presentes)
    W->>DB: UPSERT asistencia por cada alumno activo
    W-->>P: Confirmación
    P->>W: GET /alumnos/{id}
    W->>DB: Calcular % de asistencia
    W-->>P: Ficha con asistencia, objetivos, prácticas y notas
```

## Modelo de datos

Modelo relacional (ER clásico) con claves foráneas activas y restricciones `CHECK` para garantizar integridad (nota 1.0–7.0, autoevaluación 1–5, estados de objetivo válidos, una asistencia por alumno y clase).

```mermaid
erDiagram
    ALUMNO ||--o{ ASISTENCIA : registra
    CLASE  ||--o{ ASISTENCIA : tiene
    ALUMNO ||--o{ OBJETIVO : persigue
    ALUMNO ||--o{ PRACTICA : documenta
    ALUMNO ||--o{ EVALUACION : recibe

    ALUMNO {
        int id PK
        text nombre
        text email
        text telefono
        text fecha_ingreso
        int activo
    }
    CLASE {
        int id PK
        text fecha
        text tema
    }
    ASISTENCIA {
        int id PK
        int clase_id FK
        int alumno_id FK
        int presente
    }
    OBJETIVO {
        int id PK
        int alumno_id FK
        text descripcion
        text estado
        text fecha_creacion
    }
    PRACTICA {
        int id PK
        int alumno_id FK
        text fecha
        text cancion
        text logro
        text por_reforzar
        int autoevaluacion
    }
    EVALUACION {
        int id PK
        int alumno_id FK
        text fecha
        real nota
        text comentario
    }
```

## Requisitos no funcionales

| Aspecto | Qué se hizo |
|---|---|
| Seguridad | Acceso protegido por contraseña (comparación en tiempo constante); consultas SQL parametrizadas; escape automático de HTML (Jinja2) contra XSS; validación de datos en el servidor; credenciales por variables de entorno, no en el código |
| Portabilidad | Despliegue con Docker Compose, datos en volumen |
| Simplicidad / usabilidad | Interfaz mínima pensada para registrar una clase completa y consultar el progreso de un alumno en menos de un minuto |
| Rendimiento | Adecuado para la escala objetivo (un taller); SQLite con consultas simples |

## Plan de pruebas

Pruebas funcionales y de validación automatizadas con pytest (`tests/test_app.py`, 22 casos):

| Área | Qué se verifica |
|---|---|
| Alumnos | Crear, editar y consultar ficha; rechazo de nombre vacío; 404 si no existe |
| Asistencia | Cálculo de porcentaje; corrección de un registro ya guardado; rechazo de fecha de clase inválida |
| Evaluaciones | Notas válidas (incluye coma decimal); rechazo de notas fuera de 1.0–7.0 o no numéricas |
| Objetivos y práctica | Alta, cambio de estado, rechazo de estado inválido y de autoevaluación fuera de 1–5 |
| Seguridad | Redirección a login sin sesión; contraseña incorrecta; escape de HTML malicioso |

## Estado actual y alcance

**Implementado (MVP):** gestión de alumnos, clases y asistencia, objetivos y progreso, registro de práctica personal, evaluaciones, resumen general y acceso con contraseña.

**Pendiente / siguientes iteraciones:** perfiles diferenciados (acceso propio para cada alumno), pruebas de integración y de carga, diagramas UML de casos de uso y componentes, medición de voz con el micrófono, recordatorios y material de estudio.

**Fuera de alcance del MVP:** pagos, notificaciones push y aplicación móvil nativa.

## Innovación y valor agregado

- **¿Qué problema resuelve?** Ordena la gestión de un taller de canto pequeño y le da al alumno visibilidad de su propio avance, algo que hoy depende casi solo de la opinión del profesor.
- **¿Qué lo hace diferente?** Está pensado para la escala de un taller independiente (los LMS institucionales son sobredimensionados) e incluye un registro de práctica personal inspirado en apps de journaling, propuesto por la usuaria real.
- **¿Qué valor agrega?** Menos tiempo administrativo para el profesor, asistencia y progreso consultables en segundos, y mayor constancia del alumno entre clases.
