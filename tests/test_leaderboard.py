from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/leaderboard'))
from board import create_app, award


@pytest.fixture
def game(tmp_path):
    clock=[1000]
    with TestClient(create_app(tmp_path,lambda:clock[0])) as client:
        yield client,clock


def register(client,name):
    result=client.post('/profile',json={'name':name})
    assert result.status_code==200
    return {'Authorization':'Bearer '+result.json()['token']}


def test_tiers():
    assert [award(n) for n in (0,11,12,17,18,23,24,26,27,30)]==[
        (5,1),(5,1),(4,5),(4,5),(3,10),(3,10),(2,20),(2,20),(1,40),(1,40)]


def test_stored_fields_and_rename(game,tmp_path):
    client,clock=game
    a=register(client,'  Ánh   Trần ')
    b=register(client,'Lan')
    assert client.post('/profile',json={'name':'ánh trần'}).status_code==409
    assert client.post('/profile',json={'name':'Lan'},headers=a).status_code==409
    assert client.post('/profile',json={'name':'<script>'}).status_code==422
    assert client.post('/profile',json={'name':'Lan','elo':100}).status_code==422
    assert client.post('/profile',json={'name':'Fake'},headers={'Authorization':'Bearer 1.bad'}).status_code==401
    ticket=client.post('/start',headers=a,json={}).json()['ticket']
    clock[0]+=18
    result=client.post('/finish',headers=a,json={'hits':27,'ticket':ticket}).json()
    assert result['me']==dict(name='Ánh Trần',elo=40,rank=1)
    assert client.post('/profile',headers=a,json={'name':'Minh'}).json()['me']['elo']==40
    c=register(client,'Ánh Trần')
    assert client.get('/leaderboard',headers=c).json()['me']['elo']==0
    assert client.get('/leaderboard',headers=b).json()['me']['rank']==2
    with TestClient(create_app(tmp_path)) as reloaded:
        assert reloaded.get('/leaderboard',headers=a).json()['me']==dict(name='Minh',elo=40,rank=1)
    with closing(sqlite3.connect(tmp_path/'leaderboard.sqlite3')) as db, db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()==[('players',)]
        assert [r[1] for r in db.execute('PRAGMA table_info(players)')]==['name','elo']


def test_ticket_validation_and_racing_submissions(game):
    client,clock=game
    auth=register(client,'Player')
    other=register(client,'Player 2')
    body=dict(ticket=client.post('/start',headers=auth,json={}).json()['ticket'],hits=24)
    assert client.post('/finish',headers=auth,json=body).status_code==409
    clock[0]+=20
    assert client.post('/finish',headers=other,json=body).status_code==409
    for invalid in [{'hits':31},{'hits':True},{'hits':-1},{'elo':40},{'name':'admin'}]:
        assert client.post('/finish',headers=auth,json=body|invalid).status_code==422
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _:client.post('/finish',headers=auth,json=body).status_code,range(2)))==[200,409]
    assert client.get('/leaderboard',headers=auth).json()['me']['elo']==20
    body['ticket']=client.post('/start',headers=auth,json={}).json()['ticket']
    clock[0]+=1801
    assert client.post('/finish',headers=auth,json=body).status_code==409


def test_top100_and_personal_rank(game,tmp_path):
    client,_=game
    auth=register(client,'My player')
    with closing(sqlite3.connect(tmp_path/'leaderboard.sqlite3')) as db, db:
        db.executemany('INSERT INTO players VALUES (?,?)',[(str(i),i) for i in range(1,110)])
    board=client.get('/leaderboard',headers=auth).json()
    assert len(board['players'])==100
    assert board['players'][0]['elo']==109 and board['me']['rank']==110


def test_public_fields_and_rate_limit(game):
    client,clock=game
    for i in range(8):
        register(client,f'Player {i}')
    response=client.get('/leaderboard')
    assert response.headers['cache-control']=='no-store'
    assert response.json()['me'] is None
    assert all(set(row)=={'name','elo','rank'} for row in response.json()['players'])
    assert client.post('/profile',json={'name':'Too fast'}).status_code==429
    clock[0]+=61
    register(client,'New player')


@pytest.mark.parametrize('missing',['signing.key','leaderboard.sqlite3'])
def test_incomplete_restore_is_rejected(tmp_path,missing):
    create_app(tmp_path)
    (tmp_path/missing).unlink()
    with pytest.raises(RuntimeError,match='Restore'):
        create_app(tmp_path)


def test_live_updates_only_send_change_signals(tmp_path,monkeypatch):
    origin='https://test.example'
    monkeypatch.setenv('ORIGINS',origin)
    endpoint='/leaderboard/live'
    with TestClient(create_app(tmp_path)) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(endpoint,headers={'origin':'https://other.example'}):
                pytest.fail('Unexpected origin accepted')
        with client.websocket_connect(endpoint,headers={'origin':origin}) as viewer:
            assert viewer.receive_text()=='changed'
            auth=register(client,'Tên cũ')
            assert viewer.receive_text()=='changed'
            assert client.post('/profile',headers=auth,json={'name':'Tên mới'}).status_code==200
            assert viewer.receive_text()=='changed'
            with closing(sqlite3.connect(tmp_path/'leaderboard.sqlite3')) as db, db:
                db.execute('UPDATE players SET elo=999')
            assert viewer.receive_text()=='changed'
            viewer.send_text('unexpected')
            with pytest.raises(WebSocketDisconnect):
                viewer.receive_text()
