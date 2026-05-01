#!/usr/bin/env python3
"""
Telethon Service for Telegram Member Scraper
Handles: login flow (send code / verify code), get members, logout
Communicates via JSON over stdin/stdout (called from Node.js child_process)
"""

import sys
import json
import asyncio
import os
import base64
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.channels import GetParticipantsRequest
from telethon.tl.types import (
    ChannelParticipantsSearch,
    User,
    ChannelParticipantsBanned,
    ChannelParticipantsKicked,
)
from telethon.errors import (
    SessionPasswordNeededError,
    PhoneCodeInvalidError,
    PhoneCodeExpiredError,
    FloodWaitError,
    PhoneNumberInvalidError,
)


if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Telegram API credentials from environment
API_ID_STR = os.environ.get("TELEGRAM_API_ID", "")
API_HASH = os.environ.get("TELEGRAM_API_HASH", "")

if not API_ID_STR or not API_HASH:
    print(json.dumps({"success": False, "error": "TELEGRAM_API_ID ve TELEGRAM_API_HASH ortam değişkenleri ayarlanmamış. Lütfen my.telegram.org adresinden alın.", "code": "NO_API_CREDENTIALS"}), flush=True)
    sys.exit(1)

try:
    API_ID = int(API_ID_STR)
except ValueError:
    print(json.dumps({"success": False, "error": "TELEGRAM_API_ID geçerli bir sayı değil.", "code": "INVALID_API_ID"}), flush=True)
    sys.exit(1)


def output(data: dict):
    """Write JSON response to stdout"""
    print(json.dumps(data, ensure_ascii=False), flush=True)


def error(msg: str, code: str = "ERROR"):
    output({"success": False, "error": msg, "code": code})


async def send_code(phone: str, session_str: str = ""):
    """Send verification code to phone number"""
    try:
        client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
        await client.connect()

        result = await client.send_code_request(phone)
        session_data = client.session.save()

        await client.disconnect()

        output({
            "success": True,
            "phone_code_hash": result.phone_code_hash,
            "session": session_data,
        })
    except PhoneNumberInvalidError:
        error("Geçersiz telefon numarası. Lütfen ülke kodu ile girin (örn: +905551234567)", "PHONE_INVALID")
    except FloodWaitError as e:
        error(f"Çok fazla deneme. {e.seconds} saniye bekleyin.", "FLOOD_WAIT")
    except Exception as e:
        error(f"Kod gönderilemedi: {str(e)}", "SEND_CODE_ERROR")


async def verify_code(phone: str, code: str, phone_code_hash: str, session_str: str, password: str = ""):
    """Verify the SMS code and complete login"""
    try:
        client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
        await client.connect()

        try:
            await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
        except SessionPasswordNeededError:
            if not password:
                await client.disconnect()
                output({"success": False, "need_password": True, "error": "İki adımlı doğrulama şifresi gerekli"})
                return
            await client.sign_in(password=password)
        except PhoneCodeInvalidError:
            await client.disconnect()
            error("Hatalı doğrulama kodu. Lütfen tekrar deneyin.", "CODE_INVALID")
            return
        except PhoneCodeExpiredError:
            await client.disconnect()
            error("Doğrulama kodunun süresi doldu. Yeni kod isteyin.", "CODE_EXPIRED")
            return

        me = await client.get_me()
        session_data = client.session.save()
        await client.disconnect()

        output({
            "success": True,
            "session": session_data,
            "user": {
                "id": me.id,
                "first_name": me.first_name or "",
                "last_name": me.last_name or "",
                "username": me.username or "",
                "phone": me.phone or phone,
            }
        })
    except FloodWaitError as e:
        error(f"Çok fazla deneme. {e.seconds} saniye bekleyin.", "FLOOD_WAIT")
    except Exception as e:
        error(f"Giriş başarısız: {str(e)}", "VERIFY_ERROR")


