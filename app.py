from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from config import Config
from models import db, User, OTPRecord, YearCollection, Movie, WatchEntry
from services import (
    init_cloudinary,
    upload_image_to_cloudinary,
    delete_cloudinary_image,
    validate_mobile,
    generate_otp,
    send_sms_otp,
    search_tmdb_movies,
    fetch_tmdb_movie_details,
)

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
init_cloudinary(app)

login_manager = LoginManager()
login_manager.login_view = "auth_page"
login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


with app.app_context():
    db.create_all()

# -------------------- AUTHENTICATION & OTP --------------------


@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("auth_page"))


@app.route("/auth")
def auth_page():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return render_template("auth.html")


@app.route("/api/otp/send", methods=["POST"])
def api_send_otp():
    data = request.get_json() or {}
    purpose = data.get("purpose", "REGISTER").upper()
    try:
        mobile = validate_mobile(data.get("mobile", ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    existing_user = User.query.filter_by(mobile=mobile).first()
    if purpose == "REGISTER" and existing_user and existing_user.is_verified:
        return jsonify({"ok": False, "error": "Mobile number already registered. Please log in."}), 400
    if purpose == "RESET" and not existing_user:
        return jsonify({"ok": False, "error": "No account found with this mobile number."}), 404

    otp_code = generate_otp()
    OTPRecord.query.filter_by(mobile=mobile, purpose=purpose, verified=False).delete()

    record = OTPRecord(
        mobile=mobile,
        purpose=purpose,
        expires_at=datetime.utcnow() + timedelta(minutes=5),
    )
    record.set_otp(otp_code)
    db.session.add(record)
    db.session.commit()

    try:
        gateway_status = send_sms_otp(mobile, otp_code, purpose)
        return jsonify({
            "ok": True,
            "message": gateway_status["message"],
            "mode": gateway_status["mode"],
            "expires_in": 300,
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/register", methods=["POST"])
def register():
    full_name = (request.form.get("full_name") or "").strip()
    password = request.form.get("password") or ""
    confirm_password = request.form.get("confirm_password") or ""
    otp_input = (request.form.get("otp") or "").strip()

    try:
        mobile = validate_mobile(request.form.get("mobile", ""))
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("auth_page"))

    if len(full_name) < 2:
        flash("Please enter your full name.", "danger")
        return redirect(url_for("auth_page"))
    if len(password) < 6 or password != confirm_password:
        flash("Passwords must match and be at least 6 characters.", "danger")
        return redirect(url_for("auth_page"))

    otp_rec = (
        OTPRecord.query.filter_by(mobile=mobile, purpose="REGISTER", verified=False)
        .order_by(OTPRecord.created_at.desc())
        .first()
    )
    if not otp_rec or not otp_rec.verify_otp(otp_input):
        flash("Invalid or expired 6-digit OTP.", "danger")
        return redirect(url_for("auth_page"))

    otp_rec.verified = True
    user = User.query.filter_by(mobile=mobile).first()
    if not user:
        user = User(full_name=full_name, mobile=mobile, is_verified=True)
        db.session.add(user)
    else:
        user.full_name = full_name
        user.is_verified = True
    user.set_password(password)
    db.session.commit()

    login_user(user, remember=True)
    flash(f"Welcome to Cine Diary, {user.full_name}!", "success")
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["POST"])
def login():
    password = request.form.get("password") or ""
    remember = bool(request.form.get("remember"))
    try:
        mobile = validate_mobile(request.form.get("mobile", ""))
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("auth_page"))

    user = User.query.filter_by(mobile=mobile, is_verified=True).first()
    if not user or not user.check_password(password):
        flash("Invalid mobile number or password.", "danger")
        return redirect(url_for("auth_page"))

    login_user(user, remember=remember)
    return redirect(url_for("dashboard"))


@app.route("/reset-password", methods=["POST"])
def reset_password():
    otp_input = (request.form.get("otp") or "").strip()
    new_password = request.form.get("new_password") or ""
    confirm_password = request.form.get("confirm_password") or ""

    try:
        mobile = validate_mobile(request.form.get("mobile", ""))
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("auth_page"))

    if len(new_password) < 6 or new_password != confirm_password:
        flash("New passwords must match and be at least 6 characters.", "danger")
        return redirect(url_for("auth_page"))

    otp_rec = (
        OTPRecord.query.filter_by(mobile=mobile, purpose="RESET", verified=False)
        .order_by(OTPRecord.created_at.desc())
        .first()
    )
    if not otp_rec or not otp_rec.verify_otp(otp_input):
        flash("Invalid or expired OTP (5-minute limit exceeded).", "danger")
        return redirect(url_for("auth_page"))

    user = User.query.filter_by(mobile=mobile).first()
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("auth_page"))

    otp_rec.verified = True
    user.set_password(new_password)
    db.session.commit()

    flash("Password reset successful! Please sign in.", "success")
    return redirect(url_for("auth_page"))


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth_page"))


