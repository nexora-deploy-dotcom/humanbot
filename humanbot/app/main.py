import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

load_dotenv()
import app.db as db
from app import security
from app.api import routes
from app.bot import manager

API_KEY = os.getenv("VENICE_API_KEY", "")


@asynccontextmanager
async def lifespan(_):
    db.init()
    with db.conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM accounts WHERE enabled=1")]
    for aid in ids:
        await manager.start_account(aid, API_KEY, print)
    yield
    await manager.stop_all()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
app.include_router(routes.router)


@app.get("/", response_class=HTMLResponse)
async def index(r: Request):
    if not security.valid_session(r.cookies.get("sess")):
        return RedirectResponse("/login")
    return templates.TemplateResponse("index.html", {"request": r})


@app.get("/login", response_class=HTMLResponse)
async def login_page(r: Request):
    return templates.TemplateResponse("index.html", {"request": r, "login": True})
