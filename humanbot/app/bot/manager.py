import asyncio, json
import app.db as db
from app.bot.worker import Worker

WORKERS, TASKS = {}, {}


def _rows(sql, args=()):
    with db.conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


async def start_account(aid, api_key, log):
    if aid in WORKERS:
        return "already"
    acc = _rows("SELECT * FROM accounts WHERE id=?", (aid,))
    per = _rows("SELECT * FROM personas WHERE account_id=?", (aid,))
    if not acc or not per:
        return "missing"
    tasks = _rows("SELECT * FROM tasks WHERE account_id=?", (aid,))
    for t in tasks:
        t["channels"] = json.loads(t["channels"] or "[]")
        t["keywords"] = json.loads(t["keywords"] or "[]")
    w = Worker(acc[0], per[0], tasks, api_key, log)
    WORKERS[aid] = w
    TASKS[aid] = asyncio.create_task(w.start())
    return "started"


async def stop_account(aid):
    w = WORKERS.pop(aid, None)
    t = TASKS.pop(aid, None)
    if w:
        await w.stop()
    if t:
        t.cancel()
    return "stopped"


def status():
    return {aid: ("online" if w.running else "connecting") for aid, w in WORKERS.items()}


async def stop_all():
    for aid in list(WORKERS):
        await stop_account(aid)
