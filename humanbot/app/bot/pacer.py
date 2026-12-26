import asyncio, random, time

CURVE = {0: .5, 1: .45, 2: .4, 3: .35, 4: .35, 5: .4, 6: .5, 7: .65, 8: .8, 9: .95,
         10: 1.0, 11: 1.05, 12: 1.1, 13: 1.05, 14: 1.0, 15: 1.05, 16: 1.15,
         17: 1.3, 18: 1.45, 19: 1.55, 20: 1.6, 21: 1.55, 22: 1.4, 23: 1.1}


class Pacer:
    def __init__(self, budget_getter, tz_offset):
        self._b, self.tz, self._last = budget_getter, tz_offset, 0.0
        self._lock = asyncio.Lock()

    def next_interval(self):
        h = time.localtime(time.time() + self.tz * 3600).tm_hour
        return (86400 / max(self._b(), 1)) * (1 / CURVE.get(h, 1.0)) * random.uniform(0.55, 1.65)

    async def wait(self, stop):
        async with self._lock:
            need = max(0.0, self.next_interval() - (time.time() - self._last))
            while need > 0 and not stop.is_set():
                s = min(need, 2.0)
                await asyncio.sleep(s)
                need -= s
            self._last = time.time()
