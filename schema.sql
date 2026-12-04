CREATE DATABASE IF NOT EXISTS cine_diary CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE cine_diary;

CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    mobile VARCHAR(15) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    is_verified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE otp_records (
    id INT AUTO_INCREMENT PRIMARY KEY,
    mobile VARCHAR(15) NOT NULL,
    otp_hash VARCHAR(255) NOT NULL,
    purpose ENUM('REGISTER', 'RESET') NOT NULL,
    expires_at DATETIME NOT NULL,
    verified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_mobile_purpose (mobile, purpose)
);

CREATE TABLE year_collections (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    year_val INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_user_year (user_id, year_val),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE movies (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    collection_id INT NOT NULL,
    tmdb_id INT NULL,
    title VARCHAR(200) NOT NULL,
    release_year INT NOT NULL,
    poster_url TEXT NOT NULL,
    poster_public_id VARCHAR(255) NULL,
    genre VARCHAR(200) DEFAULT 'Drama',
    director VARCHAR(150) DEFAULT 'Unknown',
    cast_members TEXT,
    storyline TEXT,
    is_favourite BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (collection_id) REFERENCES year_collections(id) ON DELETE CASCADE
);

CREATE TABLE watch_entries (
    id INT AUTO_INCREMENT PRIMARY KEY,
    movie_id INT NOT NULL,
    user_id INT NOT NULL,
    watch_number INT NOT NULL DEFAULT 1,
    watch_date DATE NOT NULL,
    rating DECIMAL(3,1) NOT NULL,
    review TEXT,
    ticket_url TEXT NULL,
    ticket_public_id VARCHAR(255) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);