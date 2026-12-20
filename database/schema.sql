CREATE TABLE IF NOT EXISTS Users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS Plants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    image_filename TEXT,
    watering_frequency INTEGER NOT NULL CHECK (watering_frequency BETWEEN 1 AND 365),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES Users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    plant_id INTEGER NOT NULL,
    reminder_type TEXT NOT NULL CHECK (reminder_type IN ('watering', 'fertilizer')),
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed')),
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES Users (id) ON DELETE CASCADE,
    FOREIGN KEY (plant_id) REFERENCES Plants (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS Watering_History (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    plant_id INTEGER NOT NULL,
    reminder_id INTEGER NOT NULL,
    completed_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES Users (id) ON DELETE CASCADE,
    FOREIGN KEY (plant_id) REFERENCES Plants (id) ON DELETE CASCADE,
    FOREIGN KEY (reminder_id) REFERENCES Reminders (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_plants_user ON Plants (user_id);
CREATE INDEX IF NOT EXISTS idx_reminders_user_due ON Reminders (user_id, status, due_at);
CREATE INDEX IF NOT EXISTS idx_watering_history_user_date
    ON Watering_History (user_id, completed_at);
