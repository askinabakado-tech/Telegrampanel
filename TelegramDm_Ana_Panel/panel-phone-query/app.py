import asyncio
import csv
import io
import json
import os
import re
import base64
import uuid
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime

from fastapi import FastAPI, Request, Form, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv
from telethon import TelegramClient, errors
from telethon.tl import types

# main.py'deki fonksiyonları içe aktar
import sys
sys.path.insert(0, str(Path(__file__).parent))
from main import get_names, get_user_by_username, get_human_readable_user_status

load_dotenv()

app = FastAPI(title="Telegram Hesap Doğrulayıcı - Web Girişli")
templates = Jinja2Templates(directory="templates")

# Session klasörünü oluştur
SESSION_DIR = Path("sessions")
SESSION_DIR.mkdir(exist_ok=True)

# Geçici oturumlar (session_id -> TelegramClient)
sessions: Dict[str, TelegramClient] = {}
# Geçici fotoğraflar
temp_photos: List[str] = []
# Son sorgu sonuçları (session_id -> results)
last_results: Dict[str, Dict] = {}

# Yardımcı fonksiyonlar
def parse_uploaded_file(file_content: bytes, file_extension: str) -> List[str]:
    text = file_content.decode("utf-8-sig")
    lines = []
    if file_extension == ".csv":
        reader = csv.reader(io.StringIO(text))
        for i, row in enumerate(reader):
            if not row or not row[0].strip():
                continue
            if i == 0 and row[0].lower() in ["phone", "username", "telefon", "kullanici"]:
                continue
            lines.append(row[0].strip())
    else:
        for line in text.splitlines():
            line = line.strip()
            if line:
                lines.append(line)
    return lines

