"""Encendido y apagado de instancias y de la aplicación que ejecutan."""
import asyncio
import logging
import secrets
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, ContextTypes

from .amp import AMP, ESTADOS, AMPError, LoginRechazado, nombre
from .instancias import elegir

log = logging.getLogger("eigix")

PAUSA = 5
ESPERA_INSTANCIA = 180
ESPERA_ARRANQUE = 900
ESPERA_PARADA = 300
CADUCIDAD_CONFIRMACION = 60

DETENIDA, LISTA, REPOSO, ESPERA_USUARIO, FALLIDA, SIN_APLICACION = 0, 20, 50, 80, 100, 999


async def _esperar_instancia(amp: AMP, iid: str, encendida: bool) -> None:
    limite = time.monotonic() + ESPERA_INSTANCIA
    while True:
        for i in await amp.instancias():
            if i.get("InstanceID") == iid and bool(i.get("Running")) == encendida:
                return
        if time.monotonic() > limite:
            raise AMPError("La instancia no ha cambiado de estado a tiempo")
        await asyncio.sleep(PAUSA)


async def _primer_estado(amp: AMP, iid: str) -> int:
    """La API de una instancia recién encendida tarda un poco en responder."""
    limite = time.monotonic() + ESPERA_INSTANCIA
    rechazos = 0
    while True:
        try:
            return await amp.estado_aplicacion(iid)
        except AMPError as e:
            # Pocos reintentos de login para no provocar un bloqueo de la cuenta.
            rechazos += isinstance(e, LoginRechazado)
            if rechazos >= 3 or time.monotonic() > limite:
                raise
            await asyncio.sleep(PAUSA)


async def _esperar_aplicacion(amp: AMP, iid: str, objetivo: set[int], segundos: int,
                              errores: set[int]) -> None:
    limite = time.monotonic() + segundos
    while True:
        await asyncio.sleep(PAUSA)
        actual = await amp.estado_aplicacion(iid)
        if actual in objetivo:
            return
        if actual in errores:
            raise AMPError(f"La aplicación ha quedado en estado: {ESTADOS[actual]}")
        if time.monotonic() > limite:
            raise AMPError(
                f"Se agotó la espera; último estado: {ESTADOS.get(actual, actual)}")


async def secuencia_encender(amp: AMP, inst: dict, avisar) -> str:
    iid = inst["InstanceID"]
    if inst.get("Suspended"):
        raise AMPError("La instancia está suspendida")
    if not inst.get("Running"):
        await avisar("Encendiendo la instancia...")
        amp.olvidar_sesion(iid)
        await amp.encender_instancia(inst["InstanceName"])
        await _esperar_instancia(amp, iid, True)
    actual = await _primer_estado(amp, iid)
    if actual == SIN_APLICACION:
        return "Instancia encendida (no tiene un servidor que arrancar)."
    if actual == LISTA:
        return "El servidor ya está en marcha."
    if actual in (DETENIDA, REPOSO, FALLIDA):
        await avisar("Arrancando el servidor...")
        await amp.encender_aplicacion(iid)
    else:
        await avisar(f"El servidor está {ESTADOS.get(actual, actual)}; espero...")
    # Justo tras la orden puede seguir figurando como detenida o fallida.
    errores = {ESPERA_USUARIO} if actual == FALLIDA else {ESPERA_USUARIO, FALLIDA}
    await _esperar_aplicacion(amp, iid, {LISTA}, ESPERA_ARRANQUE, errores)
    return "Servidor en marcha."


async def secuencia_apagar(amp: AMP, inst: dict, avisar) -> str:
    iid = inst["InstanceID"]
    if not inst.get("Running"):
        return "La instancia ya estaba apagada."
    actual = await amp.estado_aplicacion(iid)
    if actual not in (DETENIDA, FALLIDA, SIN_APLICACION):
        await avisar("Parando el servidor...")
        await amp.apagar_aplicacion(iid)
        # Si el servidor no para, la instancia se deja encendida: no se fuerza el cierre.
        await _esperar_aplicacion(amp, iid, {DETENIDA}, ESPERA_PARADA, {FALLIDA})
    await avisar("Apagando la instancia...")
    await amp.apagar_instancia(inst["InstanceName"])
    await _esperar_instancia(amp, iid, False)
    amp.olvidar_sesion(iid)
    return "Servidor e instancia apagados."


