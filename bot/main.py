import logging

from telegram import Update
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    TypeHandler,
)

from .amp import AMP
from .config import cargar
from .control import cancelar_tareas, confirmar_apagado, encender, pedir_apagado
from .instancias import consultar, listar
from .usuarios import Usuarios

log = logging.getLogger("eigix")


async def control_acceso(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Se ejecuta antes que cualquier otro handler. Deniega por defecto."""
    usuarios: Usuarios = context.bot_data["usuarios"]
    user = update.effective_user
    if user and usuarios.autorizado(user.id):
        return
    if user:
        log.warning("Acceso denegado al ID %s", user.id)
        chat = update.effective_chat
        if update.message and chat and chat.type == "private":
            await update.message.reply_text(f"No tienes permiso. Tu ID es {user.id}.")
    raise ApplicationHandlerStop


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    texto = "Eigix en línea.\n/instancias - listar\n/estado <nombre> - consultar\n/encender <nombre>\n/apagar <nombre>\n/id - ver tu ID"
    if context.bot_data["usuarios"].es_admin(update.effective_user.id):
        texto += "\n/usuarios - ver autorizados\n/alta <id> - autorizar\n/baja <id> - retirar"
    await update.effective_message.reply_text(texto)


async def mi_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(f"Tu ID es {update.effective_user.id}")


async def gestionar_usuarios(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    usuarios: Usuarios = context.bot_data["usuarios"]
    mensaje = update.effective_message
    quien = update.effective_user.id
    if not usuarios.es_admin(quien):
        await mensaje.reply_text("Solo el administrador puede hacer eso.")
        return

    comando = mensaje.text.split()[0].lstrip("/").split("@")[0].lower()
    if comando == "usuarios":
        lista = "\n".join(map(str, usuarios.listar())) or "(ninguno)"
        await mensaje.reply_text(f"Admin: {usuarios.admin_id}\nAutorizados:\n{lista}")
        return

    args = context.args or []
    if len(args) != 1 or not (args[0].isascii() and args[0].isdigit()) or len(args[0]) > 15:
        await mensaje.reply_text(f"Uso: /{comando} <id numérico>")
        return

    uid = int(args[0])
    cambiado = usuarios.alta(uid) if comando == "alta" else usuarios.baja(uid)
    log.info("Admin %s: %s %s (cambiado=%s)", quien, comando, uid, cambiado)
    await mensaje.reply_text("Hecho." if cambiado else "Sin cambios.")


async def al_parar(app: Application) -> None:
    cancelar_tareas(app)


async def al_cerrar(app: Application) -> None:
    await app.bot_data["amp"].cerrar()


def crear_aplicacion() -> Application:
    config = cargar()
    app = Application.builder().token(config.token).post_stop(al_parar).post_shutdown(al_cerrar).build()
    app.bot_data["usuarios"] = Usuarios(config.db_path, config.admin_id)
    app.bot_data["amp"] = AMP(config.amp_url, config.amp_usuario, config.amp_password)
    app.add_handler(TypeHandler(Update, control_acceso), group=-1)
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler("id", mi_id))
    app.add_handler(CommandHandler(["usuarios", "alta", "baja"], gestionar_usuarios))
    app.add_handler(CommandHandler("instancias", listar))
    app.add_handler(CommandHandler("estado", consultar))
    app.add_handler(CommandHandler("encender", encender))
    app.add_handler(CommandHandler("apagar", pedir_apagado))
    app.add_handler(CallbackQueryHandler(confirmar_apagado, pattern=r"^ap:"))
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx registra las URL completas, que incluyen el token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    crear_aplicacion().run_polling()


if __name__ == "__main__":
    main()
