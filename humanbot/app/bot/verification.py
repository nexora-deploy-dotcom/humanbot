import asyncio, base64, os, random, re
import httpx
import discord

HINTS = ("verify", "verification", "captcha", "تحقق", "تفعيل", "تأكيد", "بوابة")
CHANNELS = ("verify", "verification", "captcha", "تحقق", "rules", "welcome")


async def _solve(data, log):
    key = os.getenv("CAPTCHA_API_KEY")
    if not key:
        return None
    try:
        async with httpx.AsyncClient(timeout=90) as c:
            r = await c.post("https://2captcha.com/in.php", data={
                "key": key, "method": "base64", "body": base64.b64encode(data).decode(), "json": 1})
            rid = r.json().get("request")
            for _ in range(20):
                await asyncio.sleep(5)
                r = await c.post("https://2captcha.com/res.php",
                                 params={"key": key, "action": "get", "id": rid, "json": 1})
                if r.json().get("status") == 1:
                    return r.json()["request"]
    except Exception as e:
        log(f"captcha {e}")
    return None


async def handle(client, m, brain, log):
    if m.author.id == client.user.id:
        return False
    content = (m.content or "").lower()
    name = (getattr(m.channel, "name", "") or "").lower()
    if not (any(k in content for k in HINTS)
            or any(k in name for k in CHANNELS)
            or m.components or m.reactions):
        return False
    await asyncio.sleep(random.uniform(1.5, 4))
    for r in m.reactions:
        try:
            await m.add_reaction(r.emoji)
            return True
        except Exception:
            continue
    for row in m.components:
        for ch in getattr(row, "children", []):
            if isinstance(ch, discord.Button) and not ch.disabled:
                lbl = (ch.label or "").lower()
                if any(k in lbl for k in ("verify", "تحقق", "accept", "قبول", "start")) or not lbl:
                    try:
                        await ch.click()
                        await asyncio.sleep(random.uniform(2, 4))
                        return True
                    except Exception:
                        continue
    for att in m.attachments:
        if (att.content_type or "").startswith("image/"):
            ans = await _solve(await att.read(), log)
            if ans:
                await m.channel.send(ans)
                return True
    if "?" in content or "؟" in content or "اكتب" in content:
        q = re.sub(r"<@!?\d+>", "", m.content).strip()
        ans = await brain.answer(f"سؤال تحقق، الجواب فقط: {q}", max_tokens=40)
        if ans:
            await m.channel.send(ans)
            return True
    return False
