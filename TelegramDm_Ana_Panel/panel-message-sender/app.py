# app.py
# FULL PANEL - Telegram Session + Liste Upload + Kampanya + DM + Rapor

import os
import asyncio
import time
from datetime import datetime, timedelta

from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from werkzeug.utils import secure_filename

from wtforms import (
    StringField,
    IntegerField,
    TextAreaField,
    FileField,
    SelectField
)
from wtforms.validators import DataRequired

from telethon import TelegramClient, errors
from telethon.sessions import StringSession

# ======================================================
# CONFIG
# ======================================================

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///telegram_panel.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["MEDIA_FOLDER"] = "media"

os.makedirs("uploads", exist_ok=True)
os.makedirs("media", exist_ok=True)

db = SQLAlchemy(app)

# ======================================================
# MODELS
# ======================================================

class TelegramSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100))
    api_id = db.Column(db.Integer)
    api_hash = db.Column(db.String(200))
    phone = db.Column(db.String(50))

    login_session = db.Column(db.Text, nullable=True)
    session_string = db.Column(db.Text, nullable=True)

    phone_code_hash = db.Column(db.String(255), nullable=True)
    phone_code_expiry = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def is_active(self):
        return self.session_string is not None


class ContactList(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100))
    file_path = db.Column(db.String(300))
    total = db.Column(db.Integer, default=0)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Campaign(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100))

    session_id = db.Column(db.Integer)
    list_id = db.Column(db.Integer)

    message_text = db.Column(db.Text)
    media_file = db.Column(db.String(300), nullable=True)

    status = db.Column(db.String(30), default="pending")

    sent_count = db.Column(db.Integer, default=0)
    failed_count = db.Column(db.Integer, default=0)

    start_time = db.Column(db.DateTime, nullable=True)
    end_time = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class MessageLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    campaign_id = db.Column(db.Integer)
    username = db.Column(db.String(100))

    status = db.Column(db.String(30))
    error = db.Column(db.String(500), nullable=True)

    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


# ======================================================
# FORMS
# ======================================================

class SessionForm(FlaskForm):
    name = StringField("Oturum Adı", validators=[DataRequired()])
    api_id = IntegerField("API ID", validators=[DataRequired()])
    api_hash = StringField("API HASH", validators=[DataRequired()])
    phone = StringField("Telefon", validators=[DataRequired()])


class UploadListForm(FlaskForm):
    name = StringField("Liste Adı", validators=[DataRequired()])
    file = FileField("TXT Dosyası", validators=[DataRequired()])


class CampaignForm(FlaskForm):
    name = StringField("Kampanya Adı", validators=[DataRequired()])
    session_id = SelectField("Telegram Hesabı", coerce=int)
    list_id = SelectField("Liste", coerce=int)
    message_text = TextAreaField("Mesaj", validators=[DataRequired()])
    media = FileField("Medya")


# ======================================================
# HELPERS
# ======================================================

def load_usernames(path):
    arr = []

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()

            if line:
                if line.startswith("@"):
                    line = line[1:]

                arr.append(line)

    return arr


async def send_dm(session_obj, username, text, media=None):

    client = TelegramClient(
        StringSession(session_obj.session_string),
        session_obj.api_id,
        session_obj.api_hash
    )

    try:
        await client.connect()

        entity = await client.get_entity(username)

        if media and os.path.exists(media):
            await client.send_file(
                entity,
                media,
                caption=text,
                parse_mode='html'
            )
        else:
            await client.send_message(
                entity,
                text,
                parse_mode='html'
            )

        await client.disconnect()
        return True, None

    except Exception as e:
        try:
            await client.disconnect()
        except:
            pass

        return False, str(e)


def run_campaign(campaign_id):

    with app.app_context():

        camp = db.session.get(Campaign, campaign_id)

        if not camp:
            return

        camp.status = "running"
        camp.start_time = datetime.utcnow()
        db.session.commit()

        session_obj = db.session.get(TelegramSession, camp.session_id)
        lst = db.session.get(ContactList, camp.list_id)

        users = load_usernames(lst.file_path)

        for user in users:

            media_path = None

            if camp.media_file:
                media_path = os.path.join(
                    app.config["MEDIA_FOLDER"],
                    camp.media_file
                )

            ok, err = asyncio.run(
                send_dm(session_obj, user, camp.message_text, media_path)
            )

            log = MessageLog(
                campaign_id=camp.id,
                username=user,
                status="sent" if ok else "failed",
                error=err
            )

            db.session.add(log)

            if ok:
                camp.sent_count += 1
            else:
                camp.failed_count += 1

            db.session.commit()

            time.sleep(10)

        camp.status = "completed"
        camp.end_time = datetime.utcnow()
        db.session.commit()


# ======================================================
# ROUTES
# ======================================================

@app.route("/")
def index():

    sessions = TelegramSession.query.all()
    lists = ContactList.query.all()
    campaigns = Campaign.query.order_by(Campaign.id.desc()).all()

    return render_template(
        "index.html",
        sessions=sessions,
        lists=lists,
        campaigns=campaigns
    )


