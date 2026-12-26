import asyncio, collections, json, random, time
import discord

import app.db as db
from app.bot import learning, verification
from app.bot.brain import Brain
from app.bot.humanizer import Humanizer
from app.bot.pacer import Pacer
from app.security import decrypt

MAX_QUEUE = 40          # سقف الطابور لكل قناة
REFRESH_SECS = 2.0      # كل الأرقام والشخصية تُقرأ حيًّا كل ثانيتين
CONSOLIDATE_SECS = 1500  # التجميع كل 25 دقيقة لكل سيرفر


class Worker:
    def __init__(self, acc, persona, tasks, api_key, log):
        self.acc, self.p = acc, persona
        self.tasks = {t["id"]: t for t in tasks}
        self.log = log
        self.learning = bool(acc.get("learning", 1))
        self.brain = Brain(persona, api_key)
        self.human = Humanizer(persona)
        self.pacer = Pacer(self._budget, persona.get("tz_offset", 3))
        self.client = discord.Client(intents=discord.Intents.all())
        self.queues = collections.defaultdict(collections.deque)
        self.queued = set()
        self._seen_set = set()
        self._seen = collections.deque(maxlen=4000)
        self.user_cd, self.chan_cd = {}, {}
        self.hour_stamps = collections.defaultdict(list)
        self.stop_event = asyncio.Event()
        self.running = False
        self._disp = self._pro = self._learn = None
        self._mem = collections.defaultdict(lambda: collections.deque(maxlen=25))
        self._own_texts = collections.OrderedDict()
        self._pending = {}
        self._refresh_ts = 0.0
        self._wire()

    # ---------- الإعداد الحي ----------
    def _refresh(self, force=False):
        now = time.time()
        if not force and now - self._refresh_ts < REFRESH_SECS:
            return
        self._refresh_ts = now
        try:
            with db.conn() as c:
                a = c.execute("SELECT daily_budget, learning FROM accounts WHERE id=?",
                              (self.acc["id"],)).fetchone()
                if a:
                    self.acc["daily_budget"] = a["daily_budget"]
                    self.learning = bool(a["learning"])
                pr = c.execute("SELECT * FROM personas WHERE account_id=?",
                               (self.acc["id"],)).fetchone()
                if pr:
                    self.p = dict(pr)
                    self.human.p = self.p
                    self.brain.p = self.p
                    self.pacer.tz = self.p.get("tz_offset", 3)
                rows = c.execute("SELECT * FROM tasks WHERE account_id=?",
                                 (self.acc["id"],)).fetchall()
            tasks = {}
            for r in rows:
                t = dict(r)
                t["channels"] = json.loads(t["channels"] or "[]")
                t["keywords"] = json.loads(t["keywords"] or "[]")
                tasks[t["id"]] = t
            self.tasks = tasks
        except Exception as e:
            self.log(f"[{self.acc['label']}] refresh {e}")

    def _budget(self):
        self._refresh()
        return self.acc.get("daily_budget", 0)

    def _remaining(self, tid, cid):
        return db.get_target(tid) - db.sent_channel(self.acc["id"], cid)

    def _task_for(self, ch):
        self._refresh()
        if ch is None or getattr(ch, "guild", None) is None:
            return None
        for t in self.tasks.values():
            if not t["enabled"] or t["guild_id"] != ch.guild.id:
                continue
            if t["channels"] and ch.id not in t["channels"]:
                continue
            if isinstance(ch, discord.TextChannel):
                return t
        return None

    def _active(self):
        h = time.localtime(time.time() + self.p.get("tz_offset", 3) * 3600).tm_hour
        lo, hi = int(self.p.get("active_from", 10)), int(self.p.get("active_to", 24))
        return lo <= h < hi if lo <= hi else (h >= lo or h < hi)

    def _hourly_ok(self, t, cid):
        s = [x for x in self.hour_stamps[cid] if time.time() - x < 3600]
        self.hour_stamps[cid] = s
        return len(s) < int(t.get("max_per_hour", 25))

    def _seen_once(self, mid):
        if mid in self._seen_set:
            return False
        self._seen_set.add(mid)
        self._seen.append(mid)
        if len(self._seen) >= self._seen.maxlen:
            self._seen_set = set(self._seen)
        return True

    async def _record(self, ch, text, sent):
        db.bump(self.acc["id"], ch.id)
        db.log(self.acc["id"], ch.guild.id if ch.guild else 0, ch.id, "out", text)
        self.chan_cd[ch.id] = time.time()
        self.hour_stamps[ch.id].append(time.time())
        self._mem[ch.id].append({"author": "أنت", "content": text, "is_self": True})
        trig = self._pending.get(ch.id, "")
        if sent:
            self._own_texts[sent.id] = text
            while len(self._own_texts) > 300:
                self._own_texts.popitem(last=False)
        if self.learning and getattr(ch, "guild", None) and sent:
            learning.add_own(sent.id, self.acc["id"], ch.guild.id, ch.id, trig)

    def _wire(self):
        c = self.client

        @c.event
        async def on_ready():
            self.running = True
            self.log(f"[{self.acc['label']}] متصل كـ {c.user}")
            if not self._disp:
                self._disp = asyncio.create_task(self._dispatch())
                self._pro = asyncio.create_task(self._proactive())
                self._learn = asyncio.create_task(self._consolidate())

        @c.event
        async def on_reaction_add(reaction, user):
            if user.id == c.user.id or not self.learning:
                return
            try:
                if reaction.message.author.id == c.user.id:
                    learning.score(reaction.message.id, 2.0,
                                   self._own_texts.get(reaction.message.id))
            except Exception as e:
                self.log(f"score {e}")

        @c.event
        async def on_message(m):
            if m.author.id == c.user.id:
                return
            try:
                if await verification.handle(c, m, self.brain, self.log):
                    return
            except Exception as e:
                self.log(f"[{self.acc['label']}] verify {e}")
            task = self._task_for(m.channel)
            if task is None or m.author.bot or m.guild is None:
                return
            if not self._active():
                return

            if self.learning:
                try:
                    learning.observe(m.guild.id, m.author.id, m.author.display_name, m.content)
                    if (m.reference and m.reference.resolved
                            and m.reference.resolved.author.id == c.user.id):
                        learning.score(m.reference.resolved.id, 3.0,
                                       self._own_texts.get(m.reference.resolved.id))
                except Exception as e:
                    self.log(f"[{self.acc['label']}] learn {e}")

            db.log(self.acc["id"], m.guild.id, m.channel.id, "in", m.content)
            self._mem[m.channel.id].append(
                {"author": m.author.display_name, "content": m.content[:900], "is_self": False})
            self._pending[m.channel.id] = f"{m.author.display_name}: {m.content[:200]}"

            if not self._seen_once(m.id):
                return
            if db.sent_today(self.acc["id"]) >= self._budget():
                return
            if self._remaining(task["id"], m.channel.id) <= 0:
                return
            if not self._hourly_ok(task, m.channel.id):
                return
            if time.time() - self.user_cd.get(m.author.id, 0) < 75:
                return
            if time.time() - self.chan_cd.get(m.channel.id, 0) < 25:
                return

            kws = [k.lower() for k in task["keywords"]]
            hit = any(k in m.content.lower() for k in kws)
            if not (c.user in m.mentions or hit or m.channel.id in task["channels"]):
                if random.random() > 0.4:
                    return
            if random.random() < float(self.p.get("skip_rate", 0.2)):
                return

            q = self.queues[m.channel.id]
            if m.id in self.queued:
                return
            while len(q) >= MAX_QUEUE:            # طابور لكل قناة بسقف 40، يُسقط الأقدم
                old = q.popleft()
                self.queued.discard(old.id)
            q.append(m)
            self.queued.add(m.id)

        @c.event
        async def on_guild_join(g):
            self.log(f"[{self.acc['label']}] سيرفر جديد {g.name}")
            await asyncio.sleep(5)
            for ch in g.text_channels:
                try:
                    async for msg in ch.history(limit=12):
                        await verification.handle(c, msg, self.brain, self.log)
                except Exception as e:
                    self.log(f"[{self.acc['label']}] scan {e}")

    async def _dispatch(self):
        while not self.stop_event.is_set():
            ready = [cid for cid, q in self.queues.items() if q]
            if not ready:
                await asyncio.sleep(2)
                continue
            if not self._active() or db.sent_today(self.acc["id"]) >= self._budget():
                await asyncio.sleep(5)
                continue
            cid = random.choice(ready)
            m = self.queues[cid].popleft()
            self.queued.discard(m.id)
            task = self._task_for(m.channel)
            if task is None or self._remaining(task["id"], m.channel.id) <= 0:
                continue
            await self.pacer.wait(self.stop_event)
            if self.stop_event.is_set():
                break
            if db.sent_today(self.acc["id"]) >= self._budget():
                continue
            try:
                m.channel._last_uid = m.author.id
                text = await self.brain.reply(
                    m.channel, list(self._mem[m.channel.id]), self.acc["id"],
                    hint=f"ترد على: {m.author.display_name}: {m.content}")
                if not text:
                    continue
                if await self.human.send(m.channel, text, reply_to=m,
                                         on_sent=lambda t, s: self._record(m.channel, t, s)):
                    self.user_cd[m.author.id] = time.time()
            except discord.HTTPException as e:
                if e.status == 429:
                    await asyncio.sleep(getattr(e, "retry_after", 15) + random.uniform(1, 4))
                else:
                    self.log(f"[{self.acc['label']}] HTTP {e.status}")
            except Exception as e:
                self.log(f"[{self.acc['label']}] {e}")

    async def _proactive(self):
        while not self.stop_event.is_set():
            await asyncio.sleep(30)
            self._refresh()
            if not self._active():
                continue
            for t in list(self.tasks.values()):
                if not t["enabled"] or t["mode"] != "proactive":
                    continue
                if db.sent_today(self.acc["id"]) >= self._budget():
                    break
                g = self.client.get_guild(t["guild_id"])
                if not g:
                    continue
                chans = [x for x in g.text_channels if not t["channels"] or x.id in t["channels"]]
                if not chans:
                    continue
                ch = random.choice(chans)
                if self._remaining(t["id"], ch.id) <= 0 or len(self._mem[ch.id]) < 2:
                    continue
                await self.pacer.wait(self.stop_event)
                try:
                    text = await self.brain.reply(ch, list(self._mem[ch.id]), self.acc["id"],
                                                 hint="أضف مداخلة قصيرة تكمّل الحديث.")
                    if text:
                        await self.human.send(ch, text,
                                             on_sent=lambda t2, s: self._record(ch, t2, s))
                except Exception as e:
                    self.log(f"[{self.acc['label']}] pro {e}")

    async def _consolidate(self):
        while not self.stop_event.is_set():
            await asyncio.sleep(CONSOLIDATE_SECS)
            self._refresh(force=True)
            if not self.learning:
                continue
            for t in list(self.tasks.values()):
                try:
                    await learning.consolidate(self.brain, self.acc["id"], t["guild_id"], self.log)
                except Exception as e:
                    self.log(f"learn {e}")

    async def start(self):
        self.stop_event.clear()
        try:
            await self.client.start(decrypt(self.acc["token_enc"]))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.log(f"[{self.acc['label']}] فشل الاتصال: {e}")

    async def stop(self):
        self.stop_event.set()
        for t in (self._disp, self._pro, self._learn):
            if t:
                t.cancel()
        self._disp = self._pro = self._learn = None
        self.running = False
        try:
            if not self.client.is_closed():
                await self.client.close()
        except Exception as e:
            self.log(f"[{self.acc['label']}] stop {e}")
