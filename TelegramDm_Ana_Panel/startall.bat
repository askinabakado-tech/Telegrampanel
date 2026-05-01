@echo off
title Telegram Panelleri Başlatıcı
echo Telegram panelleri başlatılıyor...

cd /d C:\Users\Administrator\Desktop\TelegramDm_Ana_Panel

:: Auth paneli (port 5000)
start "Auth Paneli" cmd /c "cd auth-panel && python app.py"

:: Telefon sorgulama (port 5770)
start "Telefon Sorgulama" cmd /c "cd panel-phone-query && python app.py"

:: Gruba ekleme (port 5550)
start "Gruba Ekleme" cmd /c "cd panel-add-to-group && python app.py"

:: Mesaj gönderme (port 5330)
start "Mesaj Gönderme" cmd /c "cd panel-message-sender && python app.py"

:: Üye kazıma (yeni basit panel, port 5003)

start "Uye Kazima" cmd /c "cd panel-member-scraper && python app.py"


echo.
echo Tüm paneller başlatıldı.
echo Ana panele erişmek: http://localhost:5000
echo.
pause