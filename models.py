from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    mobile = db.Column(db.String(15), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    collections = db.relationship("YearCollection", backref="owner", lazy=True, cascade="all, delete-orphan")
    movies = db.relationship("Movie", backref="owner", lazy=True, cascade="all, delete-orphan")

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class OTPRecord(db.Model):
    __tablename__ = "otp_records"
    id = db.Column(db.Integer, primary_key=True)
    mobile = db.Column(db.String(15), nullable=False, index=True)
    otp_hash = db.Column(db.String(255), nullable=False)
    purpose = db.Column(db.String(20), nullable=False)  # 'REGISTER' or 'RESET'
    expires_at = db.Column(db.DateTime, nullable=False)
    verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_otp(self, otp: str):
        self.otp_hash = generate_password_hash(otp)

    def verify_otp(self, otp: str) -> bool:
        if datetime.utcnow() > self.expires_at:
            return False
        return check_password_hash(self.otp_hash, otp)


class YearCollection(db.Model):
    __tablename__ = "year_collections"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    year_val = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    movies = db.relationship("Movie", backref="collection", lazy=True, cascade="all, delete-orphan")

    __table_args__ = (db.UniqueConstraint("user_id", "year_val", name="uq_user_year"),)


class Movie(db.Model):
    __tablename__ = "movies"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    collection_id = db.Column(db.Integer, db.ForeignKey("year_collections.id"), nullable=False)
    tmdb_id = db.Column(db.Integer, nullable=True)
    title = db.Column(db.String(200), nullable=False)
    release_year = db.Column(db.Integer, nullable=False)
    poster_url = db.Column(db.Text, nullable=False)
    poster_public_id = db.Column(db.String(255), nullable=True)
    genre = db.Column(db.String(200), default="Cinema")
    director = db.Column(db.String(150), default="Unknown")
    cast_members = db.Column(db.Text, default="")
    storyline = db.Column(db.Text, default="")
    is_favourite = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    watches = db.relationship(
        "WatchEntry", backref="movie", lazy=True, order_by="WatchEntry.watch_number.asc()", cascade="all, delete-orphan"
    )

    @property
    def latest_rating(self):
        return self.watches[-1].rating if self.watches else 0


class WatchEntry(db.Model):
    __tablename__ = "watch_entries"
    id = db.Column(db.Integer, primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey("movies.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    watch_number = db.Column(db.Integer, nullable=False, default=1)
    watch_date = db.Column(db.Date, nullable=False)
    rating = db.Column(db.Float, nullable=False)
    review = db.Column(db.Text, default="")
    ticket_url = db.Column(db.Text, nullable=True)
    ticket_public_id = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)