def generate_csv_report(results: Dict[str, Any]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Sorgu", "ID", "Kullanıcı Adı", "İsim", "Soyisim", "Telefon", "Son Görülme", "Doğrulandı", "Premium", "Bot", "Hata"])
    for query, info in results.items():
        if "error" in info:
            writer.writerow([query, "", "", "", "", "", "", "", "", "", info["error"]])
        else:
            writer.writerow([
                query,
                info.get("id", ""),
                info.get("username", ""),
                info.get("first_name", ""),
                info.get("last_name", ""),
                info.get("phone", ""),
                info.get("user_was_online", ""),
                info.get("verified", False),
                info.get("premium", False),
                info.get("bot", False),
                ""
            ])
    return output.getvalue()

@app.on_event("shutdown")
async def shutdown():
    for client in sessions.values():
        await client.disconnect()
    # Geçici session dosyalarını temizle
    for session_file in SESSION_DIR.glob("*.session"):
        try:
            session_file.unlink()
        except:
            pass
    for photo in temp_photos:
        Path(photo).unlink(missing_ok=True)

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/init_login")
async def init_login(
    api_id: int = Form(...),
    api_hash: str = Form(...),
    phone_number: str = Form(...)
):
    """İlk adım: kullanıcı bilgilerini al, kod gönder."""
    session_id = str(uuid.uuid4())
    # Her giriş için ayrı session dosyası (eski bozuk dosyaları etkilemez)
    session_path = SESSION_DIR / f"{session_id}.session"
    client = TelegramClient(str(session_path), api_id, api_hash)
    await client.connect()
    try:
        await client.send_code_request(phone_number)
        sessions[session_id] = client
        # Session dosyasını daha sonra silmek için session_id'yi client'a ekleyelim (isteğe bağlı)
        client._session_id = session_id
        return JSONResponse({"session_id": session_id, "status": "code_sent"})
    except Exception as e:
        await client.disconnect()
        raise HTTPException(status_code=400, detail=f"Kod gönderilemedi: {str(e)}")

@app.post("/verify_login")
async def verify_login(
    session_id: str = Form(...),
    code: str = Form(...),
    password: Optional[str] = Form(None)
):
    """İkinci adım: kodu doğrula, eğer 2FA varsa şifre iste."""
    if session_id not in sessions:
        raise HTTPException(status_code=400, detail="Oturum bulunamadı.")
    client = sessions[session_id]
    try:
        await client.sign_in(code=code)
        return JSONResponse({"status": "success"})
    except errors.SessionPasswordNeededError:
        return JSONResponse({"status": "password_needed"})
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Giriş başarısız: {str(e)}")

@app.post("/verify_password")
async def verify_password(
    session_id: str = Form(...),
    password: str = Form(...)
):
    """2FA şifresini doğrula."""
    if session_id not in sessions:
        raise HTTPException(status_code=400, detail="Oturum bulunamadı.")
    client = sessions[session_id]
    try:
        await client.sign_in(password=password)
        return JSONResponse({"status": "success"})
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Şifre hatalı: {str(e)}")

@app.get("/check_page", response_class=HTMLResponse)
async def check_page(request: Request):
    """Sorgulama sayfası (giriş yapıldıktan sonra)."""
    return templates.TemplateResponse("check.html", {"request": request})

@app.post("/check")
async def check_accounts(
    session_id: str = Form(...),
    phone_numbers_text: Optional[str] = Form(None),
    usernames_text: Optional[str] = Form(None),
    phone_file: Optional[UploadFile] = File(None),
    username_file: Optional[UploadFile] = File(None),
    download_photos: bool = Form(False),
):
    if session_id not in sessions:
        raise HTTPException(status_code=401, detail="Oturum geçersiz, lütfen tekrar giriş yapın.")
    
    client = sessions[session_id]
    if not client.is_connected():
        await client.connect()
    
    queries = []
    if phone_numbers_text:
        phones = [re.sub(r"\s+", "", p) for p in phone_numbers_text.split(",") if p.strip()]
        queries.extend([("phone", p) for p in phones])
    if usernames_text:
        users = [u.strip().lstrip("@") for u in usernames_text.split(",") if u.strip()]
        queries.extend([("username", u) for u in users])
    if phone_file:
        ext = Path(phone_file.filename).suffix.lower()
        content = await phone_file.read()
        phones_from_file = parse_uploaded_file(content, ext)
        queries.extend([("phone", p) for p in phones_from_file])
    if username_file:
        ext = Path(username_file.filename).suffix.lower()
        content = await username_file.read()
        users_from_file = parse_uploaded_file(content, ext)
        queries.extend([("username", u) for u in users_from_file])

    if not queries:
        raise HTTPException(status_code=400, detail="Sorgu girilmedi.")

    results = {}
    total = len(queries)
    found = 0
    not_found = 0
    errors_count = 0

    for qtype, query in queries:
        try:
            if qtype == "phone":
                user_info = await get_names(client, query, download_photos)
            else:
                user_info = await get_user_by_username(client, query, download_photos)
            
            if "error" in user_info:
                if "not on Telegram" in user_info["error"] or "does not exist" in user_info["error"]:
                    not_found += 1
                else:
                    errors_count += 1
            else:
                found += 1

            if download_photos and "id" in user_info and "error" not in user_info:
                photo_path = None
                if qtype == "phone":
                    possible = Path(f"{user_info['id']}_{query}_photo.jpeg")
                    if possible.exists():
                        photo_path = possible
                else:
                    possible = Path(f"{user_info['id']}_{query}_photo.jpeg")
                    if possible.exists():
                        photo_path = possible
                if photo_path:
                    with open(photo_path, "rb") as f:
                        b64 = base64.b64encode(f.read()).decode("utf-8")
                        user_info["photo_base64"] = f"data:image/jpeg;base64,{b64}"
                    temp_photos.append(str(photo_path))

            display_key = query if qtype == "phone" else f"@{query}"
            results[display_key] = user_info
        except Exception as e:
            results[query if qtype == "phone" else f"@{query}"] = {"error": str(e)}
            errors_count += 1

    stats = {
        "total": total,
        "found": found,
        "not_found": not_found,
        "errors": errors_count,
        "success_rate": round((found / total) * 100, 2) if total > 0 else 0
    }
    
    last_results[session_id] = {"results": results, "stats": stats, "timestamp": datetime.now().isoformat()}
    return JSONResponse(content={"stats": stats, "results": results})

@app.get("/download/csv")
async def download_csv(session_id: str):
    if session_id not in last_results:
        raise HTTPException(status_code=404, detail="Önce sorgu yapmalısınız.")
    csv_content = generate_csv_report(last_results[session_id]["results"])
    return StreamingResponse(
        io.BytesIO(csv_content.encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=telegram_results.csv"}
    )

@app.get("/download/json")
async def download_json(session_id: str):
    if session_id not in last_results:
        raise HTTPException(status_code=404, detail="Önce sorgu yapmalısınız.")
    return JSONResponse(content=last_results[session_id]["results"])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5770)