import os, sqlite3
from contextlib import contextmanager

DB_PATH = os.getenv("DB_PATH", "data/humanbot.db")
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY, label TEXT, token_enc TEXT, daily_budget INTEGER DEFAULT 400,
  enabled INTEGER DEFAULT 1, learning INTEGER DEFAULT 1, created_at REAL);
CREATE TABLE IF NOT EXISTS personas(
  account_id INTEGER PRIMARY KEY, name TEXT, style TEXT, bio TEXT, language TEXT DEFAULT 'ar',
  temperature REAL DEFAULT 0.95, max_chars INTEGER DEFAULT 220, emoji_rate REAL DEFAULT 0.08,
  typo_rate REAL DEFAULT 0.12, split_rate REAL DEFAULT 0.35, reply_rate REAL DEFAULT 0.6,
  skip_rate REAL DEFAULT 0.2, active_from INTEGER DEFAULT 10, active_to INTEGER DEFAULT 24,
  tz_offset INTEGER DEFAULT 3);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, account_id INTEGER, guild_id INTEGER, channels TEXT DEFAULT '[]',
  daily_target INTEGER DEFAULT 30, mode TEXT DEFAULT 'reactive', max_per_hour INTEGER DEFAULT 25,
  keywords TEXT DEFAULT '[]', enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS counters(
  account_id INTEGER, channel_id INTEGER, day TEXT, sent INTEGER DEFAULT 0,
  PRIMARY KEY(account_id, channel_id, day));
CREATE TABLE IF NOT EXISTS logs(
  id INTEGER PRIMARY KEY, account_id INTEGER, guild_id INTEGER, channel_id INTEGER,
  direction TEXT, content TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS vocab(guild_id INTEGER, term TEXT, n INTEGER DEFAULT 1, PRIMARY KEY(guild_id, term));
CREATE TABLE IF NOT EXISTS gstats(
  guild_id INTEGER, day TEXT, msgs INTEGER DEFAULT 0, chars INTEGER DEFAULT 0,
  emojis INTEGER DEFAULT 0, questions INTEGER DEFAULT 0, PRIMARY KEY(guild_id, day));
CREATE TABLE IF NOT EXISTS profiles(
  guild_id INTEGER, user_id INTEGER, display TEXT, note TEXT, updated REAL,
  PRIMARY KEY(guild_id, user_id));
CREATE TABLE IF NOT EXISTS samples(
  id INTEGER PRIMARY KEY, guild_id INTEGER, trigger TEXT, reply TEXT, score REAL DEFAULT 0, ts REAL);
CREATE TABLE IF NOT EXISTS style_notes(
  account_id INTEGER, guild_id INTEGER, note TEXT, version INTEGER DEFAULT 1, updated REAL,
  PRIMARY KEY(account_id, guild_id));
CREATE TABLE IF NOT EXISTS own_msgs(
  mid INTEGER PRIMARY KEY, account_id INTEGER, guild_id INTEGER, channel_id INTEGER,
  trigger TEXT, ts REAL, score REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS learned_count(account_id INTEGER, guild_id INTEGER, n INTEGER DEFAULT 0,
  PRIMARY KEY(account_id, guild_id));
"""


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)


def log(aid, gid, cid, d, content):
    with conn() as c:
        c.execute("INSERT INTO logs(account_id,guild_id,channel_id,direction,content,ts) "
                  "VALUES(?,?,?,?,?,strftime('%s','now'))", (aid, gid, cid, d, content[:1500]))
        c.execute("DELETE FROM logs WHERE id < (SELECT MAX(id) FROM logs) - 6000")


def bump(aid, cid):
    with conn() as c:
        c.execute("INSERT INTO counters(account_id,channel_id,day,sent) VALUES(?,?,date('now'),1) "
                  "ON CONFLICT(account_id,channel_id,day) DO UPDATE SET sent=sent+1", (aid, cid))


def sent_today(aid):
    with conn() as c:
        r = c.execute("SELECT COALESCE(SUM(sent),0) s FROM counters WHERE account_id=? AND day=date('now')",
                      (aid,)).fetchone()
    return r["s"]


def sent_channel(aid, cid):
    with conn() as c:
        r = c.execute("SELECT COALESCE(SUM(sent),0) s FROM counters WHERE account_id=? AND channel_id=? "
                      "AND day=date('now')", (aid, cid)).fetchone()
    return r["s"]


def get_budget(aid):
    with conn() as c:
        r = c.execute("SELECT daily_budget FROM accounts WHERE id=?", (aid,)).fetchone()
    return r["daily_budget"] if r else 0


def get_target(tid):
    with conn() as c:
        r = c.execute("SELECT daily_target FROM tasks WHERE id=?", (tid,)).fetchone()
    return r["daily_target"] if r else 0


def reset_today(aid):
    with conn() as c:
        c.execute("DELETE FROM counters WHERE account_id=? AND day=date('now')", (aid,))


def reset_learning(aid):
    with conn() as c:
        c.execute("DELETE FROM style_notes WHERE account_id=?", (aid,))
        c.execute("DELETE FROM own_msgs WHERE account_id=?", (aid,))
        c.execute("DELETE FROM learned_count WHERE account_id=?", (aid,))
