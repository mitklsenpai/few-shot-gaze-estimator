"""Standalone GazeLab ranking service. Does not load the gaze model."""
import asyncio
from collections import defaultdict, deque
from contextlib import closing, contextmanager
import hashlib
import hmac
import os
from pathlib import Path
import sqlite3
import time
import unicodedata

from fastapi import FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=80)


class Finish(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ticket: str = Field(min_length=1, max_length=180)
    hits: int = Field(ge=0, le=30)


def award(hits):
    for tier, (minimum, points) in enumerate(((27,40),(24,20),(18,10),(12,5),(0,1)), 1):
        if hits >= minimum:
            return tier, points


def clean_name(raw):
    name = ' '.join(unicodedata.normalize('NFC', raw).split())
    if (not 2 <= len(name) <= 24 or not any(c.isalnum() for c in name)
            or any(not (c.isalnum() or c in ' ._-' or unicodedata.category(c)=='Mn') for c in name)):
        raise HTTPException(422, 'Tên cần 2–24 ký tự gồm chữ, số, dấu cách, dấu chấm, gạch ngang hoặc gạch dưới.')
    return name


def create_app(directory=None, now=time.time):
    root = Path(directory or os.environ.get('BOARD_DIR', Path.home()/'.local/share/gazelab'))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    keyfile = root/'signing.key'
    db = root/'leaderboard.sqlite3'
    if keyfile.exists() and not db.exists():
        raise RuntimeError('Restore leaderboard.sqlite3 alongside the existing signing key.')
    if not keyfile.exists():
        if db.exists():
            raise RuntimeError('Restore signing.key alongside the existing leaderboard.')
        with os.fdopen(os.open(keyfile, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600),'wb') as f:
            f.write(os.urandom(32))
    key = keyfile.read_bytes()
    if len(key)!=32:
        raise RuntimeError('Invalid signing key')

    @contextmanager
    def connect(write=False):
        with closing(sqlite3.connect(db, timeout=5)) as con, con:
            con.row_factory = sqlite3.Row
            con.create_function('fold', 1, str.casefold, deterministic=True)
            con.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield con

    with connect(True) as con:
        con.execute('CREATE TABLE IF NOT EXISTS players(name TEXT PRIMARY KEY NOT NULL, elo INTEGER NOT NULL DEFAULT 0 CHECK(elo>=0))')
        con.execute('CREATE INDEX IF NOT EXISTS by_score ON players(elo DESC, name)')

    def sign(kind, payload):
        digest = hmac.new(key, f'{kind}:{payload}'.encode(), hashlib.sha256).hexdigest()
        return f'{payload}.{digest}'

    def verify(kind, value, count):
        payload = value.rpartition('.')[0]
        parts = payload.split('.')
        if (len(value)>180 or not value.isascii() or len(parts)!=count
                or any(not p.isdigit() for p in parts)
                or not hmac.compare_digest(sign(kind,payload),value)):
            raise HTTPException(401, 'Mã người chơi hoặc mã lượt thi không hợp lệ.')
        return tuple(map(int,parts))

    def player_id(auth):
        if not auth or not auth.startswith('Bearer '):
            raise HTTPException(401,'Hãy tạo tên người chơi trước.')
        return verify('player',auth[7:],1)[0]

    def profile(con, pid):
        row = con.execute('SELECT name, elo, 1+(SELECT COUNT(*) FROM players WHERE elo>p.elo) AS rank FROM players p WHERE rowid=?',(pid,)).fetchone()
        if not row:
            raise HTTPException(401,'Không tìm thấy hồ sơ.')
        return dict(row)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    origins = os.getenv('ORIGINS','http://127.0.0.1:5173,http://localhost:5173').split(',')
    attempts = defaultdict(deque)
    counter_key = os.urandom(32)
    next_cleanup = 0

    @app.middleware('http')
    async def guard(request: Request, call_next):
        nonlocal next_cleanup
        if request.method=='POST':
            size = request.headers.get('content-length','')
            if not size.isdecimal() or len(size)>4 or int(size)>1024:
                return JSONResponse({'detail':'Yêu cầu quá lớn.'},status_code=413)
            # Short-lived request counters only. No IPs or match logs in SQLite.
            addr = request.headers.get('cf-connecting-ip') or request.client.host
            signup = request.url.path=='/profile' and not request.headers.get('authorization')
            timestamp = now()
            cutoff = timestamp-60
            if timestamp>=next_cleanup:
                for k in list(attempts):
                    if attempts[k][-1]<=cutoff:
                        del attempts[k]
                next_cleanup = timestamp+60
            fingerprint = hmac.digest(counter_key,addr.encode(),'sha256')
            bucket = attempts[(fingerprint,signup)]
            while bucket and bucket[0]<=cutoff:
                bucket.popleft()
            if len(bucket)>=(8 if signup else 60):
                return JSONResponse({'detail':'Thao tác quá nhanh. Hãy đợi một phút.'},status_code=429)
            bucket.append(timestamp)
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        return response

    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=['GET','POST'],
                       allow_headers=['Authorization','Content-Type'], max_age=3600)

    viewers = set()
    watcher = None

    async def notify(ws):
        try:
            await asyncio.wait_for(ws.send_text('changed'), timeout=2)
        except (OSError, RuntimeError, WebSocketDisconnect, TimeoutError):
            viewers.discard(ws)
            try:
                await ws.close(code=1013)
            except (OSError, RuntimeError, WebSocketDisconnect):
                pass

    async def watch_changes():
        # One connection for all viewers. data_version also catches direct
        # admin updates, without storing an event log or reading player rows.
        with closing(sqlite3.connect(db, timeout=0)) as reader:
            last = None
            while viewers:
                try:
                    version = reader.execute('PRAGMA data_version').fetchone()[0]
                except sqlite3.OperationalError:
                    await asyncio.sleep(0.25)
                    continue
                if version != last:
                    last = version
                    await asyncio.gather(*(notify(ws) for ws in tuple(viewers)))
                await asyncio.sleep(0.25)

    @app.websocket('/leaderboard/live')
    async def live(ws: WebSocket):
        nonlocal watcher
        if ws.headers.get('origin') not in origins or len(viewers)>=96:
            await ws.close(code=1008)
            return
        await ws.accept()
        viewers.add(ws)
        try:
            if watcher is None or watcher.done():
                watcher = asyncio.create_task(watch_changes())
            else:
                await ws.send_text('changed')
            # This is a receive-only channel for browsers.
            if (await ws.receive())['type']=='websocket.receive':
                await ws.close(code=1008)
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            viewers.discard(ws)

    @app.get('/leaderboard')
    def leaderboard(authorization: str | None=Header(None)):
        with connect() as con:
            rows=con.execute('SELECT name,elo,rank() OVER(ORDER BY elo DESC) AS rank FROM players ORDER BY elo DESC,name LIMIT 100')
            return {'players':[dict(row) for row in rows],
                    'me':profile(con,player_id(authorization)) if authorization else None}

    @app.post('/profile')
    def save_profile(body: Rename, authorization: str | None=Header(None)):
        name=clean_name(body.name)
        with connect(True) as con:
            pid=player_id(authorization) if authorization else 0
            if con.execute('SELECT 1 FROM players WHERE fold(name)=? AND rowid<>?',(name.casefold(),pid)).fetchone():
                raise HTTPException(409,'Tên đã có người dùng. Hãy chọn tên khác.')
            # The implicit SQLite rowid stays with this record across renames.
            # No delete/recreate operation is exposed.
            if pid:
                con.execute('UPDATE players SET name=? WHERE rowid=?',(name,pid))
            else:
                pid=con.execute('INSERT INTO players(name) VALUES(?)',(name,)).lastrowid
            return {'me':profile(con,pid),'token':sign('player',pid)}

    @app.post('/start')
    def start(authorization: str | None=Header(None)):
        pid=player_id(authorization)
        with connect() as con:
            me=profile(con,pid)
        return {'ticket':sign('round',f"{pid}.{me['elo']}.{int(now()*1000)}"),'me':me}

    @app.post('/finish')
    def finish(body: Finish, authorization: str | None=Header(None)):
        pid=player_id(authorization)
        owner,elo,issued=verify('round',body.ticket,3)
        age=int(now()*1000)-issued
        if owner!=pid or not 18000<=age<=1800000:
            raise HTTPException(409,'Lượt thi chưa hoàn thành hoặc đã hết hạn.')
        tier,points=award(body.hits)
        with connect(True) as con:
            before=profile(con,pid)
            # Every reward is positive, so the old total is a single-use version.
            if before['elo']!=elo:
                raise HTTPException(409,'Điểm đã thay đổi. Hãy kiểm tra bảng xếp hạng.')
            con.execute('UPDATE players SET elo=elo+? WHERE rowid=?',(points,pid))
            return {'me':profile(con,pid),'previousRank':before['rank'],'tier':tier,'points':points}
    return app
