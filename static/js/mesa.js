// ── Estado global ────────────────────────────────────────────
let rolActual = null;
let salaActual = null;
let ws = null;
let votoActual = null;
let mesaNum = null;

// ── Navegación entre pantallas ───────────────────────────────
function mostrarPantalla(nombre) {
    ["rol", "sala", "mesa", "supervisor"].forEach(p => {
        document.getElementById("pantalla-" + p).style.display =
            p === nombre ? "flex" : "none";
    });
}

function mostrarSubPanelMesa(nombre) {
    ["estado", "cedula", "partidos", "confirmacion", "espera", "resultado"].forEach(s => {
        const el = document.getElementById("mesa-" + s);
        if (el) el.style.display = s === nombre ? "flex" : "none";
    });
    // partidos usa block no flex
    if (nombre === "partidos") {
        document.getElementById("mesa-partidos").style.display = "block";
    }
}

// ── Rol ──────────────────────────────────────────────────────
function elegirRol(rol) {
    rolActual = rol;
    document.getElementById("titulo-sala").textContent =
        rol === "mesa" ? "Ingresá como Mesa" : "Ingresá como Supervisor";
    document.getElementById("bloque-codigo").style.display =
        rol === "supervisor" ? "block" : "none";
    mostrarPantalla("sala");
    cargarSalas();
}

function volverARol() {
    rolActual = null;
    salaActual = null;
    if (ws) { ws.close(); ws = null; }
    mostrarPantalla("rol");
}

// ── Salas ────────────────────────────────────────────────────
async function cargarSalas() {
    try {
        const res = await fetch("/salas");
        const data = await res.json();
        const cont = document.getElementById("lista-salas");

        const activas = data.filter(s => s.status !== "closed");

        if (!activas.length) {
            cont.innerHTML = `<p class="empty-msg">No hay salas disponibles</p>`;
            return;
        }

        cont.innerHTML = activas.map(s => {
            const llena = rolActual === "mesa" && s.mesas >= 2;
            return `
                <div class="sala-item ${llena ? "sala-llena" : ""}"
                     onclick="seleccionarSala('${s.codigo}', '${s.nombre}', ${s.mesas})">
                    <div class="sala-item-info">
                        <span class="sala-item-nombre">${s.nombre}</span>
                        <span class="sala-item-codigo">${s.codigo}</span>
                    </div>
                    <div class="sala-item-meta">
                        <span class="badge badge-${s.status}">${s.status}</span>
                        <span class="mesas-count">${s.mesas}/2 mesas</span>
                    </div>
                </div>
            `;
        }).join("");
    } catch {
        document.getElementById("error-salas").textContent = "No se pudieron cargar las salas";
    }
}

function seleccionarSala(codigo, nombre, mesas) {
    if (rolActual === "mesa" && mesas >= 2) return;

    if (rolActual === "mesa") {
        conectar(codigo, nombre, "mesa");
    } 
}

function unirseConCodigo() {
    const codigo = document.getElementById("input-codigo").value.trim().toUpperCase();
    if (!codigo) {
        document.getElementById("error-codigo").textContent = "Ingresá el código";
        return;
    }

    // intentar obtener nombre de la lista cargada
    let nombre = codigo;
    document.querySelectorAll(".sala-item").forEach(item => {
        const cod = item.querySelector(".sala-item-codigo")?.textContent;
        if (cod === codigo) {
            nombre = item.querySelector(".sala-item-nombre").textContent;
        }
    });

    conectar(codigo, nombre, "supervisor");
}

