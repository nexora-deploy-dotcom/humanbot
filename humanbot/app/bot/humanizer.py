import asyncio, random, re


class Humanizer:
    def __init__(self, persona):
        self.p = persona

    def _read(self, t):
        b = len(t) * 0.045
        if random.random() < 0.18:
            b += random.uniform(3, 11)
        return max(0.5, min(b, 14)) * random.uniform(0.6, 1.7)

    def _type(self, t):
        ms = len(t) * random.uniform(38, 62)
        if random.random() < 0.22:
            ms += random.uniform(900, 3200)
        return max(0.8, min(ms, 9000)) / 1000

    def _typo(self, text):
        w = text.split(" ")
        idx = [i for i, x in enumerate(w) if len(x) > 4 and x.isalpha()]
        if not idx:
            return text, None
        i = random.choice(idx)
        x = w[i]
        j = random.randrange(1, len(x) - 1)
        w[i] = x[:j] + x[j + 1] + x[j] + x[j + 2:]
        return " ".join(w), x

    def _deco(self, t):
        t = t.strip()
        if random.random() < 0.5 and t:
            t = t[0].lower() + t[1:]
        if random.random() < 0.4:
            t = t.rstrip(".!")
        if random.random() < self.p.get("emoji_rate", 0.08):
            t += " " + random.choice(["😂", "🔥", "👍", "🙂", "💀", "❤️"])
        fix = None
        if random.random() < self.p.get("typo_rate", 0.12):
            t, fix = self._typo(t)
        return t, fix

    def _split(self, t):
        if random.random() > self.p.get("split_rate", 0.35) or len(t) < 80:
            return [t]
        parts = [x for x in re.split(r"(?<=[.!؟?])\s+", t) if x.strip()]
        return parts[:3] if len(parts) > 1 else [t]

    async def send(self, channel, text, reply_to=None, on_sent=None):
        text = (text or "").strip()
        if not text:
            return False
        parts = self._split(text)
        for i, part in enumerate(parts):
            body, fix = self._deco(part)
            if not body.strip():
                continue
            await asyncio.sleep(self._read(body))
            async with channel.typing():
                await asyncio.sleep(self._type(body))
            try:
                if i == 0 and reply_to and random.random() < self.p.get("reply_rate", 0.6):
                    sent = await reply_to.reply(body, mention_author=random.random() < 0.55)
                else:
                    sent = await channel.send(body)
            except Exception:
                return False
            if on_sent:
                await on_sent(body, sent)
            if fix and random.random() < 0.5:
                await asyncio.sleep(random.uniform(2, 4.5))
                async with channel.typing():
                    await asyncio.sleep(0.7)
                try:
                    await channel.send(f"*{fix}")
                except Exception:
                    fix = None
            if i < len(parts) - 1:
                await asyncio.sleep(random.uniform(3, 12))
        return True
