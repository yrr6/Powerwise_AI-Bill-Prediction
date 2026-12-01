-- Same schema for MySQL 8 / MariaDB (if you later move off SQLite).
CREATE DATABASE IF NOT EXISTS powerwise CHARACTER SET utf8mb4;
USE powerwise;

CREATE TABLE users (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    name          VARCHAR(120) NOT NULL,
    email         VARCHAR(190) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    meter_type    ENUM('prepaid','postpaid') NOT NULL DEFAULT 'prepaid',
    meter_number  VARCHAR(64),
    is_demo       TINYINT(1) NOT NULL DEFAULT 0,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE settings (
    user_id            INT PRIMARY KEY,
    rate_per_kwh       DECIMAL(8,2) NOT NULL DEFAULT 10.63,
    occupants          INT NOT NULL DEFAULT 4,
    sanctioned_load_kw DECIMAL(4,1) NULL,
    fridge_duty        DECIMAL(5,4) NOT NULL DEFAULT 0.3333,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE bills (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    user_id    INT NOT NULL,
    month      CHAR(7) NOT NULL,
    amount_bdt DECIMAL(10,2) NULL,
    kwh        DECIMAL(8,1) NULL,
    UNIQUE KEY uq_bill (user_id, month),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CHECK (amount_bdt IS NOT NULL OR kwh IS NOT NULL)
);

CREATE TABLE appliances (
    id      INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    name    VARCHAR(60) NOT NULL,
    units   INT NOT NULL,
    watt    DECIMAL(8,1) NOT NULL,
    hours   DECIMAL(4,2) NOT NULL,
    UNIQUE KEY uq_app (user_id, name),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE forecasts (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    user_id        INT NOT NULL,
    created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    target_month   CHAR(7) NOT NULL,
    month_kwh      DECIMAL(8,1) NOT NULL,
    month_bill_bdt DECIMAL(10,2) NOT NULL,
    week_kwh       DECIMAL(8,1) NOT NULL,
    week_bill_bdt  DECIMAL(10,2) NOT NULL,
    result_json    JSON NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_forecasts_user (user_id, created_at)
);
