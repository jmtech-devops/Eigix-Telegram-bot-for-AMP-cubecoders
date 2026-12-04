import logging

from telegram import Update
from telegram.ext import ContextTypes

from .amp import AMP, AMPError, buscar, estado, nombre

log = logging.getLogger("eigix")


async def _obtener(update: Update, context: ContextTypes.DEFAULT_TYPE) -> list[dict] | None:
    amp: AMP = context.bot_data["amp"]
    try:
        return await amp.instancias()
    except AMPError as e:
        log.error("Error de AMP: %s", e)
        await update.effective_message.reply_text(f"Error: {e}")
        return None


async def listar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lista = await _obtener(update, context)
    if lista is None:
        return
    if not lista:
        texto = "No veo ninguna instancia. Revisa los permisos del usuario de AMP."
    else:
        texto = "\n".join(
            f"• {nombre(i)} [{i.get('InstanceName')}]: {estado(i)}"
            for i in sorted(lista, key=lambda i: nombre(i).casefold())
        )
    await update.effective_message.reply_text(texto[:4000])


async def elegir(update: Update, context: ContextTypes.DEFAULT_TYPE, comando: str) -> dict | None:
    """Devuelve la instancia indicada en el comando, o None tras explicar el motivo."""
    mensaje = update.effective_message
    texto = " ".join(context.args or [])
    if not texto:
        await mensaje.reply_text(f"Uso: /{comando} <nombre de la instancia>")
        return None
    lista = await _obtener(update, context)
    if lista is None:
        return None
    encontradas = buscar(lista, texto)
    if not encontradas:
        await mensaje.reply_text("No existe esa instancia. Mira /instancias.")
        return None
    if len(encontradas) > 1:
        opciones = ", ".join(str(i.get("InstanceName")) for i in encontradas)
        await mensaje.reply_text(f"Hay varias con ese nombre. Usa uno de estos: {opciones}")
        return None
    return encontradas[0]


async def consultar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    i = await elegir(update, context, "estado")
    if i is None:
        return
    mensaje = update.effective_message
    await mensaje.reply_text(
        f"{nombre(i)}\n"
        f"Nombre interno: {i.get('InstanceName')}\n"
        f"ID: {i.get('InstanceID')}\n"
        f"Aplicación: {i.get('ModuleDisplayName') or i.get('Module')}\n"
        f"Estado: {estado(i)}"
    )
