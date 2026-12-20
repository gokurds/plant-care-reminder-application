# Plant Care Reminder Application

A beginner-friendly plant organizer made with HTML, CSS, JavaScript, Python Flask, and SQLite. It has user accounts, plant management, watering and fertilizer reminders, watering history, care tips, and optional in-browser notifications.

## Project folders

```text
plant-care-reminder-application/
├── app.py                 # Flask entry point
├── backend/               # Flask application and route logic
├── database/schema.sql    # SQLite tables and indexes
├── frontend/              # Notes about the frontend organization
├── static/
│   ├── css/style.css      # Responsive green-and-white design
│   ├── js/app.js          # Browser interactions and notifications
│   └── uploads/           # Uploaded plant images (created automatically)
├── templates/             # HTML pages rendered by Flask
├── tests/                 # Automated feature tests
└── requirements.txt
```

## 1. Install Python

1. Download Python 3.10 or newer from [python.org/downloads](https://www.python.org/downloads/).
2. On Windows, run the installer and select **Add python.exe to PATH**.
3. Open PowerShell and check:

   ```powershell
   py --version
   ```

SQLite is included with Python; no separate database server is needed.

## 2. Open and prepare the project in VS Code

1. Install [Visual Studio Code](https://code.visualstudio.com/) and its Microsoft **Python** extension.
2. In VS Code, choose **File → Open Folder...** and select `plant-care-reminder-application`.
3. Open **Terminal → New Terminal**. The terminal should be at the project folder.
4. Create and activate a virtual environment in PowerShell:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use Command Prompt instead:

   ```bat
   .venv\Scripts\activate.bat
   ```

5. Install Flask:

   ```powershell
   py -m pip install -r requirements.txt
   ```

6. In VS Code, press **Ctrl+Shift+P**, choose **Python: Select Interpreter**, and select the interpreter inside `.venv`.

## 3. Run the application

From the activated virtual environment and project folder:

```powershell
py app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in a browser. The SQLite database is created automatically at `database/plants.db`.

For sample data, stop the server with **Ctrl+C** and run:

```powershell
flask --app app seed-demo
```

Then log in with:

- Email: `demo@example.com`
- Password: `plantdemo123`

The demo password is for local coursework only. Create your own account for normal use.

## 4. Main features

- Register and log in; passwords are stored as secure password hashes.
- Add, edit, view, and delete plants, including optional image uploads (PNG, JPG, GIF, or WEBP; up to 5 MB).
- Schedule a first watering date when adding a plant. Completing a watering records its history and schedules the next watering using that plant's frequency.
- Add fertilizer reminders, review upcoming and overdue tasks, and mark either task complete.
- See plant totals, today's watered plants, pending watering, and fertilizer due within seven days on the dashboard.
- Browse plant care tips and enable browser notifications from the dashboard. Notifications work while the app is open and the browser has granted permission; they are not sent by email or while the app is closed.
- Use the layout on mobile or desktop.

## 5. Run the tests

```powershell
py -m unittest discover -s tests -v
```

Tests use a temporary SQLite database and do not alter your personal plant data.

## Notes for a class project

- HTML pages are in `templates/`, while CSS, JavaScript, and uploaded images are in `static/`.
- Flask routes, validation, password hashing, and database access are in `backend/`.
- Database tables are `Users`, `Plants`, `Reminders`, and `Watering_History`.
- The app uses CSRF tokens for forms and restricts every plant/reminder query to the signed-in user.
- The default Flask secret key is only for local development. Before deploying, set a private `SECRET_KEY` environment variable and do not use Flask's debug server on the public internet.
