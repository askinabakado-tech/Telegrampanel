import os
import json
import subprocess
import sys
from flask import Flask, render_template, request, jsonify, session

app = Flask(__name__)
app.secret_key = 'gizli-anahtar-degistir'

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVICE_SCRIPT = os.path.join(BASE_DIR, "telethon_service.py")

def run_service(command, payload=None):
    """telethon_service.py'yi çağır, JSON yanıtını döndür (binary-safe)"""
    args = [sys.executable, SERVICE_SCRIPT, command]
    if payload:
        args.append(json.dumps(payload))

    # Ortam değişkenlerini hazırla: session'daki API bilgilerini kullan
    env = os.environ.copy()
    if session.get('api_id') and session.get('api_hash'):
        env['TELEGRAM_API_ID'] = str(session['api_id'])
        env['TELEGRAM_API_HASH'] = session['api_hash']
    else:
        # Eğer session'da yoksa, kullanıcıya hata döndüreceğiz (frontend'de uyarı)
        return {"success": False, "error": "API bilgileri ayarlanmamış. Lütfen önce API ID ve Hash girin.", "code": "API_MISSING"}

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=False,         # binary mod
            env=env,
            timeout=120
        )
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "İşlem zaman aşımına uğradı."}

    # Binary çıktıyı güvenli decode et
    stdout_str = ""
    if result.stdout:
        try:
            stdout_str = result.stdout.decode('utf-8', errors='replace')
        except:
            stdout_str = str(result.stdout)

    stderr_str = ""
    if result.stderr:
        try:
            stderr_str = result.stderr.decode('utf-8', errors='replace')
        except:
            stderr_str = str(result.stderr)

    if result.returncode != 0:
        return {"success": False, "error": f"Servis hatası (kod {result.returncode}): {stderr_str}"}

    # Son satır JSON'dur
    output_lines = stdout_str.strip().split('\n')
    last_line = output_lines[-1] if output_lines else ""
    try:
        return json.loads(last_line)
    except json.JSONDecodeError:
        return {"success": False, "error": f"JSON çözümlenemedi: {stdout_str[:200]}"}

# ------------------- Rotalar -------------------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/set_api', methods=['POST'])
def set_api():
    api_id = request.json.get('api_id')
    api_hash = request.json.get('api_hash')
    if not api_id or not api_hash:
        return jsonify({"success": False, "error": "API ID ve API Hash gerekli"})
    session['api_id'] = api_id
    session['api_hash'] = api_hash
    return jsonify({"success": True})

@app.route('/api/send_code', methods=['POST'])
def send_code():
    phone = request.json.get('phone')
    if not phone:
        return jsonify({"success": False, "error": "Telefon numarası gerekli"})
    session_str = session.get('temp_session', '')
    result = run_service('send_code', {'phone': phone, 'session': session_str})
    if result.get('success'):
        session['temp_session'] = result.get('session', '')
        session['phone_code_hash'] = result.get('phone_code_hash')
        session['phone'] = phone
        return jsonify({"success": True, "message": "Kod gönderildi"})
    else:
        return jsonify(result)

@app.route('/api/verify_code', methods=['POST'])
def verify_code():
    code = request.json.get('code')
    password = request.json.get('password', '')
    phone = session.get('phone')
    phone_code_hash = session.get('phone_code_hash')
    temp_session = session.get('temp_session', '')
    if not phone or not phone_code_hash:
        return jsonify({"success": False, "error": "Önce kod isteyin"})
    result = run_service('verify_code', {
        'phone': phone,
        'code': code,
        'phone_code_hash': phone_code_hash,
        'session': temp_session,
        'password': password
    })
    if result.get('success'):
        session['session_str'] = result.get('session')
        session.pop('temp_session', None)
        session.pop('phone_code_hash', None)
        return jsonify({"success": True, "user": result.get('user')})
    elif result.get('need_password'):
        return jsonify({"success": False, "need_password": True, "error": "2FA şifresi gerekli"})
    else:
        return jsonify(result)

@app.route('/api/get_members', methods=['POST'])
def get_members():
    chat_id = request.json.get('chat_id')
    if not chat_id:
        return jsonify({"success": False, "error": "Grup/kanal bilgisi gerekli"})
    session_str = session.get('session_str')
    if not session_str:
        return jsonify({"success": False, "error": "Önce giriş yapın"})
    result = run_service('get_members', {'session': session_str, 'chat_id': chat_id})
    return jsonify(result)

@app.route('/api/check_session', methods=['GET'])
def check_session():
    session_str = session.get('session_str')
    if not session_str:
        return jsonify({"authorized": False})
    result = run_service('check_session', {'session': session_str})
    return jsonify(result)

@app.route('/api/logout', methods=['POST'])
def logout():
    session_str = session.get('session_str')
    if session_str:
        run_service('logout', {'session': session_str})
    session.clear()
    return jsonify({"success": True})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5003, debug=True)