async def get_members(session_str: str, chat_id: str):
    """Fetch all members from a group or channel"""
    try:
        client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
        await client.connect()

        if not await client.is_user_authorized():
            await client.disconnect()
            error("Oturum geçersiz. Lütfen tekrar giriş yapın.", "SESSION_INVALID")
            return

        # Resolve the entity (group/channel)
        try:
            entity = await client.get_entity(chat_id)
        except Exception as e:
            await client.disconnect()
            error(f"Grup/kanal bulunamadı: {str(e)}", "ENTITY_NOT_FOUND")
            return

        chat_title = getattr(entity, 'title', None) or getattr(entity, 'first_name', chat_id)

        members = []
        offset = 0
        limit = 200

        while True:
            try:
                participants = await client(GetParticipantsRequest(
                    channel=entity,
                    filter=ChannelParticipantsSearch(''),
                    offset=offset,
                    limit=limit,
                    hash=0
                ))

                if not participants.users:
                    break

                for user in participants.users:
                    if isinstance(user, User):
                        members.append({
                            "id": user.id,
                            "username": user.username or None,
                            "first_name": user.first_name or "",
                            "last_name": user.last_name or "",
                            "is_bot": bool(user.bot),
                            "is_premium": bool(getattr(user, 'premium', False)),
                            "is_deleted": bool(user.deleted),
                            "phone": user.phone or None,
                        })

                offset += len(participants.users)

                if len(participants.users) < limit:
                    break

                # Small delay to avoid flood limits
                await asyncio.sleep(0.5)

            except FloodWaitError as e:
                await asyncio.sleep(e.seconds + 1)
                continue
            except Exception as e:
                break

        await client.disconnect()

        output({
            "success": True,
            "chat_title": chat_title,
            "chat_id": str(entity.id),
            "total": len(members),
            "members": members,
        })

    except Exception as e:
        error(f"Üyeler çekilemedi: {str(e)}", "GET_MEMBERS_ERROR")


async def check_session(session_str: str):
    """Check if a session is still valid"""
    try:
        client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
        await client.connect()

        authorized = await client.is_user_authorized()
        if authorized:
            me = await client.get_me()
            await client.disconnect()
            output({
                "success": True,
                "authorized": True,
                "user": {
                    "id": me.id,
                    "first_name": me.first_name or "",
                    "last_name": me.last_name or "",
                    "username": me.username or "",
                    "phone": me.phone or "",
                }
            })
        else:
            await client.disconnect()
            output({"success": True, "authorized": False})

    except Exception as e:
        output({"success": True, "authorized": False, "error": str(e)})


async def logout(session_str: str):
    """Log out from Telegram"""
    try:
        client = TelegramClient(StringSession(session_str), API_ID, API_HASH)
        await client.connect()
        await client.log_out()
        await client.disconnect()
        output({"success": True})
    except Exception as e:
        # Even if logout fails, we consider it done
        output({"success": True, "warning": str(e)})


def main():
    if len(sys.argv) < 2:
        error("Komut belirtilmedi", "NO_COMMAND")
        return

    command = sys.argv[1]

    try:
        if len(sys.argv) > 2:
            payload = json.loads(sys.argv[2])
        else:
            payload = {}
    except json.JSONDecodeError as e:
        error(f"Geçersiz JSON payload: {str(e)}", "JSON_ERROR")
        return

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        if command == "send_code":
            loop.run_until_complete(send_code(
                phone=payload.get("phone", ""),
                session_str=payload.get("session", "")
            ))
        elif command == "verify_code":
            loop.run_until_complete(verify_code(
                phone=payload.get("phone", ""),
                code=payload.get("code", ""),
                phone_code_hash=payload.get("phone_code_hash", ""),
                session_str=payload.get("session", ""),
                password=payload.get("password", "")
            ))
        elif command == "get_members":
            loop.run_until_complete(get_members(
                session_str=payload.get("session", ""),
                chat_id=payload.get("chat_id", "")
            ))
        elif command == "check_session":
            loop.run_until_complete(check_session(
                session_str=payload.get("session", "")
            ))
        elif command == "logout":
            loop.run_until_complete(logout(
                session_str=payload.get("session", "")
            ))
        else:
            error(f"Bilinmeyen komut: {command}", "UNKNOWN_COMMAND")
    finally:
        loop.close()


if __name__ == "__main__":
    main()