def _lanzar(update: Update, context: ContextTypes.DEFAULT_TYPE, accion: str,
            inst: dict) -> bool:
    """Ejecuta la operación en segundo plano. Devuelve False si la instancia está ocupada."""
    ocupadas: set = context.bot_data.setdefault("ocupadas", set())
    tareas: set = context.bot_data.setdefault("tareas", set())
    iid = inst["InstanceID"]
    if iid in ocupadas:
        return False
    ocupadas.add(iid)
    tarea = asyncio.create_task(_operar(update, context, accion, inst))
    tareas.add(tarea)

    def terminar(t):
        tareas.discard(t)
        ocupadas.discard(iid)

    tarea.add_done_callback(terminar)
    return True


async def _operar(update: Update, context: ContextTypes.DEFAULT_TYPE, accion: str,
                  inst: dict) -> None:
    amp: AMP = context.bot_data["amp"]
    registro = context.bot_data["usuarios"]
    uid, titulo = update.effective_user.id, nombre(inst)

    async def avisar(texto: str) -> None:
        # Un fallo al enviar el aviso no debe interrumpir la operación.
        try:
            await update.effective_chat.send_message(f"{titulo}: {texto}")
        except Exception:
            log.exception("No se pudo enviar el aviso")

    registro.registrar(uid, accion, inst["InstanceName"], "solicitado")
    secuencia = secuencia_encender if accion == "encender" else secuencia_apagar
    try:
        resultado = await secuencia(amp, inst, avisar)
    except AMPError as e:
        resultado = f"Error: {e}"
    except Exception:
        log.exception("Fallo inesperado al %s", accion)
        resultado = "Error inesperado. Revisa el registro del bot."
    registro.registrar(uid, accion, inst["InstanceName"], resultado)
    log.info("Usuario %s: %s %s -> %s", uid, accion, inst["InstanceName"], resultado)
    await avisar(resultado)


def cancelar_tareas(app: Application) -> None:
    for tarea in list(app.bot_data.get("tareas", ())):
        tarea.cancel()


async def encender(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    inst = await elegir(update, context, "encender")
    if inst and not _lanzar(update, context, "encender", inst):
        await update.effective_message.reply_text("Ya hay una operación en curso en esa instancia.")


async def pedir_apagado(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    inst = await elegir(update, context, "apagar")
    if not inst:
        return
    clave = secrets.token_hex(8)
    # Solo quien lo pidió puede confirmarlo: user_data es propio de cada usuario.
    context.user_data["apagado"] = (clave, inst["InstanceID"], time.monotonic())
    botones = InlineKeyboardMarkup([[
        InlineKeyboardButton("Sí, apagar", callback_data=f"ap:si:{clave}"),
        InlineKeyboardButton("Cancelar", callback_data=f"ap:no:{clave}"),
    ]])
    await update.effective_message.reply_text(
        f"¿Apagar {nombre(inst)} [{inst['InstanceName']}]? Los jugadores se desconectarán.",
        reply_markup=botones)


async def confirmar_apagado(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    consulta = update.callback_query
    _, respuesta, clave = consulta.data.split(":", 2)
    pendiente = context.user_data.get("apagado")
    if not pendiente or pendiente[0] != clave:
        await consulta.answer("Esta confirmación no es tuya o ya no es válida.", show_alert=True)
        return
    del context.user_data["apagado"]
    await consulta.answer()
    if respuesta != "si":
        await consulta.edit_message_text("Apagado cancelado.")
        return
    if time.monotonic() - pendiente[2] > CADUCIDAD_CONFIRMACION:
        await consulta.edit_message_text("La confirmación ha caducado. Repite /apagar.")
        return
    try:
        lista = await context.bot_data["amp"].instancias()
    except AMPError as e:
        await consulta.edit_message_text(f"Error: {e}")
        return
    inst = next((i for i in lista if i.get("InstanceID") == pendiente[1]), None)
    if not inst:
        await consulta.edit_message_text("La instancia ya no existe.")
    elif _lanzar(update, context, "apagar", inst):
        await consulta.edit_message_text(f"Apagado de {nombre(inst)} confirmado.")
    else:
        await consulta.edit_message_text("Ya hay una operación en curso en esa instancia.")