// ── WebSocket ────────────────────────────────────────────────
function conectar(codigo, nombre, rol) {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws/${rol}/${codigo}`);

    ws.onopen = () => {
        salaActual = { codigo, nombre };

        if (rol === "mesa") {
            document.getElementById("mesa-sala-nombre").textContent = nombre;
            document.getElementById("mesa-sala-codigo").textContent = codigo;
            mostrarPantalla("mesa");
            mostrarSubPanelMesa("estado");
        } else {
            document.getElementById("supervisor-sala-nombre").textContent = nombre;
            document.getElementById("supervisor-sala-codigo").textContent = codigo;
            mostrarPantalla("supervisor");
            setStatus("supervisor", "ok", "Conectado");
        }
    };

    ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        manejarEvento(msg, rol);
    };

    ws.onerror = () => {
        document.getElementById("error-codigo").textContent = "No se pudo conectar a la sala";
        document.getElementById("error-salas").textContent = "No se pudo conectar a la sala";
    };

    ws.onclose = (e) => {
        if (e.code === 4004) {
            document.getElementById("error-codigo").textContent = "Sala no encontrada";
        } else if (e.code === 4008) {
            document.getElementById("error-salas").textContent = "La sala ya tiene 2 mesas";
        }
    };
}

// ── Eventos WebSocket ────────────────────────────────────────
function manejarEvento(msg, rol) {
    if (rol === "mesa") {
        switch (msg.event) {
            case "mesa_conectada":
                mesaNum = msg.mesa_num;
                document.getElementById("mesa-num-badge").textContent = msg.mesa_num;
                break;
            case "sala_abierta":
                activarMesa();
                break;
            case "sala_cerrada":
                setStatus("mesa", "cerrada", "Sala cerrada");
                mostrarSubPanelMesa("estado");
                break;
            case "supervisor_conectado":
                setStatus("mesa", "ok", "Supervisor conectado");
                break;
            case "supervisor_desconectado":
                setStatus("mesa", "warning", "Supervisor desconectado");
                mostrarSubPanelMesa("estado");
                break;
        }
    }

    if (rol === "supervisor") {
        switch (msg.event) {
            case "mesa_conectada":
                actualizarIndicadorMesa(msg.mesa_num, true);
                setStatus("supervisor", "ok", `Mesa ${msg.mesa_num} conectada`);
                break;
            case "mesa_desconectada":
                actualizarIndicadorMesa(msg.mesa_num, false);
                setStatus("supervisor", "warning", `Mesa ${msg.mesa_num} desconectada`);
                break;
            case "solicitud_voto":
                votoPendiente(msg);
                break;
            case "error_voto":
                mostrarAlertaSupervisor(msg.mensaje);
                break;
            case "voto_confirmado":
                // ya manejado en decidirVoto
                break;
        }
    }
}

// ── Helpers UI ───────────────────────────────────────────────
function setStatus(rol, estado, texto) {
    const dot = document.getElementById(`${rol}-status-dot`);
    const msg = document.getElementById(`${rol}-status-texto`);
    if (dot) dot.className = "status-dot " + estado;
    if (msg) msg.textContent = texto;
}

function actualizarIndicadorMesa(num, conectada) {
    const ind = document.getElementById(`mesa-ind-${num}`);
    if (ind) ind.classList.toggle("conectada", conectada);
}

// ── Flujo Mesa ───────────────────────────────────────────────
function activarMesa() {
    setStatus("mesa", "activa", "Sala abierta");
    mostrarSubPanelMesa("cedula");
}

async function buscarEstudiante() {
    const cedula = document.getElementById("input-cedula").value.trim();
    if (!cedula) {
        document.getElementById("error-cedula").textContent = "Ingrese una cédula";
        return;
    }

    try {
        const res = await fetch(`/estudiantes/${cedula}`);
        if (!res.ok) {
            document.getElementById("error-cedula").textContent = "Estudiante no encontrado";
            return;
        }
        const estudiante = await res.json();
        mostrarPartidos(estudiante);
    } catch {
        document.getElementById("error-cedula").textContent = "Error al buscar estudiante";
    }
}

async function mostrarPartidos(estudiante) {
    mostrarSubPanelMesa("partidos");

    document.getElementById("info-estudiante").innerHTML = `
        <span class="estudiante-nombre">
            ${estudiante.nombre} ${estudiante.apellido_1} ${estudiante.apellido_2}
        </span>
        <span class="nivel-badge">${estudiante.nivel}</span>
    `;

    try {
        const res = await fetch("/partidos");
        const partidos = await res.json();

        document.getElementById("grid-partidos-voto").innerHTML = partidos.map(p => `
            <div class="carta-voto" onclick="seleccionarPartido(${p.id}, '${p.Siglas}', '${p.Nombre}')">
                <img class="foto-presidente-voto" src="${p.foto_presidente}" alt="${p.Nombre_Presidente}" />
                <img class="foto-bandera-voto" src="${p.foto_bandera}" alt="Bandera ${p.Siglas}" />
                <span class="siglas-voto">${p.Siglas}</span>
                <button class="btn-votar">Votar</button>
            </div>
        `).join("");
    } catch {
        document.getElementById("grid-partidos-voto").innerHTML =
            `<p class="error-msg">No se pudieron cargar los partidos</p>`;
    }
}

function seleccionarPartido(id, siglas, nombre) {
    votoActual = {
        cedula: document.getElementById("input-cedula").value.trim(),
        id_partido: id,
        siglas,
        nombre
    };

    document.getElementById("confirm-siglas").textContent = siglas;
    document.getElementById("confirm-nombre").textContent = nombre;
    mostrarSubPanelMesa("confirmacion");
}

function cancelarVoto() {
    mostrarSubPanelMesa("partidos");
}

function enviarVoto() {
    if (!votoActual || !ws) return;

    // enviar al supervisor en segundo plano, sin esperar respuesta
    ws.send(JSON.stringify({
        event: "solicitar_voto",
        cedula: votoActual.cedula,
        id_partido: votoActual.id_partido,
        siglas: votoActual.siglas
    }));

    // mostrar resultado inmediatamente, sin pantalla de espera
    mostrarResultado();
}

function mostrarResultado() {
    mostrarSubPanelMesa("resultado");

    document.getElementById("resultado-icon").textContent = "✓";
    document.getElementById("resultado-icon").className = "resultado-icon ok";
    document.getElementById("resultado-titulo").textContent = "Voto emitido";
    document.getElementById("resultado-texto").textContent = "Puede retirarse. Gracias.";

    setTimeout(() => {
        votoActual = null;
        document.getElementById("input-cedula").value = "";
        document.getElementById("error-cedula").textContent = "";
        mostrarSubPanelMesa("cedula");
    }, 3000);
}

// ── Flujo Supervisor ─────────────────────────────────────────
function abrirSala() {
    if (!ws) return;
    ws.send(JSON.stringify({ event: "abrir_sala" }));
    const btn = document.getElementById("btn-abrir-sala");
    btn.disabled = true;
    btn.textContent = "Sala abierta";
}


const colaVotos = [];

function votoPendiente(msg) {
    colaVotos.push({
        cedula: msg.cedula,
        id_partido: msg.id_partido,
        mesa_num: msg.mesa_num
    });
    renderizarColaVotos();
}

function renderizarColaVotos() {
    const panel = document.getElementById("supervisor-voto-panel");
    const lista = document.getElementById("lista-votos-pendientes");

    if (colaVotos.length === 0) {
        panel.style.display = "none";
        return;
    }

    panel.style.display = "block";
    lista.innerHTML = colaVotos.map((v, i) => `
        <div class="voto-item">
            <div class="voto-item-info">
                <span class="voto-cedula">${v.cedula}</span>
                <span class="voto-meta">Mesa ${v.mesa_num}</span>
            </div>
            <div class="voto-btns">
                <button class="btn-rechazar" onclick="decidirVoto(${i}, 'rechazar')">Rechazar</button>
                <button class="btn-aceptar"  onclick="decidirVoto(${i}, 'aceptar')">Aceptar</button>
            </div>
        </div>
    `).join("");
}

function decidirVoto(index, decision) {
    const voto = colaVotos[index];
    if (!voto || !ws) return;
    ws.send(JSON.stringify({
        event: "decision_voto",
        mesa: salaActual.nombre,
        decision,
        cedula: voto.cedula,
        id_partido: voto.id_partido
    }));

    colaVotos.splice(index, 1);
    renderizarColaVotos();

    if (decision === "aceptar") {
        const conf = document.getElementById("supervisor-confirmado");
        conf.textContent = `✓ Voto de ${voto.cedula} registrado`;
        conf.style.display = "block";
        setTimeout(() => conf.style.display = "none", 2000);
    }
}
function mostrarAlertaSupervisor(mensaje) {
    const alerta = document.getElementById("supervisor-alerta");
    alerta.textContent = "⚠ " + mensaje;
    alerta.style.display = "block";
    setTimeout(() => alerta.style.display = "none", 4000);
}