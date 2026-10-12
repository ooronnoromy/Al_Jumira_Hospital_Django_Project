PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','doctor','staff','patient')),
 permissions TEXT NOT NULL DEFAULT '[]', active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS doctors (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
 specialty TEXT NOT NULL, qualification TEXT NOT NULL, bio TEXT NOT NULL DEFAULT '',
 fee INTEGER NOT NULL CHECK(fee >= 0), active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS schedules (
 id INTEGER PRIMARY KEY, doctor_id INTEGER NOT NULL REFERENCES doctors(id), date TEXT NOT NULL,
 start_time TEXT NOT NULL, end_time TEXT NOT NULL, interval INTEGER NOT NULL CHECK(interval BETWEEN 5 AND 120),
 capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 200), location TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS appointments (
 id INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE, patient_id INTEGER REFERENCES users(id), guest_key TEXT,
 schedule_id INTEGER NOT NULL REFERENCES schedules(id), serial INTEGER NOT NULL CHECK(serial > 0),
 slot INTEGER NOT NULL CHECK(slot >= 0), patient_name TEXT NOT NULL, phone TEXT NOT NULL, age INTEGER NOT NULL,
 reason TEXT NOT NULL DEFAULT '', fee INTEGER NOT NULL, doctor_name TEXT NOT NULL, specialty TEXT NOT NULL,
 location TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'booked' CHECK(status IN ('booked','serving','completed','cancelled','no-show')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(schedule_id, serial),
 CHECK ((patient_id IS NOT NULL AND guest_key IS NULL) OR (patient_id IS NULL AND guest_key IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS doctor_day_limits (
 doctor_id INTEGER NOT NULL REFERENCES doctors(id), date TEXT NOT NULL,
 max_patients INTEGER NOT NULL CHECK(max_patients BETWEEN 1 AND 200),
 PRIMARY KEY(doctor_id, date)
);
CREATE TABLE IF NOT EXISTS appointment_details (
 appointment_id INTEGER PRIMARY KEY REFERENCES appointments(id),
 patient_type TEXT NOT NULL CHECK(patient_type IN ('infertility','pregnant')),
 booked_by_user_id INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS schedule_routines (
 id INTEGER PRIMARY KEY, doctor_id INTEGER NOT NULL REFERENCES doctors(id), weekdays TEXT NOT NULL,
 start_date TEXT NOT NULL, end_date TEXT, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
 interval INTEGER NOT NULL CHECK(interval BETWEEN 5 AND 120),
 capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 200),
 max_patients INTEGER NOT NULL CHECK(max_patients BETWEEN 1 AND 200), location TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1, generated_until TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS routine_sessions (
 routine_id INTEGER NOT NULL REFERENCES schedule_routines(id), date TEXT NOT NULL,
 schedule_id INTEGER NOT NULL UNIQUE REFERENCES schedules(id),
 paused_by_routine INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(routine_id, date)
);
CREATE UNIQUE INDEX IF NOT EXISTS occupied_slot ON appointments(schedule_id, slot) WHERE status != 'cancelled';
CREATE UNIQUE INDEX IF NOT EXISTS patient_session ON appointments(schedule_id, patient_id) WHERE status != 'cancelled';
CREATE UNIQUE INDEX IF NOT EXISTS one_serving ON appointments(schedule_id) WHERE status = 'serving';
CREATE UNIQUE INDEX IF NOT EXISTS guest_patient_session ON appointments(schedule_id, phone, lower(patient_name)) WHERE patient_id IS NULL AND status != 'cancelled';
CREATE INDEX IF NOT EXISTS guest_appointments ON appointments(guest_key) WHERE guest_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), action TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS login_attempts (key TEXT PRIMARY KEY, count INTEGER NOT NULL, until REAL NOT NULL);
