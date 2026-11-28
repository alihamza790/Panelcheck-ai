import os
import tempfile
import unittest
from unittest.mock import patch

from project.database import connection, initialize_database


class DatabaseTests(unittest.TestCase):
    def test_initialization_creates_user_and_analysis_tables(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = os.path.join(directory, "panelcheck.sqlite3")
            with patch.dict(os.environ, {"DATABASE_PATH": database_path}):
                initialize_database()
                initialize_database()
                with connection() as database:
                    database.execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        ("Test User", "test@example.com", "password-hash"),
                    )
                    user_id = database.execute(
                        "SELECT id FROM users WHERE email = ?",
                        ("test@example.com",),
                    ).fetchone()["id"]
                    database.execute(
                        """
                        INSERT INTO analyses (id, user_id, status, filename)
                        VALUES (?, ?, 'queued', ?)
                        """,
                        ("job-1", user_id, "car.jpg"),
                    )
                    row = database.execute(
                        "SELECT status, filename FROM analyses WHERE id = ?",
                        ("job-1",),
                    ).fetchone()

        self.assertEqual(row["status"], "queued")
        self.assertEqual(row["filename"], "car.jpg")


if __name__ == "__main__":
    unittest.main()
