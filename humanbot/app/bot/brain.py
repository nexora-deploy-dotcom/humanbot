import asyncio, re
import httpx
from app.bot import learning

BANNED = ["بالطبع", "بالتأكيد", "أهلاً", "مرحباً", "كلام جميل", "فعلاً"]


class Brain:
    def __init__(self, persona, key, base="https://api.venice.ai/api/v1", model="venice-uncensored"):
        self.p, self.key, self.base, self.model = persona, key, base, model
        self.own = []

    async def _call(self, messages, max_tokens=180, retries=3):
        payload = {"model": self.model, "messages": messages,
                   "temperature": self.p.get("temperature", 0.95), "top_p": 0.92,
                   "presence_penalty": 0.55, "frequency_penalty": 0.45, "max_tokens": max_tokens}
        async with httpx.AsyncClient(timeout=90) as c:
            for i in range(retries):
                try:
                    r = await c.post(f"{self.base}/chat/completions",
                                     json=payload,
                                     headers={"Authorization": f"Bearer {self.key}"})
                    if r.status_code == 200:
                        return r.json()["choices"][0]["message"]["content"].strip()
                    if r.status_code in (429, 500, 502, 503):
                        await asyncio.sleep(2 * (i + 1))
                        continue
                    raise RuntimeError(f"LLM {r.status_code}")
                except httpx.HTTPError:
                    if i == retries - 1:
                        raise
                    await asyncio.sleep(2)
        return ""

    def _sys(self, aid, gid, uid):
        # البذرة تتلاشى بعد 250 رسالة في السيرفر
        n = learning.learned_n(aid, gid)
        seed = self.p["style"] if n < 250 else self.p["style"][:120]
        parts = [f"أنت {self.p['name']}، إنسان حقيقي في سيرفر ديسكورد. {seed}"]
        if self.p.get("bio"):
            parts.append(self.p["bio"])

        note = learning.style_note(aid, gid)
        if note:
            parts.append(f"الأسلوب الذي تعلّمته من هذا السيرفر تحديدًا (اتّبعه بدل وصفك العام):\n{note}")

        v = learning.vibe(gid)
        parts.append(f"إيقاع السيرفر: متوسط الطول ~{v['avg_len']} حرف، إيموجي {v['emoji_rate']}%، "
                     f"أسئلة {v['question_rate']}%. طابق الإيقاع ولا تتجاوزه.")

        vocab = learning.top_vocab(gid, 18)
        if vocab:
            parts.append("مفردات يستخدمونها (استخدم بعضها طبيعيًا بلا تكلّف): " + ", ".join(vocab))

        card = learning.user_card(gid, uid) if uid else ""
        if card:
            parts.append(f"عن الشخص الذي ترد عليه: {card}")

        shots = learning.few_shots(gid)
        if shots:
            parts.append("أمثلة ناجحة سابقة (نفس الأسلوب، لا تنسخها):\n" +
                         "\n".join(f"- «{t[:70]}» ← {r[:110]}" for t, r in shots))

        parts.append(f"أقصى طول {self.p.get('max_chars', 220)} حرف. بلا ماركداون ولا مقدمات.")
        return "\n\n".join(parts)

    @staticmethod
    def _tok(t):
        return set(re.findall(r"\w+", t.lower()))

    def _similar(self, t):
        a = self._tok(t)
        if not a:
            return True
        return any(len(a & self._tok(o)) / len(a | self._tok(o)) > 0.7 for o in self.own[-30:])

    def _clean(self, t):
        t = t.replace("**", "").replace("*", "").replace("__", "").strip().strip('"')
        t = re.sub(r"^(?:[-•]\s*|\d+[.)]\s*)", "", t)
        for b in BANNED:
            if t.startswith(b):
                t = t[len(b):].lstrip(" ،,.:")
        return t.strip()

    async def reply(self, channel, history, aid, hint=""):
        gid = channel.guild.id if channel.guild else 0
        uid = getattr(channel, "_last_uid", 0)
        stream = learning.guild_stream(gid, 30)
        ctx = f"القناة: #{getattr(channel, 'name', 'x')}\n"
        if channel.topic:
            ctx += f"الموضوع: {channel.topic}\n"
        if stream:
            ctx += "ما يجري في السيرفر عمومًا:\n" + "\n".join(stream[-25:]) + "\n"
        ctx += "\nهذه القناة الآن:\n"
        for m in history:
            ctx += f"{'أنت' if m['is_self'] else m['author']}: {m['content']}\n"
        if hint:
            ctx += f"\n{hint}\n"
        ctx += "\nاكتب رسالتك فقط."

        msgs = [{"role": "system", "content": self._sys(aid, gid, uid)},
                {"role": "user", "content": ctx}]
        text = ""
        for _ in range(2):
            text = self._clean(await self._call(msgs))
            if text and not self._similar(text):
                break
            msgs.append({"role": "user", "content": "أعد الصياغة مختلفة تمامًا وأقصر."})
        if text:
            self.own.append(text)
            self.own = self.own[-60:]
        return text

    async def answer(self, q, max_tokens=200):
        return self._clean(await self._call(
            [{"role": "system", "content": "أجب مباشرة بلا مقدمات."},
             {"role": "user", "content": q}], max_tokens=max_tokens, retries=2))
