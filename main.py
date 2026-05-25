from fastapi import FastAPI, Request, HTTPException, WebSocket, UploadFile, File, Form, WebSocketDisconnect
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from pydantic import BaseModel
from db import Database
import uuid
from dataclasses import dataclass, field
from typing import Optional
from pymysql.err import IntegrityError
import shutil
import os
import json

load_dotenv()


app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
db = Database()

class Estudiante(BaseModel):
    cedula: str
    nombre: str
    apellido_1: str
    apellido_2: str
    nivel: str

class CrearSalaRequest(BaseModel):
    nombre: str

MAX_MESAS = 2

@dataclass
class Sala:
    codigo: str
    nombre: str 
    supervisor_ws: Optional[WebSocket] = None
    mesas_ws: list[WebSocket] = field(default_factory=list)  # máx 2
    status: str = "waiting"   # waiting | active | closed
    estudiante_activo: Optional[dict] = None

    def mesa_count(self) -> int:
        return len(self.mesas_ws)

    def tiene_supervisor(self) -> bool:
        return self.supervisor_ws is not None

    async def broadcast(self, mensaje: dict):
        data = json.dumps(mensaje)
        todos = ([self.supervisor_ws] if self.supervisor_ws else []) + self.mesas_ws
        for ws in todos:
            try:
                await ws.send_text(data)
            except Exception:
                pass

    async def broadcast_mesas(self, mensaje: dict):
        data = json.dumps(mensaje)
        for ws in self.mesas_ws:
            try:
                await ws.send_text(data)
            except Exception:
                pass

salas: dict[str, Sala] = {}

def crear_sala(nombre: str) -> Sala:
    codigo = str(uuid.uuid4())[:6].upper()
    sala = Sala(codigo=codigo, nombre=nombre)
    salas[codigo] = sala
    return sala

def obtener_sala(codigo: str) -> Optional[Sala]:
    return salas.get(codigo)

def eliminar_sala(codigo: str):
    salas.pop(codigo, None)

