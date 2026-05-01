# Telegram Bulk Member Panel v2 (Fixed)

## app.py

import asyncio
import csv, io, re, threading
from flask import Flask, render_template, request, jsonify
from telethon import TelegramClient, errors
from telethon.tl.functions.channels import InviteToChannelRequest
from telethon.tl.functions.messages import AddChatUserRequest
from telethon.tl.types import Chat, Channel

app = Flask(__name__)
app.secret_key='change-me'

pending_auth={}
active_clients={}
target_entities={}
last_report=None

loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()

def run_async(coro):
    fut = asyncio.run_coroutine_threadsafe(coro, loop)
    return fut.result()

def is_valid_username(u):
    u=u.strip().lstrip('@')
    return bool(re.match(r'^[a-zA-Z][a-zA-Z0-9_]{4,31}$', u))

async def init_async(api_id, api_hash, phone):
    session=f"tg_session_{phone.replace('+','')}"
    client=active_clients.get(phone)
    if not client:
        client=TelegramClient(session, int(api_id), api_hash, loop=loop)
        await client.connect()
        active_clients[phone]=client
    if not await client.is_user_authorized():
        r=await client.send_code_request(phone)
        return {'status':'need_code','phone_code_hash':r.phone_code_hash}
    me=await client.get_me()
    return {'status':'success','first_name':me.first_name}

async def verify_async(phone, code, hashv):
    client=active_clients[phone]
    await client.sign_in(phone=phone, code=code, phone_code_hash=hashv)
    me=await client.get_me()
    return {'first_name':me.first_name}

async def set_target_async(phone,target):
    client=active_clients[phone]
    target=target.replace('https://t.me/','').strip()
    entity=await client.get_entity(target)
    target_entities[phone]=entity
    return entity

async def add_users_async(phone, entity, usernames):
    client=active_clients[phone]
    success=[]; failed=[]
    for uname in usernames:
        uname=uname.strip().lstrip('@')
        if not is_valid_username(uname):
            failed.append({'username':uname,'reason':'Geçersiz format'})
            continue
        try:
            user=await client.get_entity(uname)
            if isinstance(entity, Chat):
                await client(AddChatUserRequest(chat_id=entity.id, user_id=user.id, fwd_limit=0))
            else:
                await client(InviteToChannelRequest(channel=entity, users=[user]))
            success.append(uname)
        except errors.UserAlreadyParticipantError:
            success.append(uname)
        except errors.FloodWaitError as e:
            failed.append({'username':uname,'reason':f'FloodWait {e.seconds}s'})
            await asyncio.sleep(e.seconds)
        except Exception as e:
            failed.append({'username':uname,'reason':str(e)})
        await asyncio.sleep(2)
    return success, failed

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/init', methods=['POST'])
def init():
    try:
        r=run_async(init_async(request.form['api_id'], request.form['api_hash'], request.form['phone']))
        if r['status']=='need_code':
            pending_auth[request.form['phone']]={'phone_code_hash':r['phone_code_hash']}
        return jsonify(r)
    except Exception as e:
        return jsonify({'status':'error','message':str(e)})

@app.route('/verify', methods=['POST'])
def verify():
    try:
        phone=request.form['phone']
        r=run_async(verify_async(phone, request.form['code'], pending_auth[phone]['phone_code_hash']))
        pending_auth.pop(phone,None)
        return jsonify({'status':'success','message':f"Giriş başarılı {r['first_name']}"})
    except Exception as e:
        return jsonify({'status':'error','message':str(e)})

@app.route('/set_target', methods=['POST'])
def set_target():
    try:
        ent=run_async(set_target_async(request.form['phone'], request.form['target']))
        title=getattr(ent,'title', getattr(ent,'username','Hedef'))
        return jsonify({'status':'success','message':f'Hedef: {title}'})
    except Exception as e:
        return jsonify({'status':'error','message':str(e)})

@app.route('/add_users', methods=['POST'])
def add_users():
    try:
        phone=request.form['phone']
        entity=target_entities[phone]
        txt=request.form.get('usernames','')
        file=request.files.get('userfile')
        users=[]
        if file and file.filename:
            content=file.read().decode('utf-8')
            if file.filename.endswith('.csv'):
                for row in csv.reader(io.StringIO(content)):
                    if row: users.append(row[0])
            else:
                users=[x for x in content.splitlines() if x.strip()]
        else:
            users=[x for x in txt.splitlines() if x.strip()]
        success,failed=run_async(add_users_async(phone, entity, users))
        return jsonify({'status':'done','report':{'total':len(users),'success_count':len(success),'failed_count':len(failed),'failed_list':failed}})
    except Exception as e:
        return jsonify({'status':'error','message':str(e)})

if __name__=='__main__':
    app.run(host='0.0.0.0', port=5550, debug=True)