# ======================================================
# SESSION ADD
# ======================================================

@app.route("/session/add", methods=["GET", "POST"])
def add_session():

    form = SessionForm()

    if form.validate_on_submit():

        row = TelegramSession(
            name=form.name.data,
            api_id=form.api_id.data,
            api_hash=form.api_hash.data,
            phone=form.phone.data
        )

        db.session.add(row)
        db.session.commit()

        return redirect(
            url_for("activate_session", session_id=row.id)
        )

    return render_template("session_form.html", form=form)


# ======================================================
# SESSION ACTIVATE
# ======================================================

@app.route("/session/activate/<int:session_id>", methods=["GET", "POST"])
def activate_session(session_id):

    row = db.session.get(TelegramSession, session_id)

    if not row:
        return redirect("/")

    if request.method == "POST":

        code = request.form.get("code")

        async def verify():

            client = TelegramClient(
                StringSession(row.login_session),
                row.api_id,
                row.api_hash
            )

            await client.connect()

            await client.sign_in(
                phone=row.phone,
                code=code,
                phone_code_hash=row.phone_code_hash
            )

            final = client.session.save()

            await client.disconnect()

            return final

        try:
            final = asyncio.run(verify())

            row.session_string = final
            row.login_session = None
            row.phone_code_hash = None

            db.session.commit()

            flash("Telegram bağlandı.", "success")
            return redirect("/")

        except Exception as e:
            flash(str(e), "danger")

    else:

        async def send_code():

            client = TelegramClient(
                StringSession(),
                row.api_id,
                row.api_hash
            )

            await client.connect()

            result = await client.send_code_request(row.phone)

            sess = client.session.save()

            await client.disconnect()

            return result.phone_code_hash, sess

        try:
            code_hash, sess = asyncio.run(send_code())

            row.phone_code_hash = code_hash
            row.login_session = sess
            row.phone_code_expiry = datetime.utcnow() + timedelta(minutes=5)

            db.session.commit()

        except Exception as e:
            flash(str(e), "danger")

    return render_template("activate_session.html", session=row)

@app.route("/session/delete/<int:session_id>")
def delete_session(session_id):

    row = db.session.get(TelegramSession, session_id)

    if not row:
        flash("Oturum bulunamadı.", "danger")
        return redirect("/")

    Campaign.query.filter_by(session_id=session_id).delete()

    db.session.delete(row)
    db.session.commit()

    flash("Oturum ve bağlı kampanyalar silindi.", "success")
    return redirect("/")

# ======================================================
# LIST UPLOAD
# ======================================================

@app.route("/list/upload", methods=["GET", "POST"])
def upload_list():

    form = UploadListForm()

    if form.validate_on_submit():

        file = form.file.data

        filename = secure_filename(file.filename)
        path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            filename
        )

        file.save(path)

        total = 0

        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    total += 1

        row = ContactList(
            name=form.name.data,
            file_path=path,
            total=total
        )

        db.session.add(row)
        db.session.commit()

        flash("Liste yüklendi.", "success")
        return redirect("/")

    return render_template("upload_list.html", form=form)


@app.route("/list/delete/<int:list_id>")
def delete_list(list_id):

    row = db.session.get(ContactList, list_id)

    if row:
        if os.path.exists(row.file_path):
            os.remove(row.file_path)

        db.session.delete(row)
        db.session.commit()

    return redirect("/")


# ======================================================
# NEW CAMPAIGN
# ======================================================

@app.route("/campaign/new", methods=["GET", "POST"])
def new_campaign():

    form = CampaignForm()

    sessions = TelegramSession.query.filter(
        TelegramSession.session_string != None
    ).all()

    lists = ContactList.query.all()

    form.session_id.choices = [
        (x.id, x.name) for x in sessions
    ]

    form.list_id.choices = [
        (x.id, x.name) for x in lists
    ]

    if form.validate_on_submit():

        media_name = None

        if form.media.data:
            media = form.media.data
            media_name = secure_filename(media.filename)

            media.save(
                os.path.join(
                    app.config["MEDIA_FOLDER"],
                    media_name
                )
            )

        row = Campaign(
            name=form.name.data,
            session_id=form.session_id.data,
            list_id=form.list_id.data,
            message_text=form.message_text.data,
            media_file=media_name
        )

        db.session.add(row)
        db.session.commit()

        run_campaign(row.id)

        flash("Kampanya başlatıldı.", "success")
        return redirect("/")

    return render_template(
        "campaign_form.html",
        form=form
    )


# ======================================================
# REPORT
# ======================================================

@app.route("/campaign/report/<int:campaign_id>")
def campaign_report(campaign_id):

    camp = db.session.get(Campaign, campaign_id)

    logs = MessageLog.query.filter_by(
        campaign_id=campaign_id
    ).all()

    return render_template(
        "report.html",
        campaign=camp,
        logs=logs
    )


# ======================================================
# MAIN
# ======================================================

if __name__ == "__main__":

    with app.app_context():
        db.create_all()

    app.run(
        host="0.0.0.0",
        port=5330,
        debug=True
    )