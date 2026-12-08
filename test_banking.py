"""Exercise bank invariants and the telemetry privacy boundary in an isolated database."""

import subprocess
import sys


def test_banking_contract(tmp_path):
    script = """
from banking.app import app,engine
from fastapi.testclient import TestClient
from pathlib import Path
import sqlite3, os
root=Path(os.environ['BANK_HOME'])
with TestClient(app) as c:
    def login(name,pw):
        d=c.post('/v1/login',json=dict(name=name,password=pw)).json()
        return {'Authorization':'Bearer '+d['token']}
    admin=login('admin',(root/'admin-password.txt').read_text())
    users=[]
    password=os.urandom(24).hex()
    for name in ('alice','bob'):
        r=c.post('/v1/accounts',headers=admin,json=dict(name=name,password=password))
        assert r.status_code==201
        users.append(r.json()['id'])
    a,b=users
    auth=login('alice',password)
    assert c.get(f'/v1/accounts/{b}',headers=auth).status_code==403
    assert c.post('/v1/accounts',headers=auth,json=dict(name='other',password=password)).status_code==403
    pay=dict(cents=125,recipient=b,request_id='fixture-001')
    r=c.post('/v1/transfers',headers=auth,json=pay)
    assert r.status_code==200 and r.json()==c.post('/v1/transfers',headers=auth,json=pay).json()
    assert c.post('/v1/transfers',headers=auth,json={**pay,'cents':126}).status_code==409
    assert c.get(f'/v1/accounts/{a}',headers=auth).json()['cents']==9875
    assert c.get(f'/v1/accounts/{b}',headers=admin).json()['cents']==10125
    assert len(c.get('/v1/ledger',headers=admin).json())==1
    assert c.post(f'/v1/accounts/{a}/disable',headers=admin).status_code==200
    assert c.get('/v1/ledger',headers=auth).status_code==401
    # The last supported field survives a long credential elsewhere in the document.
    c.post('/v1/transfers',headers=auth,json={'password':'x'*8000,'cents':15000})
    with sqlite3.connect(root/'bank.sqlite') as db:
        docs=' '.join(d[0] for d in db.execute('select document from events'))
    assert '"amount": "large"' in docs and password not in docs and auth['Authorization'][7:] not in docs
"""
    import os

    subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "BANK_HOME": str(tmp_path)},
        check=True,
    )