# -------------------- DASHBOARD & YEAR COLLECTIONS --------------------


@app.route("/dashboard")
@login_required
def dashboard():
    collections = (
        YearCollection.query.filter_by(user_id=current_user.id)
        .order_by(YearCollection.year_val.desc())
        .all()
    )
    recent_movies = (
        Movie.query.filter_by(user_id=current_user.id)
        .order_by(Movie.created_at.desc())
        .limit(8)
        .all()
    )
    favourite_movies = (
        Movie.query.filter_by(user_id=current_user.id, is_favourite=True)
        .order_by(Movie.created_at.desc())
        .all()
    )
    total_movies = Movie.query.filter_by(user_id=current_user.id).count()
    total_watches = WatchEntry.query.filter_by(user_id=current_user.id).count()

    return render_template(
        "dashboard.html",
        collections=collections,
        recent_movies=recent_movies,
        favourite_movies=favourite_movies,
        total_movies=total_movies,
        total_watches=total_watches,
    )


@app.route("/collections/create", methods=["POST"])
@login_required
def create_year_collection():
    try:
        year_val = int(request.form.get("year_val", 0))
        if year_val < 1900 or year_val > 2100:
            raise ValueError()
    except ValueError:
        flash("Enter a valid 4-digit year (e.g., 2024, 2025, 2026).", "danger")
        return redirect(url_for("dashboard"))

    exists = YearCollection.query.filter_by(user_id=current_user.id, year_val=year_val).first()
    if exists:
        flash(f"Collection {year_val} already exists.", "warning")
        return redirect(url_for("year_collection_view", year_val=year_val))

    col = YearCollection(user_id=current_user.id, year_val=year_val)
    db.session.add(col)
    db.session.commit()
    flash(f"Created {year_val} Cinema Collection!", "success")
    return redirect(url_for("year_collection_view", year_val=year_val))


@app.route("/collection/<int:year_val>")
@login_required
def year_collection_view(year_val):
    collection = YearCollection.query.filter_by(user_id=current_user.id, year_val=year_val).first_or_404()
    sort_order = request.args.get("sort", "asc")  # 'asc' = Jan 1 -> Dec 31, 'desc' = Dec 31 -> Jan 1
    selected_month = request.args.get("month", "all")

    movies = Movie.query.filter_by(user_id=current_user.id, collection_id=collection.id).all()

    monthly_groups = {}
    available_months = {}

    for movie in movies:
        watches = movie.watches or []
        if not watches:
            key = "00"
            label = "Unscheduled"
            available_months[key] = label
            if selected_month in ("all", key):
                monthly_groups.setdefault(key, {"key": key, "label": label, "entries": []})["entries"].append(
                    {"movie": movie, "watch": None}
                )
            continue

        for w in watches:
            month_key = w.watch_date.strftime("%m")       # "01" .. "12"
            month_label = w.watch_date.strftime("%B %Y")  # e.g., "December 2026"
            available_months[month_key] = month_label

            if selected_month != "all" and month_key != selected_month:
                continue

            monthly_groups.setdefault(month_key, {"key": month_key, "label": month_label, "entries": []})["entries"].append(
                {"movie": movie, "watch": w}
            )

    reverse_sort = sort_order == "desc"

    # 1. Sort months chronologically (Jan -> Dec) or reverse (Dec -> Jan)
    sorted_month_list = sorted(monthly_groups.values(), key=lambda g: g["key"], reverse=reverse_sort)

    # 2. Inside each month, sort movies strictly by exact watch_date (day of month), then watch_number
    for group in sorted_month_list:
        group["entries"].sort(
            key=lambda x: (
                x["watch"].watch_date if x["watch"] else datetime.min.date(),
                x["watch"].watch_number if x["watch"] else 0,
            ),
            reverse=reverse_sort,
        )

    month_filter_options = sorted(available_months.items(), key=lambda x: x[0])

    return render_template(
        "year_view.html",
        collection=collection,
        movies=movies,
        monthly_groups=sorted_month_list,
        month_filter_options=month_filter_options,
        selected_month=selected_month,
        sort_order=sort_order,
    )


# -------------------- TMDB API PROXY --------------------


