"""محرك التعلّم: يبني صورة السيرفر وأشخاصه من الكلام الفعلي، ويرتّب الأمثلة الناجحة."""
import random, re, time
import app.db as db

STOP = set("""من في على عن الى إلى هذا هذه ذلك التي الذي هو هي ان أن او أو ما لا مع كان قد ثم لكن كل بعد قبل
يعني بس وش ايش شي كانه كنه جدا أيضاً ايضا احنا انا انت انتي هم هن همزة""".split())

EMO = "😂🔥💀👍🙂❤️😭🤣✨"


def words(t):
    return [w for w in re.findall(r"[\w\u0600-\u06FF]+", t.lower()) if len(w) > 2 and w not in STOP]


def observe(gid, uid, display, content):
    ws = set(words(content))
    with db.conn() as c:
        for w in ws:
            c.execute("INSERT INTO vocab(guild_id,term,n) VALUES(?,?,1) "
                      "ON CONFLICT(guild_id,term) DO UPDATE SET n=n+1", (gid, w))
        emojis = sum(content.count(e) for e in EMO)
        q = 1 if ("?" in content or "؟" in content) else 0
        c.execute("INSERT INTO gstats(guild_id,day,msgs,chars,emojis,questions) "
                  "VALUES(?,date('now'),1,?,?,?) ON CONFLICT(guild_id,day) DO UPDATE SET "
                  "msgs=msgs+1, chars=chars+excluded.chars, emojis=emojis+excluded.emojis, "
                  "questions=questions+excluded.questions", (gid, len(content), emojis, q))
        c.execute("INSERT INTO profiles(guild_id,user_id,display,note,updated) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(guild_id,user_id) DO UPDATE SET display=excluded.display",
                  (gid, uid, display, " ".join(list(ws)[:8]), time.time()))


def vibe(gid):
    with db.conn() as c:
        rows = c.execute("SELECT msgs,chars,emojis,questions FROM gstats WHERE guild_id=? "
                         "AND day >= date('now','-3 day')", (gid,)).fetchall()
    msgs = sum(r["msgs"] for r in rows) or 1
    chars = sum(r["chars"] for r in rows)
    return {
        "avg_len": round(chars / msgs, 1),
        "emoji_rate": round(sum(r["emojis"] for r in rows) / msgs * 100, 1),
        "question_rate": round(sum(r["questions"] for r in rows) / msgs * 100, 1),
    }


def top_vocab(gid, limit=25):
    with db.conn() as c:
        return [r["term"] for r in c.execute(
            "SELECT term FROM vocab WHERE guild_id=? AND n>1 ORDER BY n DESC LIMIT ?", (gid, limit))]


def user_card(gid, uid):
    with db.conn() as c:
        p = c.execute("SELECT display,note FROM profiles WHERE guild_id=? AND user_id=?",
                      (gid, uid)).fetchone()
        last = [r["content"] for r in c.execute(
            "SELECT content FROM logs WHERE guild_id=? AND direction='in' AND content!='' "
            "ORDER BY id DESC LIMIT 60",)]
    if not p and not last:
        return ""
    bits = []
    if p and p["note"]:
        bits.append(f"مواضيعه: {p['note']}")
    if last:
        bits.append("آخر ما كتبه: " + " | ".join(x[:60] for x in last[:3]))
    return " / ".join(bits)


def add_own(mid, aid, gid, cid, trigger):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO own_msgs(mid,account_id,guild_id,channel_id,trigger,ts) "
                  "VALUES(?,?,?,?,?,?)", (mid, aid, gid, cid, trigger[:300], time.time()))
        c.execute("INSERT INTO learned_count(account_id,guild_id,n) VALUES(?,?,1) "
                  "ON CONFLICT(account_id,guild_id) DO UPDATE SET n=n+1", (aid, gid))


