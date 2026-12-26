import json, os
from fastapi import APIRouter, Request, Response, HTTPException

import app.db as db
from app import security
from app.bot import manager, learning

router = APIRouter(prefix="/api")
API_KEY = os.getenv("VENICE_API_KEY", "")


def guard(r: Request):
    if not security.valid_session(r.cookies.get("sess")):
        raise HTTPException(401, "unauthorized")


@router.post("/login")
async def login(payload: dict, response: Response):
    if not security.verify_password(payload.get("password", ""), os.getenv("ADMIN_PASSWORD_HASH", "")):
        raise HTTPException(401, "كلمة مرور خاطئة")
    response.set_cookie("sess", security.make_session(), httponly=True, samesite="lax", max_age=604800)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("sess")
    return {"ok": True}


@router.get("/state")
async def state(r: Request):
    guard(r)
    with db.conn() as c:
        accs = [dict(x) for x in c.execute(
            "SELECT id,label,daily_budget,enabled,learning FROM accounts")]
        pers = {x["account_id"]: dict(x) for x in c.execute("SELECT * FROM personas")}
        tasks = [dict(x) for x in c.execute("SELECT * FROM tasks")]
        notes = {(x["account_id"], x["guild_id"]): x["note"] for x in
                 c.execute("SELECT * FROM style_notes")}
        counts = {(x["account_id"], x["guild_id"]): x["n"] for x in
                  c.execute("SELECT * FROM learned_count")}
    for t in tasks:
        t["channels"] = json.loads(t["channels"] or "[]")
        t["keywords"] = json.loads(t["keywords"] or "[]")
    return {"accounts": accs, "personas": pers, "tasks": tasks,
            "stats": {a["id"]: db.sent_today(a["id"]) for a in accs},
            "status": manager.status(), "notes": {f"{k[0]}:{k[1]}": v for k, v in notes.items()},
            "counts": {f"{k[0]}:{k[1]}": v for k, v in counts.items()}}


@router.get("/learn/{aid}/{gid}")
async def learn_detail(aid: int, gid: int, r: Request):
    guard(r)
    return {"note": learning.style_note(aid, gid), "vocab": learning.top_vocab(gid, 30),
            "vibe": learning.vibe(gid), "count": learning.learned_n(aid, gid)}


@router.post("/accounts")
async def add_account(r: Request):
    guard(r)
    b = await r.json()
    with db.conn() as c:
        cur = c.execute("INSERT INTO accounts(label,token_enc,daily_budget,created_at) "
                        "VALUES(?,?,?,strftime('%s','now'))",
                        (b["label"], security.encrypt(b["token"]), int(b.get("daily_budget", 400))))
        aid = cur.lastrowid
        c.execute("INSERT INTO personas(account_id,name,style,bio) VALUES(?,?,?,?)",
                  (aid, b.get("name", "شخصية"), b.get("style", "شاب طبيعي"), b.get("bio", "")))
    return {"id": aid}


@router.delete("/accounts/{aid}")
async def del_account(aid: int, r: Request):
    guard(r)
    await manager.stop_account(aid)
    with db.conn() as c:
        c.execute("DELETE FROM accounts WHERE id=?", (aid,))
        c.execute("DELETE FROM personas WHERE account_id=?", (aid,))
        c.execute("DELETE FROM tasks WHERE account_id=?", (aid,))
        c.execute("DELETE FROM style_notes WHERE account_id=?", (aid,))
    return {"ok": True}


@router.patch("/accounts/{aid}")
async def patch_account(aid: int, r: Request):
    guard(r)
    b = await r.json()
    with db.conn() as c:
        if "daily_budget" in b:
            c.execute("UPDATE accounts SET daily_budget=? WHERE id=?", (max(0, int(b["daily_budget"])), aid))
        if "enabled" in b:
            c.execute("UPDATE accounts SET enabled=? WHERE id=?", (int(b["enabled"]), aid))
        if "learning" in b:
            c.execute("UPDATE accounts SET learning=? WHERE id=?",
                      (int(b["learning"]), aid))
    if "enabled" in b:
        if int(b["enabled"]):
            await manager.start_account(aid, API_KEY, print)
        else:
            await manager.stop_account(aid)
    return {"ok": True}


@router.post("/accounts/{aid}/reset")
async def reset_today(aid: int, r: Request):
    guard(r)
    db.reset_today(aid)
    return {"ok": True}


@router.post("/accounts/{aid}/forget")
async def forget(aid: int, r: Request):
    guard(r)
    db.reset_learning(aid)
    return {"ok": True}


@router.patch("/personas/{aid}")
async def patch_persona(aid: int, r: Request):
    guard(r)
    b = await r.json()
    fields = ["name", "style", "bio", "temperature", "max_chars", "emoji_rate", "typo_rate",
              "split_rate", "reply_rate", "skip_rate", "active_from", "active_to", "tz_offset"]
    sets = ", ".join(f"{f}=?" for f in fields if f in b)
    if sets:
        with db.conn() as c:
            c.execute(f"UPDATE personas SET {sets} WHERE account_id=?",
                      (*[b[f] for f in fields if f in b], aid))
    return {"ok": True}


@router.post("/tasks")
async def add_task(r: Request):
    guard(r)
    b = await r.json()
    with db.conn() as c:
        cur = c.execute(
            "INSERT INTO tasks(account_id,guild_id,channels,daily_target,mode,max_per_hour,keywords) "
            "VALUES(?,?,?,?,?,?,?)",
            (b["account_id"], int(b["guild_id"]), json.dumps(b.get("channels", [])),
             int(b.get("daily_target", 30)), b.get("mode", "reactive"),
             int(b.get("max_per_hour", 25)), json.dumps(b.get("keywords", []))))
    return {"id": cur.lastrowid}


@router.patch("/tasks/{tid}")
async def patch_task(tid: int, r: Request):
    guard(r)
    b = await r.json()
    with db.conn() as c:
        if "daily_target" in b:
            c.execute("UPDATE tasks SET daily_target=? WHERE id=?", (max(0, int(b["daily_target"])), tid))
        if "max_per_hour" in b:
            c.execute("UPDATE tasks SET max_per_hour=? WHERE id=?", (max(1, int(b["max_per_hour"])), tid))
        if "mode" in b:
            c.execute("UPDATE tasks SET mode=? WHERE id=?", (b["mode"], tid))
    return {"ok": True}


@router.delete("/tasks/{tid}")
async def del_task(tid: int, r: Request):
    guard(r)
    with db.conn() as c:
        c.execute("DELETE FROM tasks WHERE id=?", (tid,))
    return {"ok": True}


@router.post("/accounts/{aid}/start")
async def start(aid: int, r: Request):
    guard(r)
    with db.conn() as c:
        c.execute("UPDATE accounts SET enabled=1 WHERE id=?", (aid,))
    return {"result": await manager.start_account(aid, API_KEY, print)}


@router.post("/accounts/{aid}/stop")
async def stop(aid: int, r: Request):
    guard(r)
    with db.conn() as c:
        c.execute("UPDATE accounts SET enabled=0 WHERE id=?", (aid,))
    return {"result": await manager.stop_account(aid)}


@router.get("/logs")
async def logs(r: Request, limit: int = 80):
    guard(r)
    with db.conn() as c:
        rows = [dict(x) for x in c.execute("SELECT * FROM logs ORDER BY id DESC LIMIT ?",
                                           (min(limit, 300),))]
    return {"logs": rows}