@app.route("/api/tmdb/search")
@login_required
def api_tmdb_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"configured": True, "results": []})
    try:
        return jsonify(search_tmdb_movies(q))
    except Exception as e:
        return jsonify({"configured": False, "error": str(e), "results": []}), 500


@app.route("/api/tmdb/details/<int:tmdb_id>")
@login_required
def api_tmdb_details(tmdb_id):
    try:
        return jsonify(fetch_tmdb_movie_details(tmdb_id))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# -------------------- MOVIE & MULTIPLE WATCH MANAGEMENT --------------------


@app.route("/collection/<int:year_val>/add-movie", methods=["POST"])
@login_required
def add_movie(year_val):
    collection = YearCollection.query.filter_by(user_id=current_user.id, year_val=year_val).first_or_404()

    title = (request.form.get("title") or "").strip()
    release_year = int(request.form.get("release_year") or year_val)
    watch_date_str = request.form.get("watch_date")
    rating = float(request.form.get("rating") or 8.0)
    review = (request.form.get("review") or "").strip()
    genre = (request.form.get("genre") or "Cinema").strip()
    director = (request.form.get("director") or "Unknown").strip()
    cast_members = (request.form.get("cast_members") or "").strip()
    storyline = (request.form.get("storyline") or "").strip()
    tmdb_id = request.form.get("tmdb_id") or None
    tmdb_poster_url = (request.form.get("tmdb_poster_url") or "").strip()
    is_favourite = bool(request.form.get("is_favourite"))

    if not title or not watch_date_str:
        flash("Movie name and theatre watching date are required.", "danger")
        return redirect(url_for("year_collection_view", year_val=year_val))

    watch_date = datetime.strptime(watch_date_str, "%Y-%m-%d").date()

    poster_file = request.files.get("poster_file")
    poster_url = tmdb_poster_url or "https://placehold.co/400x600/1f1f1f/E50914?text=CINE+DIARY"
    poster_public_id = None

    try:
        if poster_file and poster_file.filename:
            poster_url, poster_public_id = upload_image_to_cloudinary(poster_file, "posters")
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("year_collection_view", year_val=year_val))

    movie = Movie.query.filter_by(
        user_id=current_user.id, collection_id=collection.id, title=title
    ).first()

    if not movie:
        movie = Movie(
            user_id=current_user.id,
            collection_id=collection.id,
            tmdb_id=int(tmdb_id) if tmdb_id else None,
            title=title,
            release_year=release_year,
            poster_url=poster_url,
            poster_public_id=poster_public_id,
            genre=genre,
            director=director,
            cast_members=cast_members,
            storyline=storyline,
            is_favourite=is_favourite,
        )
        db.session.add(movie)
        db.session.flush()
        next_watch_num = 1
    else:
        next_watch_num = len(movie.watches) + 1
        if is_favourite:
            movie.is_favourite = True

    ticket_file = request.files.get("ticket_file")
    ticket_url, ticket_public_id = None, None
    try:
        if ticket_file and ticket_file.filename:
            ticket_url, ticket_public_id = upload_image_to_cloudinary(ticket_file, "tickets")
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(url_for("year_collection_view", year_val=year_val))

    watch_entry = WatchEntry(
        movie_id=movie.id,
        user_id=current_user.id,
        watch_number=next_watch_num,
        watch_date=watch_date,
        rating=min(max(rating, 0.0), 10.0),
        review=review,
        ticket_url=ticket_url,
        ticket_public_id=ticket_public_id,
    )
    db.session.add(watch_entry)
    db.session.commit()

    flash(f"Recorded '{movie.title}' (Watch #{next_watch_num}) in {year_val}!", "success")
    return redirect(url_for("movie_detail", movie_id=movie.id))


