from flask import Flask, request, redirect, render_template_string, session
import hashlib

app = Flask(__name__)
app.secret_key = 'supersecretkey'   # değiştirebilirsin

USERNAME = "admin"
PASSWORD_HASH = hashlib.sha256("Bp2020!!".encode()).hexdigest()

def login_required():
    if not session.get('logged_in'):
        return redirect('/login')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        u = request.form['username']
        p = request.form['password']
        if u == USERNAME and hashlib.sha256(p.encode()).hexdigest() == PASSWORD_HASH:
            session['logged_in'] = True
            return redirect('/')
        else:
            return render_template_string(LOGIN_PAGE, error="Hatalı kullanıcı adı veya şifre")
    return render_template_string(LOGIN_PAGE)

@app.route('/')
def home():
    if not session.get('logged_in'):
        return redirect('/login')
    return render_template_string(DASHBOARD_PAGE)

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect('/login')

LOGIN_PAGE = """
<!DOCTYPE html>
<html>
<head><title>Telegram Panel Giriş</title><style>
body {font-family: sans-serif; background: #1e1e2f; display: flex; justify-content: center; align-items: center; height: 100vh;}
.login-box {background: #2d2d3a; padding: 2rem; border-radius: 12px; box-shadow: 0 0 15px rgba(0,0,0,0.3); width: 300px;}
input {width: 100%; padding: 10px; margin: 8px 0; border-radius: 8px; border: none;}
button {background: #5865f2; color: white; border: none; padding: 10px; width: 100%; border-radius: 8px;}
.error {color: #ff6b6b;}
</style></head>
<body>
<div class="login-box">
<h2>Giriş</h2>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
<form method="post">
<input type="text" name="username" placeholder="Kullanıcı Adı" required>
<input type="password" name="password" placeholder="Şifre" required>
<button type="submit">Giriş</button>
</form>
</div>
</body>
</html>
"""

DASHBOARD_PAGE = """
<!DOCTYPE html>
<html>
<head>
<title>Ana Panel</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #0f0f1a; display: flex; }
.sidebar { width: 280px; background: #1e1e2e; height: 100vh; padding: 20px; color: white; position: fixed; }
.sidebar h2 { margin-bottom: 30px; font-size: 1.5rem; border-bottom: 2px solid #5865f2; display: inline-block; }
.sidebar ul { list-style: none; margin-top: 20px; }
.sidebar li { margin: 20px 0; }
.sidebar a { color: #cdd9ff; text-decoration: none; font-size: 1.1rem; display: block; padding: 10px; border-radius: 8px; transition: 0.2s; }
.sidebar a:hover { background: #5865f2; color: white; }
.content { margin-left: 280px; padding: 20px; width: 100%; color: white; }
iframe { width: 100%; height: 90vh; border: none; border-radius: 16px; background: #1e1e2e; }
.logout-btn { margin-top: 50px; background: #e03a3a; color: white; border: none; padding: 10px; border-radius: 8px; cursor: pointer; width: 100%; }
</style>
</head>
<body>
<div class="sidebar">
<h2>📡 Telegram Araçları</h2>
<ul>
<li><a href="#" onclick="loadPanel('/phone-query/')">🔍 Telefon Sorgula</a></li>
<li><a href="#" onclick="loadPanel('/add-to-group/')">👥 Gruba Ekle</a></li>
<li><a href="#" onclick="loadPanel('/message-sender/')">✉️ Mesaj Gönder</a></li>
<li><a href="#" onclick="loadPanel('/scraper/')">🕵️ Üye Kazı</a></li>
</ul>
<button class="logout-btn" onclick="location.href='/logout'">🚪 Çıkış</button>
</div>
<div class="content">
<iframe id="mainFrame" src="/phone-query/"></iframe>
</div>
<script>
function loadPanel(url) {
    let baseUrl = '';
    if (url === '/phone-query/') baseUrl = 'http://localhost:5770/';
    else if (url === '/add-to-group/') baseUrl = 'http://localhost:5550/';
    else if (url === '/message-sender/') baseUrl = 'http://localhost:5330/';
    else if (url === '/scraper/') baseUrl = 'http://localhost:5003/';
    document.getElementById('mainFrame').src = baseUrl;
}
</script>
</body>
</html>
"""

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)