"""Account lifecycle and workspace ownership tests without an HTTP or Docker service."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import accounts as auth


EMAIL = "duy@example.org"
PASSWORD = "  dài hơn tám ký tự  "


class AccountTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "accounts.db"
        self.store = auth.AccountStore(self.path)
        self.addCleanup(self.store.db.close)

    def assert_error(self, code, status, call, *args, **kwargs):
        with self.assertRaises(auth.AccountError) as caught:
            call(*args, **kwargs)
        self.assertEqual((caught.exception.code, caught.exception.status), (code, status))

    def test_persistence_and_independent_sessions(self):
        user, token = self.store.signup("  Trần Duy ", " Duy@Example.org ", PASSWORD)
        self.assertEqual(set(user), {"name", "email", "visitor", "id"})
        self.assertEqual((user["name"], user["email"]), ("Trần Duy", EMAIL))
        self.assertRegex(user["visitor"], "^[a-f0-9]{64}$")
        self.assertEqual(self.store.resolve(token), user)
        self.store.db.close()
        restart = auth.AccountStore(self.path)
        self.addCleanup(restart.db.close)
        self.assertEqual(restart.resolve(token), user)
        again, other = restart.signin(EMAIL.upper(), PASSWORD)
        self.assertEqual(user, again)
        self.assertNotEqual(token, other)
        restart.signout(token)
        restart.signout(token)
        self.assertIsNone(restart.resolve(token))
        self.assertEqual(restart.resolve(other), user)
        self.assertTrue(restart.claimed(user["visitor"]))
        for malformed in (None, {}, "", "0" * 64, user["visitor"]):
            self.assertIsNone(restart.resolve(malformed))
            restart.signout(malformed)

    def test_absolute_session_lifetime(self):
        with patch.object(auth.time, "time", return_value=100) as clock:
            user, token = self.store.signup("Duy", EMAIL, PASSWORD)
            clock.return_value = 100 + 30 * 86400 - 1
            self.assertEqual(self.store.resolve(token), user)
            clock.return_value += 1
            self.assertIsNone(self.store.resolve(token))
            self.assertTrue(self.store.claimed(user["visitor"]))

    def test_same_password_stored_with_independent_salts(self):
        left, first = self.store.signup("Duy", EMAIL, PASSWORD)
        right, second = self.store.signup("An", "an@example.org", PASSWORD)
        self.assertNotEqual(left["visitor"], right["visitor"])
        rows = self.store.db.execute("SELECT salt, password_hash FROM accounts").fetchall()
        self.assertNotEqual(rows[0]["salt"], rows[1]["salt"])
        self.assertNotEqual(rows[0]["password_hash"], rows[1]["password_hash"])
        contents = self.path.read_bytes()
        for value in (first, second, PASSWORD):
            self.assertNotIn(value.encode(), contents)

    def test_input_validation_and_duplicate_email(self):
        for bad in ("", " ", "a" * 81, None):
            self.assert_error("invalid_name", 400, self.store.signup, bad, EMAIL, PASSWORD)
        for bad in ("missing", "a b@email.org", "@mail.org", "a@b..org", []):
            self.assert_error("invalid_email", 400, self.store.signup, "Duy", bad, PASSWORD)
        for bad in ("1234567", "a" * 257, None, "\ud800" * 8):
            self.assert_error("invalid_password", 400, self.store.signup, "Duy", EMAIL, bad)
        self.store.signup("D" * 80, EMAIL, "a" * 8)
        self.assert_error("duplicate_email", 409, self.store.signup, "An",
                          "  DUY@example.org ", "a" * 256)

    def test_only_one_account_can_claim_legacy_workspace(self):
        visitor = "b" * 64
        self.assertFalse(self.store.claimed(visitor))
        self.assert_error("workspace_claimed", 409, self.store.signup,
                          "Duy", EMAIL, PASSWORD, legacy_visitor="bad")

        def claim(email):
            try:
                user, _ = self.store.signup("Duy", email, PASSWORD, legacy_visitor=visitor)
                return user["visitor"]
            except auth.AccountError as error:
                return error.code

        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(claim, [EMAIL, "other@example.org"]))
        self.assertCountEqual(result, [visitor, "workspace_claimed"])
        self.assertTrue(self.store.claimed(visitor))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM accounts").fetchone()[0], 1)

    def test_failed_attempts_are_bounded_by_normalized_address(self):
        self.store.signup("Duy", EMAIL, PASSWORD)
        with patch.object(auth, "MAX_ATTEMPTS", 2), patch.object(auth.time, "time", return_value=1) as clock:
            for email in (EMAIL, EMAIL.upper(), "unknown@example.org"):
                self.assert_error("invalid_credentials", 401, self.store.signin, email, PASSWORD.strip())
            self.assert_error("rate_limited", 429, self.store.signin, EMAIL, PASSWORD)
            clock.return_value += auth.ATTEMPT_WINDOW
            self.assertEqual(self.store.signin(EMAIL, PASSWORD)[0]["email"], EMAIL)

    def test_slow_password_check_does_not_block_session_lookup(self):
        user, token = self.store.signup("Duy", EMAIL, PASSWORD)
        started, release = threading.Event(), threading.Event()
        derive = auth._derive

        def paused(*args):
            started.set()
            self.assertTrue(release.wait(4))
            return derive(*args)

        with patch.object(auth, "_derive", paused), ThreadPoolExecutor(2) as pool:
            login = pool.submit(self.store.signin, EMAIL, PASSWORD)
            try:
                self.assertTrue(started.wait(2))
                self.assertEqual(pool.submit(self.store.resolve, token).result(timeout=1), user)
            finally:
                release.set()
            self.assertEqual(login.result()[0], user)


if __name__ == "__main__":
    unittest.main()