def score(mid, delta, reply=None):
    with db.conn() as c:
        r = c.execute("SELECT account_id,guild_id,trigger FROM own_msgs WHERE mid=?", (mid,)).fetchone()
        if not r:
            return
        c.execute("UPDATE own_msgs SET score=score+? WHERE mid=?", (delta, mid))
        if delta >= 1.5:
            txt = reply
            if not txt:
                own = c.execute("SELECT content FROM logs WHERE direction='out' ORDER BY id DESC LIMIT 1").fetchone()
                txt = own["content"] if own else ""
            c.execute("INSERT INTO samples(guild_id,trigger,reply,score,ts) VALUES(?,?,?,?,?)",
                      (r["guild_id"], r["trigger"], txt, delta, time.time()))
            c.execute("DELETE FROM samples WHERE id NOT IN "
                      "(SELECT id FROM samples ORDER BY score DESC, id DESC LIMIT 400)")


def few_shots(gid, k=4):
    with db.conn() as c:
        rows = c.execute("SELECT trigger,reply FROM samples WHERE guild_id=? AND score>0 "
                         "ORDER BY score DESC, RANDOM() LIMIT ?", (gid, k)).fetchall()
    return [(r["trigger"], r["reply"]) for r in rows if r["reply"]]


def style_note(aid, gid):
    with db.conn() as c:
        r = c.execute("SELECT note FROM style_notes WHERE account_id=? AND guild_id=?",
                      (aid, gid)).fetchone()
    return r["note"] if r else ""


def learned_n(aid, gid):
    with db.conn() as c:
        r = c.execute("SELECT n FROM learned_count WHERE account_id=? AND guild_id=?",
                      (aid, gid)).fetchone()
    return r["n"] if r else 0


def guild_stream(gid, limit=40):
    with db.conn() as c:
        rows = c.execute("SELECT content FROM logs WHERE guild_id=? AND direction='in' AND content!='' "
                         "ORDER BY id DESC LIMIT ?", (gid, limit)).fetchall()
    return [r["content"][:120] for r in reversed(rows)]


async def consolidate(brain, aid, gid, log):
    """يلخّص ويتعلّم: يعيد كتابة أسلوب السيرفر ويحدّث بطاقات الأشخاص."""
    stream = guild_stream(gid, 60)
    if len(stream) < 8:
        return
    v = vibe(gid)
    vocab = ", ".join(top_vocab(gid, 30))
    old = style_note(aid, gid)
    prompt = (
        f"هذه محادثات سيرفر ديسكورد حقيقية:\n" + "\n".join(stream) +
        f"\n\nمفردات متكررة: {vocab}\nمتوسط طول الرسالة: {v['avg_len']} حرف، "
        f"إيموجي {v['emoji_rate']}%، أسئلة {v['question_rate']}%.\n"
        f"الوصف السابق: {old or 'لا يوجد'}\n\n"
        "اكتب وصفًا محدّثًا لطريقة كلام هذا السيرفر في 3 أسطر كحد أقصى: اللهجة، الطول، "
        "المفردات، المزاج، ما يُضحكهم وما يُملّهم. بلا مقدمات. بالعربية."
    )
    note = await brain.answer(prompt)
    if not note:
        return
    note = note.strip()[:900]
    with db.conn() as c:
        c.execute("INSERT INTO style_notes(account_id,guild_id,note,version,updated) VALUES(?,?,?,1,?) "
                  "ON CONFLICT(account_id,guild_id) DO UPDATE SET note=excluded.note, "
                  "version=version+1, updated=excluded.updated", (aid, gid, note, time.time()))
        top = c.execute("SELECT user_id FROM profiles WHERE guild_id=? ORDER BY updated DESC LIMIT 6",
                        (gid,)).fetchall()
    for r in top:
        card = user_card(gid, r["user_id"])
        if not card:
            continue
        p = await brain.answer(f"لخّص في سطر واحد بلا مقدمات: {card}")
        if p:
            with db.conn() as c:
                c.execute("UPDATE profiles SET note=?, updated=? WHERE guild_id=? AND user_id=?",
                          (p.strip()[:200], time.time(), gid, r["user_id"]))
    with db.conn() as c:
        c.execute("DELETE FROM vocab WHERE guild_id=? AND term NOT IN "
                  "(SELECT term FROM vocab WHERE guild_id=? ORDER BY n DESC LIMIT 250)", (gid, gid))
    log(f"[{aid}] تجميع تعلّم {gid} → نسخة جديدة")
