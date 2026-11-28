"""Tests for the Account page comments stored by the server."""

import os
import tempfile
import unittest

_TMP = tempfile.TemporaryDirectory()
os.environ["FITTERCALCS_DB"] = os.path.join(_TMP.name, "accounts.db")

import accounts  # noqa: E402  (needs FITTERCALCS_DB first)


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.unlink(str(accounts.DB) + suffix)
            except FileNotFoundError:
                pass
        accounts.init_db()
        conn = accounts.connect()
        try:
            self.user = accounts._insert_user(conn, "tester", "password123", False)
            conn.commit()
        finally:
            conn.close()

    def test_create_list_and_duplicate(self):
        comment = accounts.create_feedback(self.user["id"], {
            "kind": "idea",
            "message": "Add a duplicate last week's test button.\nIt would save time.",
            "app_version": "4.7.0",
            "platform": "Android app",
            "client_id": "fb-test-1",
        })
        self.assertEqual(comment["kind"], "idea")
        self.assertEqual(comment["status"], "new")
        self.assertIn("\n", comment["message"])

        again = accounts.create_feedback(self.user["id"], {
            "kind": "idea",
            "message": "retry",
            "client_id": "fb-test-1",
        })
        self.assertEqual(again["id"], comment["id"])
        self.assertEqual(len(accounts.feedback_for_user(self.user["id"])), 1)

    def test_admin_update_and_reply(self):
        comment = accounts.create_feedback(self.user["id"], {
            "kind": "issue",
            "message": "The save button did nothing.",
        })
        accounts.update_feedback(
            comment["id"], status="seen", reply="Thanks, we are looking at it.", by="Fitter-Hub"
        )
        admin_rows = accounts.feedback_admin_list()
        self.assertEqual(admin_rows[0]["status"], "seen")
        self.assertEqual(admin_rows[0]["reply"], "Thanks, we are looking at it.")
        self.assertEqual(admin_rows[0]["replied_by"], "Fitter-Hub")

        user_rows = accounts.feedback_for_user(self.user["id"])
        self.assertEqual(user_rows[0]["status"], "seen")
        self.assertEqual(user_rows[0]["reply"], "Thanks, we are looking at it.")

    def test_delete_account_cascades(self):
        accounts.create_feedback(self.user["id"], {
            "kind": "idea",
            "message": "Keep this with the account.",
        })
        conn = accounts.connect()
        try:
            conn.execute("DELETE FROM users WHERE id = ?", (self.user["id"],))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(accounts.feedback_admin_list(), [])

    def test_validation_and_daily_limit(self):
        with self.assertRaises(ValueError):
            accounts.create_feedback(self.user["id"], {"kind": "other", "message": "Hello"})
        with self.assertRaises(ValueError):
            accounts.create_feedback(self.user["id"], {"kind": "idea", "message": "Hi"})
        with self.assertRaises(ValueError):
            accounts.create_feedback(self.user["id"], {"kind": "idea", "message": "x" * 2001})

        for number in range(accounts.FEEDBACK_DAILY):
            accounts.create_feedback(self.user["id"], {
                "kind": "idea",
                "message": "Comment %d is long enough." % number,
                "client_id": "daily-%d" % number,
            })
        with self.assertRaises(accounts.FeedbackLimit):
            accounts.create_feedback(self.user["id"], {
                "kind": "idea",
                "message": "This one is over the daily limit.",
            })

    def test_http_route_requires_sign_in(self):
        result = accounts.handle(
            "POST", "/api/feedback", {"kind": "idea", "message": "No session"},
            "", "127.0.0.1", origin="http://example", host="example",
        )
        self.assertEqual(result.status, 401)

        conn = accounts.connect()
        try:
            token = accounts._new_session(conn, self.user["id"])
            conn.commit()
        finally:
            conn.close()
        result = accounts.handle(
            "POST", "/api/feedback", {"kind": "idea", "message": "Signed in feedback"},
            token, "127.0.0.1", origin="http://example", host="example",
        )
        self.assertEqual(result.status, 200)
        self.assertEqual(result.body["comment"]["kind"], "idea")

    def test_http_route_blocks_foreign_origin(self):
        result = accounts.handle(
            "POST", "/api/feedback", {"kind": "idea", "message": "Foreign"},
            "", "127.0.0.1", origin="https://evil.example", host="example",
        )
        self.assertEqual(result.status, 403)


if __name__ == "__main__":
    unittest.main()