db.connect(
    host=os.getenv("DB_HOST"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    database=os.getenv("DB_NAME"),
    port=os.getenv("DB_PORT")
)

templates = Jinja2Templates(directory="templates")

@app.get("/estudiantes")
def get_estudiantes():
    estudiantes = db.select("SELECT * FROM Estudiantes")
    if estudiantes:
        return estudiantes
    else:
        raise HTTPException(
            status_code=404,
            detail="No hay estudiantes registrados"
        )
@app.post("/estudiantes/bulk")
def bulk_estudiantes(estudiantes: list[Estudiante]):
    if not estudiantes:
        raise HTTPException(status_code=400, detail="La lista está vacía")

    for e in estudiantes:
        try:
            db.insert(
                "INSERT INTO Estudiantes (cedula, nombre, apellido_1, apellido_2, nivel) VALUES (%s, %s, %s, %s, %s)",
                (e.cedula, e.nombre, e.apellido_1, e.apellido_2, e.nivel)
            )
        except IntegrityError:
            pass

    return {"insertados": len(estudiantes)}

@app.post("/estudiantes")
def add_estudiantes(estudiante: Estudiante):
    query = """
    INSERT INTO Estudiantes
    (cedula, Nombre, apellido_1, apellido_2, nivel)
    VALUES (%s, %s, %s, %s, %s)
    """
    try:
        id_estudiante = db.insert(query=query, params=(estudiante.cedula, estudiante.nombre, estudiante.apellido_1, estudiante.apellido_2, estudiante.nivel))
        return {
            "success": True,
            "usuario": id_estudiante
        }
    except IntegrityError as e:
        raise HTTPException(
            status_code=409,
            detail="La cedula ya existe"
        )


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.get("/tribunal")
def tribunal_panel(request: Request):
    return templates.TemplateResponse(request=request, name="tribunal_panel.html")

@app.get("/partidos")
def get_partidos():
    partidos = db.select("SELECT * FROM Partidos_Politicos")
    if partidos:
        return partidos
    raise HTTPException(status_code=404, detail="No hay partidos registrados")
@app.post("/partidos")
def crear_partido(
    nombre:            str        = Form(...),
    siglas:            str        = Form(...),
    lema:              str        = Form(...),
    nombre_presidente: str        = Form(...),
    foto_bandera:      UploadFile = File(...),
    foto_presidente:   UploadFile = File(...),
):
    ext_bandera    = foto_bandera.filename.rsplit(".", 1)[-1]
    ext_presidente = foto_presidente.filename.rsplit(".", 1)[-1]

    nombre_bandera    = f"bandera_{siglas.lower()}.{ext_bandera}"
    nombre_presidente_file = f"presidente_{siglas.lower()}.{ext_presidente}"

    os.makedirs("static/partidos", exist_ok=True)

    with open(f"static/partidos/{nombre_bandera}", "wb") as f:
        shutil.copyfileobj(foto_bandera.file, f)

    with open(f"static/partidos/{nombre_presidente_file}", "wb") as f:
        shutil.copyfileobj(foto_presidente.file, f)

    url_bandera    = f"/static/partidos/{nombre_bandera}"
    url_presidente = f"/static/partidos/{nombre_presidente_file}"

    id_partido = db.insert(
        "INSERT INTO Partidos_Politicos (nombre, siglas, lema, nombre_presidente, foto_bandera, foto_presidente) VALUES (%s, %s, %s, %s, %s, %s)",
        (nombre, siglas, lema, nombre_presidente, url_bandera, url_presidente)
    )
    db.insert("INSERT INTO Contador_Votos(id_partido) VALUES (%s)", params=(id_partido, ))
    return {"mensaje": "Partido creado", "siglas": siglas}

@app.get("/salas")
def listar_salas():
    return [
        {
            "codigo": c,
            "nombre": s.nombre,
            "status": s.status,
            "mesas": s.mesa_count(),
            "supervisor": s.tiene_supervisor()
        }
        for c, s in salas.items()
    ]
@app.get("/mesas")
def mesas_panel(request: Request):
    return templates.TemplateResponse(request=request, name="mesas.html")

@app.post("/salas")
def post_crear_sala(body: CrearSalaRequest):
    if not body.nombre.strip():
        raise HTTPException(status_code=400, detail="El nombre no puede estar vacío")
    sala = crear_sala(body.nombre.strip())
    return {"codigo": sala.codigo, "nombre": sala.nombre, "status": sala.status}

@app.get("/salas/{codigo}")
def get_sala(codigo: str):
    sala = obtener_sala(codigo.upper())
    if not sala:
        raise HTTPException(status_code=404, detail="Sala no encontrada")
    return {
        "codigo": sala.codigo,
        "status": sala.status,
        "mesa_conectada": sala.mesa_ws is not None,
        "supervisor_conectado": sala.supervisor_ws is not None,
    }

# ── WebSocket: Supervisor ─────────────────────────────────────
@app.websocket("/ws/supervisor/{codigo}")
async def ws_supervisor(websocket: WebSocket, codigo: str):
    sala = obtener_sala(codigo.upper())
    if not sala:
        await websocket.close(code=4004); return

    await websocket.accept()
    sala.supervisor_ws = websocket
    await sala.broadcast({"event": "supervisor_conectado", "mesas": sala.mesa_count()})
    if sala.status == "active":
        await websocket.send_text(json.dumps({"event": "sala_abierta"}))
    try:
        while True:
            data = await websocket.receive_json()
            event = data.get("event")

            if event == "abrir_sala":
                sala.status = "active"
                await sala.broadcast({"event": "sala_abierta"})
            elif event == "decision_voto":
                decision = data.get("decision")
                id_partido = data.get("id_partido")
                cedula = data.get("cedula")
                mesa = data.get("mesa")
                if decision == "aceptar":
                    try:
                        existe = db.select(
                            "SELECT 1 FROM Voto WHERE Cedula_votante = %s",
                            (cedula,)
                        )
                        if existe:
                            await sala.supervisor_ws.send_text(json.dumps({
                                "event": "error_voto",
                                "mensaje": "El estudiante ya votó"
                            }))
                            continue

                        db.execute("""
                            INSERT INTO Contador_Votos (id_partido, Mesa, Cantidad_Votos)
                            VALUES (%s, %s, 1)
                            ON DUPLICATE KEY UPDATE Cantidad_Votos = Cantidad_Votos + 1
                        """, (id_partido, mesa))

                        db.insert(
                            "INSERT INTO Voto (Cedula_votante, Valido, Mesa) VALUES (%s, TRUE, %s)",
                            (cedula, mesa)
                        )

                        await sala.broadcast({"event": "voto_aceptado", "cedula": cedula})

                    except Exception as e:
                        try:
                            db.insert(
                                "INSERT INTO Voto (Cedula_votante, Valido, Mesa) VALUES (%s, FALSE, %s)",
                                (cedula, mesa)
                            )
                        except Exception:
                            pass
                        print(e)
                        await sala.supervisor_ws.send_text(json.dumps({
                            "event": "error_voto",
                            "mensaje": str(e)
                        }))

                else:
                    try:
                        existe = db.select(
                            "SELECT 1 FROM Voto WHERE Cedula_votante = %s",
                            (cedula,)
                        )
                        if not existe:
                            db.insert(
                                "INSERT INTO Voto (Cedula_votante, Valido, Mesa) VALUES (%s, FALSE, %s)",
                                (cedula, mesa)
                            )
                    except Exception as e:
                        print("Error registrando voto inválido:", e)

                    await sala.supervisor_ws.send_text(json.dumps({
                        "event": "voto_rechazado_confirmado",
                        "cedula": cedula
                    }))

            elif event == "cerrar_sala":
                sala.status = "closed"
                await sala.broadcast({"event": "sala_cerrada"})

            elif event == "llamar_estudiante":
                sala.estudiante_activo = data.get("estudiante")
                await sala.broadcast_mesas({
                    "event": "estudiante_llamado",
                    "estudiante": sala.estudiante_activo
                })

            else:
                # cualquier otro comando del supervisor → broadcast a mesas
                await sala.broadcast_mesas({"event": "supervisor_cmd", "data": data})

    except WebSocketDisconnect:
        sala.supervisor_ws = None
        sala.status = "waiting"
        await sala.broadcast_mesas({"event": "supervisor_desconectado"})

@app.post("/votos/registrar")
def registrar_voto(body: dict):
    id_partido = body.get("id_partido")
    if not id_partido:
        raise HTTPException(status_code=400, detail="Falta id_partido")

    affected = db.execute(
        "UPDATE Contador_Votos SET Cantidad_Votos = Cantidad_Votos + 1 WHERE id_partido = %s",
        (id_partido,)
    )
    if affected == 0:
        raise HTTPException(status_code=404, detail="Partido no encontrado")
    return {"ok": True}

# ── WebSocket: Mesa ───────────────────────────────────────────
@app.websocket("/ws/mesa/{codigo}")
async def ws_mesa(websocket: WebSocket, codigo: str):
    sala = obtener_sala(codigo.upper())
    if not sala:
        await websocket.close(code=4004); return

    if sala.mesa_count() >= MAX_MESAS:
        await websocket.close(code=4008); return  # sala llena

    await websocket.accept()

    mesa_num = sala.mesa_count() + 1  # 1 o 2
    sala.mesas_ws.append(websocket)

    # notificar a supervisor y a la otra mesa
    await sala.broadcast({
        "event": "mesa_conectada",
        "mesa_num": mesa_num,
        "total_mesas": sala.mesa_count()
    })
    if sala.status == "active":
        await websocket.send_text(json.dumps({"event": "sala_abierta"}))
    try:
        while True:
            data = await websocket.receive_json()
            event = data.get("event")
            if event == "solicitar_voto":
                cedula = data.get("cedula")
                id_partido = data.get("id_partido")

                voto_existente = db.select(
                    "SELECT Valido FROM Voto WHERE Cedula_votante = %s",
                    (cedula,)
                )

                if voto_existente:
                    await websocket.send_text(json.dumps({
                        "event": "error",
                        "mensaje": "El estudiante ya votó"
                    }))
                    continue

                if sala.supervisor_ws:
                    await sala.supervisor_ws.send_text(json.dumps({
                        "event": "solicitud_voto",
                        "cedula": cedula,
                        "id_partido": id_partido,
                        "mesa_num": mesa_num
                    }))

            else:
                # otros eventos de mesa van al supervisor
                if sala.supervisor_ws:
                    await sala.supervisor_ws.send_text(json.dumps({
                        "event": "mesa_evento",
                        "mesa_num": mesa_num,
                        "data": data
                    }))

    except WebSocketDisconnect:
        sala.mesas_ws.remove(websocket)
        await sala.broadcast({
            "event": "mesa_desconectada",
            "mesa_num": mesa_num,
            "total_mesas": sala.mesa_count()
        })
@app.get("/estudiantes/{cedula}")
def get_estudiante(cedula: str):
    estudiante = db.select("SELECT * FROM Estudiantes WHERE Cedula = %s", (cedula,))
    if not estudiante:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado")
    return estudiante[0]


@app.get("/conteo/mesa/{nombre_mesa}")
def conteo_por_mesa(nombre_mesa):
    resultado = db.select("""
        SELECT 
            p.nombre,
            p.siglas,
            COALESCE(c.Cantidad_Votos, 0) AS votos
        FROM Partidos_Politicos p
        LEFT JOIN Contador_Votos c 
            ON c.id_partido = p.id
            AND c.Mesa = %s
        ORDER BY votos DESC;
    """, (nombre_mesa,))
    return resultado

@app.get("/conteo/partidos")
def conteo_partidos():
    resultado = db.select("""
        SELECT 
            p.nombre, 
            p.siglas, 
            COALESCE(SUM(c.Cantidad_Votos), 0) AS votos
        FROM Partidos_Politicos p
        LEFT JOIN Contador_Votos c ON c.id_partido = p.id
        GROUP BY p.id, p.nombre, p.siglas
        ORDER BY votos DESC
    """)
    return resultado

@app.get("/conteo/votos")
def conteo_votos():
    resultado = db.select("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN Valido = TRUE  THEN 1 ELSE 0 END) as validos,
            SUM(CASE WHEN Valido = FALSE THEN 1 ELSE 0 END) as invalidos
        FROM Voto
    """)
    row = resultado[0] if resultado else {"total": 0, "validos": 0, "invalidos": 0}
    return {
        "total":    row["total"]    or 0,
        "validos":  row["validos"]  or 0,
        "invalidos": row["invalidos"] or 0
    }

@app.get("/conteo/votos/{nombre_mesa}")
def conteo_votos_mesa(nombre_mesa):
    resultado = db.select("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN Valido = TRUE  THEN 1 ELSE 0 END) as validos,
            SUM(CASE WHEN Valido = FALSE THEN 1 ELSE 0 END) as invalidos
        FROM Voto
        WHERE Mesa = %s
    """, (nombre_mesa,))
    row = resultado[0] if resultado else {"total": 0, "validos": 0, "invalidos": 0}
    return {
        "total":    row["total"]    or 0,
        "validos":  row["validos"]  or 0,
        "invalidos": row["invalidos"] or 0
    }