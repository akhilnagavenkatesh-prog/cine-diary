import os
import re
import secrets
import requests
import cloudinary
import cloudinary.uploader
from flask import current_app
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def init_cloudinary(app):
    cloud_name = app.config.get("CLOUDINARY_CLOUD_NAME", "").strip()
    api_key = app.config.get("CLOUDINARY_API_KEY", "").strip()
    api_secret = app.config.get("CLOUDINARY_API_SECRET", "").strip()
    if cloud_name and api_key and api_secret:
        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True,
        )


def is_cloudinary_configured() -> bool:
    return bool(
        current_app.config.get("CLOUDINARY_CLOUD_NAME", "").strip()
        and current_app.config.get("CLOUDINARY_API_KEY", "").strip()
        and current_app.config.get("CLOUDINARY_API_SECRET", "").strip()
    )


def validate_image_file(file_storage):
    if not file_storage or not file_storage.filename:
        raise ValueError("No file selected.")
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Only JPG, JPEG, PNG, and WebP images are allowed.")


def upload_image_to_cloudinary(file_storage, folder: str):
    validate_image_file(file_storage)

    # Use Cloudinary when configured (required for Render persistence)
    if is_cloudinary_configured():
        result = cloudinary.uploader.upload(
            file_storage,
            folder=f"cine_diary/{folder}",
            resource_type="image",
            allowed_formats=list(ALLOWED_EXTENSIONS),
        )
        return result["secure_url"], result["public_id"]

    # Local disk fallback when Cloudinary keys are left blank
    upload_dir = os.path.join(current_app.static_folder, "uploads", folder)
    os.makedirs(upload_dir, exist_ok=True)
    safe_name = secure_filename(file_storage.filename)
    unique_name = f"{secrets.token_hex(8)}_{safe_name}"
    file_path = os.path.join(upload_dir, unique_name)
    file_storage.save(file_path)
    return f"/static/uploads/{folder}/{unique_name}", f"local:{folder}/{unique_name}"


def delete_cloudinary_image(public_id: str):
    if not public_id:
        return
    if public_id.startswith("local:"):
        rel_path = public_id.split("local:", 1)[1]
        local_path = os.path.join(current_app.static_folder, "uploads", rel_path)
        if os.path.exists(local_path):
            os.remove(local_path)
        return
    if is_cloudinary_configured():
        try:
            cloudinary.uploader.destroy(public_id, resource_type="image")
        except Exception as e:
            current_app.logger.warning(f"Cloudinary cleanup warning: {e}")


# -------------------- INDIAN MOBILE & TELEGRAM OTP --------------------


def validate_mobile(mobile: str) -> str:
    cleaned = re.sub(r"\D", "", mobile or "")
    if cleaned.startswith("91") and len(cleaned) == 12:
        cleaned = cleaned[2:]
    if not re.fullmatch(r"[6-9]\d{9}", cleaned):
        raise ValueError("Enter a valid 10-digit Indian mobile number starting with 6-9.")
    return cleaned


def generate_otp() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def send_sms_otp(mobile: str, otp: str, purpose: str) -> dict:
    bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = current_app.config.get("TELEGRAM_CHAT_ID", "").strip()

    if not (bot_token and chat_id):
        current_app.logger.warning(f"[DEV OTP] OTP for {mobile} ({purpose}): {otp}")
        return {
            "delivered": True,
            "mode": "dev_console",
            "message": "Telegram keys missing. OTP printed in logs.",
        }

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    resp = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": f"🎬 Cine Diary OTP ({purpose})\nMobile: {mobile}\nCode: {otp}\nValid for 5 minutes.",
        },
        timeout=10,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Telegram OTP Error: {resp.text}")

    return {
        "delivered": True,
        "mode": "sms_gateway",
        "message": "OTP sent to your Telegram app!",
    }


# -------------------- OPTIONAL TMDB METADATA --------------------


def search_tmdb_movies(query: str):
    api_key = current_app.config.get("TMDB_API_KEY", "").strip()
    if not api_key:
        return {"configured": False, "results": []}

    resp = requests.get(
        "https://api.themoviedb.org/3/search/movie",
        params={"api_key": api_key, "query": query, "include_adult": False},
        timeout=8,
    )
    resp.raise_for_status()
    results = []
    for item in resp.json().get("results", [])[:8]:
        poster = (
            f"https://image.tmdb.org/t/p/w500{item['poster_path']}"
            if item.get("poster_path")
            else ""
        )
        results.append(
            {
                "tmdb_id": item["id"],
                "title": item.get("title", ""),
                "release_year": (item.get("release_date") or "")[:4],
                "poster_url": poster,
                "storyline": item.get("overview", ""),
            }
        )
    return {"configured": True, "results": results}


def fetch_tmdb_movie_details(tmdb_id: int):
    api_key = current_app.config.get("TMDB_API_KEY", "").strip()
    if not api_key:
        return {}

    resp = requests.get(
        f"https://api.themoviedb.org/3/movie/{tmdb_id}",
        params={"api_key": api_key, "append_to_response": "credits"},
        timeout=8,
    )
    resp.raise_for_status()
    data = resp.json()

    genres = ", ".join(g["name"] for g in data.get("genres", []))
    crew = data.get("credits", {}).get("crew", [])
    directors = [c["name"] for c in crew if c.get("job") == "Director"]
    cast = [c["name"] for c in data.get("credits", {}).get("cast", [])[:5]]
    poster = (
        f"https://image.tmdb.org/t/p/w500{data['poster_path']}"
        if data.get("poster_path")
        else ""
    )

    return {
        "tmdb_id": data.get("id"),
        "title": data.get("title", ""),
        "release_year": (data.get("release_date") or "")[:4],
        "genre": genres,
        "director": ", ".join(directors),
        "cast_members": ", ".join(cast),
        "storyline": data.get("overview", ""),
        "poster_url": poster,
    }