@app.route("/movie/<int:movie_id>")
@login_required
def movie_detail(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    return render_template("movie_detail.html", movie=movie)


@app.route("/movie/<int:movie_id>/toggle-favourite", methods=["POST"])
@login_required
def toggle_favourite(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    movie.is_favourite = not movie.is_favourite
    db.session.commit()
    return redirect(request.referrer or url_for("movie_detail", movie_id=movie.id))


@app.route("/movie/<int:movie_id>/edit", methods=["POST"])
@login_required
def edit_movie(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    movie.title = (request.form.get("title") or movie.title).strip()
    movie.release_year = int(request.form.get("release_year") or movie.release_year)
    movie.genre = (request.form.get("genre") or movie.genre).strip()
    movie.director = (request.form.get("director") or movie.director).strip()
    movie.cast_members = (request.form.get("cast_members") or movie.cast_members).strip()
    movie.storyline = (request.form.get("storyline") or movie.storyline).strip()

    poster_file = request.files.get("poster_file")
    if poster_file and poster_file.filename:
        try:
            new_url, new_pid = upload_image_to_cloudinary(poster_file, "posters")
            delete_cloudinary_image(movie.poster_public_id)
            movie.poster_url = new_url
            movie.poster_public_id = new_pid
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("movie_detail", movie_id=movie.id))

    db.session.commit()
    flash("Movie details updated.", "success")
    return redirect(url_for("movie_detail", movie_id=movie.id))


@app.route("/movie/<int:movie_id>/delete", methods=["POST"])
@login_required
def delete_movie(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    year_val = movie.collection.year_val
    delete_cloudinary_image(movie.poster_public_id)
    for w in movie.watches:
        delete_cloudinary_image(w.ticket_public_id)
    db.session.delete(movie)
    db.session.commit()
    flash("Movie removed from your diary.", "info")
    return redirect(url_for("year_collection_view", year_val=year_val))


# -------------------- MULTIPLE WATCH HISTORY & TICKET UPLOADS --------------------


@app.route("/movie/<int:movie_id>/add-watch", methods=["POST"])
@login_required
def add_watch_entry(movie_id):
    movie = Movie.query.filter_by(id=movie_id, user_id=current_user.id).first_or_404()
    watch_date = datetime.strptime(request.form.get("watch_date"), "%Y-%m-%d").date()
    rating = min(max(float(request.form.get("rating") or 8.0), 0.0), 10.0)
    review = (request.form.get("review") or "").strip()

    ticket_url, ticket_public_id = None, None
    ticket_file = request.files.get("ticket_file")
    if ticket_file and ticket_file.filename:
        try:
            ticket_url, ticket_public_id = upload_image_to_cloudinary(ticket_file, "tickets")
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("movie_detail", movie_id=movie.id))

    next_num = (max([w.watch_number for w in movie.watches]) + 1) if movie.watches else 1
    entry = WatchEntry(
        movie_id=movie.id,
        user_id=current_user.id,
        watch_number=next_num,
        watch_date=watch_date,
        rating=rating,
        review=review,
        ticket_url=ticket_url,
        ticket_public_id=ticket_public_id,
    )
    db.session.add(entry)
    db.session.commit()
    flash(f"Watch #{next_num} added for {movie.title}!", "success")
    return redirect(url_for("movie_detail", movie_id=movie.id))


@app.route("/watch/<int:watch_id>/ticket", methods=["POST"])
@login_required
def upload_or_replace_ticket(watch_id):
    watch = WatchEntry.query.filter_by(id=watch_id, user_id=current_user.id).first_or_404()
    ticket_file = request.files.get("ticket_file")
    if not ticket_file or not ticket_file.filename:
        flash("Please select a valid ticket image (JPG, JPEG, PNG, WebP).", "danger")
        return redirect(url_for("movie_detail", movie_id=watch.movie_id))

    try:
        new_url, new_pid = upload_image_to_cloudinary(ticket_file, "tickets")
        delete_cloudinary_image(watch.ticket_public_id)
        watch.ticket_url = new_url
        watch.ticket_public_id = new_pid
        db.session.commit()
        flash("Theatre ticket uploaded successfully!", "success")
    except ValueError as e:
        flash(str(e), "danger")

    return redirect(url_for("movie_detail", movie_id=watch.movie_id))


@app.route("/watch/<int:watch_id>/ticket/delete", methods=["POST"])
@login_required
def delete_ticket(watch_id):
    watch = WatchEntry.query.filter_by(id=watch_id, user_id=current_user.id).first_or_404()
    delete_cloudinary_image(watch.ticket_public_id)
    watch.ticket_url = None
    watch.ticket_public_id = None
    db.session.commit()
    flash("Theatre ticket deleted.", "info")
    return redirect(url_for("movie_detail", movie_id=watch.movie_id))


@app.route("/watch/<int:watch_id>/delete", methods=["POST"])
@login_required
def delete_watch_entry(watch_id):
    watch = WatchEntry.query.filter_by(id=watch_id, user_id=current_user.id).first_or_404()
    movie_id = watch.movie_id
    delete_cloudinary_image(watch.ticket_public_id)
    db.session.delete(watch)
    db.session.flush()

    remaining = WatchEntry.query.filter_by(movie_id=movie_id).order_by(WatchEntry.watch_date.asc()).all()
    for idx, item in enumerate(remaining, start=1):
        item.watch_number = idx
    db.session.commit()

    flash("Watch entry removed.", "info")
    return redirect(url_for("movie_detail", movie_id=movie_id))


if __name__ == "__main__":
    app.run(debug=True)