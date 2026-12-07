"""Background Web Push reminders. Keep DATA_DIR private and persistent."""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import webpush, WebPushException

DATA_DIR = os.path.abspath(os.environ.get('LIFE_ORGANIZER_DATA_DIR', os.path.join(os.path.dirname(os.path.dirname(__file__)), 'life-organizer-data')))
KEY_PATH = os.path.join(DATA_DIR, 'vapid-private.pem')
DB_PATH = os.path.join(DATA_DIR, 'reminders.sqlite3')
stop_event = threading.Event()

class ReminderError(Exception): pass

def database():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute('PRAGMA foreign_keys=ON')
    return conn

def init():
    os.makedirs(DATA_DIR, mode=0o700, exist_ok=True)
    if not os.path.exists(KEY_PATH):
        key=ec.generate_private_key(ec.SECP256R1())
        pem=key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        # Exclusive creation ensures an accidental restart never replaces the key.
        try:
            fd=os.open(KEY_PATH, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
            with os.fdopen(fd,'wb') as f: f.write(pem)
        except FileExistsError: pass
    with database() as db:
        db.execute('CREATE TABLE IF NOT EXISTS devices (token_hash TEXT PRIMARY KEY, endpoint TEXT UNIQUE NOT NULL, subscription TEXT NOT NULL, tz TEXT NOT NULL, subject TEXT NOT NULL, items TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS sent (token_hash TEXT NOT NULL, item_key TEXT NOT NULL, reminder_date TEXT NOT NULL, PRIMARY KEY(token_hash,item_key,reminder_date), FOREIGN KEY(token_hash) REFERENCES devices(token_hash) ON DELETE CASCADE)')
    os.chmod(DB_PATH,0o600)

def public_key():
    with open(KEY_PATH,'rb') as f: key=serialization.load_pem_private_key(f.read(), password=None)
    raw=key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')

def digest(token):
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,100}',token): raise ReminderError('Invalid device token. Enable reminders again.')
    return hashlib.sha256(token.encode()).hexdigest()

def valid_subscription(sub):
    if not isinstance(sub,dict): raise ReminderError('Invalid push subscription.')
    endpoint=sub.get('endpoint',''); u=urlsplit(endpoint)
    # Restrict destinations to browser push services; never act as a general URL proxy.
    if u.scheme!='https' or u.hostname not in ('fcm.googleapis.com','updates.push.services.mozilla.com') or u.port not in (None,443) or u.username or u.password or len(endpoint)>2048:
        raise ReminderError('This browser push service is not supported.')
    keys=sub.get('keys',{})
    if not isinstance(keys,dict) or not all(isinstance(keys.get(k),str) and 8<=len(keys[k])<=300 and re.fullmatch(r'[A-Za-z0-9_-]+',keys[k]) for k in ('p256dh','auth')):
        raise ReminderError('Invalid push subscription keys.')
    return endpoint

def valid_items(items):
    if not isinstance(items,list) or len(items)>5000: raise ReminderError('Too many reminder entries.')
    out=[]
    for item in items:
        if not isinstance(item,dict) or item.get('kind') not in ('bill','event'): raise ReminderError('Invalid reminder entry.')
        ident=item.get('id'); day=item.get('date')
        if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',ident): raise ReminderError('Invalid reminder entry ID.')
        if not isinstance(day,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day): raise ReminderError('Invalid reminder date.')
        try: date.fromisoformat(day)
        except ValueError: raise ReminderError('Invalid reminder date.')
        out.append({'kind':item['kind'],'id':ident,'date':day})
    return out

def valid_timezone(tz):
    if not isinstance(tz,str) or len(tz)>100: raise ReminderError('Invalid time zone.')
    try: ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError): raise ReminderError('Unknown time zone. Please check your phone settings.')
    return tz

def subscribe(sub, tz, items, subject):
    endpoint=valid_subscription(sub); tz=valid_timezone(tz); items=valid_items(items)
    token=secrets.token_urlsafe(32); token_hash=digest(token)
    with database() as db:
        db.execute('DELETE FROM devices WHERE endpoint=?',(endpoint,))
        db.execute('INSERT INTO devices VALUES(?,?,?,?,?,?)',(token_hash,endpoint,json.dumps(sub),tz,subject,json.dumps(items)))
    return token

def sync(token,tz,items):
    th=digest(token); tz=valid_timezone(tz); items=valid_items(items)
    with database() as db:
        cur=db.execute('UPDATE devices SET tz=?, items=? WHERE token_hash=?',(tz,json.dumps(items),th))
        if not cur.rowcount: raise ReminderError('Reminder registration not found. Enable reminders again.')

def unsubscribe(token):
    with database() as db: db.execute('DELETE FROM devices WHERE token_hash=?',(digest(token),))

def deliver(subscription, subject, payload):
    webpush(subscription_info=json.loads(subscription), data=json.dumps(payload), vapid_private_key=KEY_PATH,
            vapid_claims={'sub':subject}, ttl=43200, timeout=15)

def test(token):
    with database() as db: row=db.execute('SELECT subscription,subject FROM devices WHERE token_hash=?',(digest(token),)).fetchone()
    if not row: raise ReminderError('Reminder registration not found. Enable reminders again.')
    try: deliver(row[0],row[1],{'title':'Life Organizer test','body':'Notifications are working on this device.'})
    except (WebPushException, OSError, ValueError) as e: raise ReminderError('The push service could not send the test notification.') from e

def process_due(now=None, send=deliver):
    now=now or datetime.now(timezone.utc)
    with database() as db: devices=db.execute('SELECT token_hash,subscription,tz,subject,items FROM devices').fetchall()
    for th,subscription,tz,subject,raw in devices:
        try:
            local=now.astimezone(ZoneInfo(tz))
            if local.hour<8: continue
            today=local.date(); tomorrow=today+timedelta(days=1); candidates=[]
            with database() as db:
                for item in json.loads(raw):
                    day=date.fromisoformat(item['date'])
                    if day not in (today,tomorrow): continue
                    key=item['kind']+':'+item['id']+':'+item['date']
                    sent=db.execute('SELECT 1 FROM sent WHERE token_hash=? AND item_key=? AND reminder_date=?',(th,key,today.isoformat())).fetchone()
                    if not sent: candidates.append((key,day,item['kind']))
            if not candidates: continue
            n_today=sum(1 for _,day,_ in candidates if day==today); n_tomorrow=len(candidates)-n_today
            parts=[]
            if n_today: parts.append(f'{n_today} bill or event reminder(s) today')
            if n_tomorrow: parts.append(f'{n_tomorrow} bill or event reminder(s) tomorrow')
            # No names or details in the notification payload or server database.
            send(subscription,subject,{'title':'Life Organizer reminders','body':'; '.join(parts)+'. Open the app for details.'})
            with database() as db:
                for key,_,_ in candidates: db.execute('INSERT OR IGNORE INTO sent VALUES(?,?,?)',(th,key,today.isoformat()))
                db.execute('DELETE FROM sent WHERE reminder_date < ?',((today-timedelta(days=35)).isoformat(),))
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404,410):
                with database() as db: db.execute('DELETE FROM devices WHERE token_hash=?',(th,))
            else: print('Push send failed; will retry:', type(exc).__name__, flush=True)
        except Exception as exc:
            print('Reminder processing failed:',type(exc).__name__,flush=True)

def run_scheduler():
    while not stop_event.is_set():
        process_due()
        stop_event.wait(30)

def start_scheduler():
    worker=threading.Thread(target=run_scheduler,daemon=True,name='reminder-scheduler')
    worker.start()
    return worker
