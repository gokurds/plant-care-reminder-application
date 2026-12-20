import io
import re
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from backend import create_app


class PlantCareApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-key",
                "DATABASE": str(root / "test.sqlite"),
                "UPLOAD_FOLDER": str(root / "uploads"),
            }
        )
        self.client = self.app.test_client()
        self.register_and_login()

    def tearDown(self):
        self.temp_dir.cleanup()

    def csrf_token(self, page="/dashboard"):
        response = self.client.get(page)
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match, "Expected a CSRF token in the page form.")
        return match.group(1).decode()

    def register_and_login(self):
        token = self.csrf_token("/register")
        response = self.client.post(
            "/register",
            data={
                "csrf_token": token,
                "name": "Alex Green",
                "email": "alex@example.com",
                "password": "growplants123",
            },
        )
        self.assertEqual(response.status_code, 302)
        token = self.csrf_token("/login")
        response = self.client.post(
            "/login",
            data={
                "csrf_token": token,
                "email": "alex@example.com",
                "password": "growplants123",
            },
        )
        self.assertEqual(response.status_code, 302)

    def add_plant(self, name="Fern", due_at=None):
        if due_at is None:
            due_at = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        return self.client.post(
            "/plants/add",
            data={
                "csrf_token": self.csrf_token("/plants/add"),
                "name": name,
                "category": "Indoor",
                "watering_frequency": "5",
                "description": "A test plant",
                "first_watering": due_at,
            },
            follow_redirects=True,
        )

    def test_registration_hashes_password(self):
        with self.app.app_context():
            from backend import get_db

            user = get_db().execute(
                "SELECT password_hash FROM Users WHERE email = ?",
                ("alex@example.com",),
            ).fetchone()
            self.assertNotEqual(user["password_hash"], "growplants123")
            self.assertTrue(user["password_hash"].startswith("scrypt:"))

    def test_plant_create_complete_watering_and_schedule_next(self):
        response = self.add_plant()
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fern", response.data)

        with self.app.app_context():
            from backend import get_db

            plant = get_db().execute(
                "SELECT id FROM Plants WHERE name = ?", ("Fern",)
            ).fetchone()
            reminder = get_db().execute(
                "SELECT id FROM Reminders WHERE plant_id = ? AND status = 'pending'",
                (plant["id"],),
            ).fetchone()

        response = self.client.post(
            "/reminders/{}/complete".format(reminder["id"]),
            data={"csrf_token": self.csrf_token("/reminders")},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Watering recorded", response.data)

        with self.app.app_context():
            from backend import get_db

            self.assertEqual(
                get_db().execute(
                    "SELECT COUNT(*) FROM Watering_History WHERE plant_id = ?",
                    (plant["id"],),
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                get_db().execute(
                    """SELECT COUNT(*) FROM Reminders WHERE plant_id = ?
                       AND reminder_type = 'watering' AND status = 'pending'""",
                    (plant["id"],),
                ).fetchone()[0],
                1,
            )

    def test_plant_edit_delete_and_invalid_csrf(self):
        self.add_plant("Fern")
        detail = self.client.get("/plants/1")
        self.assertEqual(detail.status_code, 200)

        response = self.client.post(
            "/plants/1/edit",
            data={
                "csrf_token": self.csrf_token("/plants/1/edit"),
                "name": "Updated Fern",
                "category": "Indoor",
                "watering_frequency": "9",
                "description": "Updated details",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Updated Fern", response.data)

        response = self.client.post("/plants/1/delete", data={"csrf_token": "invalid"})
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            "/plants/1/delete",
            data={"csrf_token": self.csrf_token("/plants/1")},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your garden is ready to grow", response.data)

    def test_fertilizer_reminder_and_dashboard_render(self):
        self.add_plant("Basil")
        response = self.client.post(
            "/reminders/add",
            data={
                "csrf_token": self.csrf_token("/reminders"),
                "plant_id": "1",
                "reminder_type": "fertilizer",
                "due_at": (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fertilizer", response.data)
        with self.app.app_context():
            from backend import get_db

            fertilizer_id = get_db().execute(
                "SELECT id FROM Reminders WHERE reminder_type = 'fertilizer'"
            ).fetchone()["id"]
        response = self.client.post(
            "/reminders/{}/complete".format(fertilizer_id),
            data={"csrf_token": self.csrf_token("/reminders")},
            follow_redirects=True,
        )
        self.assertIn(b"Fertilizer task marked complete", response.data)
        self.assertEqual(self.client.get("/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/tips").status_code, 200)

    def test_plant_image_upload_and_extension_validation(self):
        response = self.client.post(
            "/plants/add",
            data={
                "csrf_token": self.csrf_token("/plants/add"),
                "name": "Photo Fern",
                "category": "Indoor",
                "watering_frequency": "5",
                "description": "",
                "first_watering": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "image": (io.BytesIO(b"sample image bytes"), "fern.png"),
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            from backend import get_db

            filename = get_db().execute(
                "SELECT image_filename FROM Plants WHERE name = ?",
                ("Photo Fern",),
            ).fetchone()["image_filename"]
        self.assertTrue((Path(self.app.config["UPLOAD_FOLDER"]) / filename).exists())

        response = self.client.post(
            "/plants/add",
            data={
                "csrf_token": self.csrf_token("/plants/add"),
                "name": "Wrong Photo",
                "category": "Indoor",
                "watering_frequency": "5",
                "description": "",
                "first_watering": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "image": (io.BytesIO(b"not an image"), "notes.txt"),
            },
            follow_redirects=True,
        )
        self.assertIn(b"Use a PNG, JPG, JPEG, GIF, or WEBP image.", response.data)
        with self.app.app_context():
            from backend import get_db

            self.assertIsNone(
                get_db().execute(
                    "SELECT id FROM Plants WHERE name = ?", ("Wrong Photo",)
                ).fetchone()
            )

    def test_login_required_and_plant_ownership(self):
        self.add_plant("Fern")
        self.client.post(
            "/logout",
            data={"csrf_token": self.csrf_token("/dashboard")},
        )
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

        token = self.csrf_token("/login")
        self.client.post(
            "/login",
            data={
                "csrf_token": token,
                "email": "alex@example.com",
                "password": "growplants123",
            },
        )
        self.assertEqual(self.client.get("/plants/999").status_code, 404)


if __name__ == "__main__":
    unittest.main()
