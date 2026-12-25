"""Entry point: webhook (Render) oppure polling (sviluppo locale).

Endpoint HTTP in modalità webhook:
  GET  /, /health          → stato (usalo come health check / keep-alive)
  POST /telegram           → webhook Telegram (protetto da secret token)
  GET|POST /cron/scrape    → forza scraping   (?key=CRON_SECRET o header X-Cron-Key)
  GET|POST /cron/weekly    → pubblica lo SCROCCO DELLA SETTIMANA (&force=1 per ripubblicare)
"""
from __future__ import annotations

import asyncio
import hmac
import logging
import os
from contextlib import asynccontextmanager

from telegram import Update
from telegram.ext import Application, Defaults

from . import BOT_NAME, __version__
from .bot import post_init, register
from .config import Settings, load_settings
from .service import ScroccoService

log = logging.getLogger("scroccum")


def _setup_logging() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("pypdf").setLevel(logging.ERROR)


def build_app(settings: Settings, service: ScroccoService, webhook: bool) -> Application:
    builder = (Application.builder().token(settings.token).defaults(Defaults(tzinfo=settings.tz))
               .post_init(post_init).concurrent_updates(True))
    if webhook:
        builder = builder.updater(None)
    app = builder.build()
    register(app, service)
    return app


def run_webhook(settings: Settings) -> None:
    import uvicorn
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, PlainTextResponse, Response
    from starlette.routing import Route

    service = ScroccoService(settings)
    tg = build_app(settings, service, webhook=True)
    tasks: set[asyncio.Task] = set()

    def spawn(coro) -> None:
        t = asyncio.create_task(coro)
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    @asynccontextmanager
    async def lifespan(_):
        await tg.initialize()
        await post_init(tg)
        await tg.start()  # avvia anche la JobQueue
        await tg.bot.set_webhook(url=f"{settings.base_url}/telegram", secret_token=settings.webhook_secret,
                                 allowed_updates=Update.ALL_TYPES)
        log.info("Webhook impostato su %s/telegram", settings.base_url)
        yield
        await tg.stop()
        await tg.shutdown()

    async def health(_: Request) -> Response:
        last = service.store.last_scrape
        return JSONResponse({"bot": BOT_NAME, "version": __version__, "status": "ok",
                             "events": len(service.store.data["events"]),
                             "last_scrape": last.isoformat() if last else None, "scraping": service.busy})

    async def telegram(request: Request) -> Response:
        token = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(token, settings.webhook_secret):
            return Response(status_code=403)
        await tg.update_queue.put(Update.de_json(await request.json(), tg.bot))
        return Response()

    def _authorized(request: Request) -> bool:
        key = request.headers.get("X-Cron-Key") or request.query_params.get("key", "")
        return bool(settings.cron_secret) and hmac.compare_digest(key, settings.cron_secret)

    async def cron_scrape(request: Request) -> Response:
        if not _authorized(request):
            return PlainTextResponse("forbidden", status_code=403)
        spawn(service.refresh_and_alert(tg.bot))
        return PlainTextResponse("scraping avviato", status_code=202)

    async def cron_weekly(request: Request) -> Response:
        if not _authorized(request):
            return PlainTextResponse("forbidden", status_code=403)
        force = request.query_params.get("force") in {"1", "true", "yes"}

        async def _run():
            log.info("Cron weekly: %s", await service.post_weekly(tg.bot, force=force))
        spawn(_run())
        return PlainTextResponse("scrocco della settimana in pubblicazione", status_code=202)

    web = Starlette(lifespan=lifespan, routes=[
        Route("/", health, methods=["GET", "HEAD"]),
        Route("/health", health, methods=["GET", "HEAD"]),
        Route("/telegram", telegram, methods=["POST"]),
        Route("/cron/scrape", cron_scrape, methods=["GET", "POST"]),
        Route("/cron/weekly", cron_weekly, methods=["GET", "POST"]),
    ])
    uvicorn.run(web, host="0.0.0.0", port=settings.port, log_level="info", proxy_headers=True)


def run_polling(settings: Settings) -> None:
    service = ScroccoService(settings)
    app = build_app(settings, service, webhook=False)
    log.info("Avvio in polling (sviluppo locale)")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


def main() -> None:
    _setup_logging()
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    settings = load_settings()
    log.info("%s v%s — modalità %s", BOT_NAME, __version__, "webhook" if settings.webhook_mode else "polling")
    if settings.webhook_mode:
        run_webhook(settings)
    else:
        run_polling(settings)


if __name__ == "__main__":
    main()
