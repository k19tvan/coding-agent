"""Exercise workspace reservation without a Docker daemon or real user data."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch

import workspaces as ws


class TestPool(unittest.TestCase):
    def setUp(self):
        mock = patch.object(ws, "compose")
        self.compose = mock.start()
        self.addCleanup(mock.stop)
        disk = patch.object(ws.shutil, "disk_usage", return_value=Mock(free=20_000_000_000))
        disk.start()
        self.addCleanup(disk.stop)
        self.pool = ws.WorkspacePool(":memory:", ws.digest("owner"))
        self.addCleanup(self.pool.db.close)

    def test_legacy_binding_survives_restart(self):
        key = ws.digest("old")
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE guests(id TEXT PRIMARY KEY, slot INTEGER UNIQUE, seen INTEGER)")
        db.execute("INSERT INTO guests VALUES (?,2,0)", (key,))
        db.commit()
        with patch.object(ws.sqlite3, "connect", return_value=db):
            pool = ws.WorkspacePool(":memory:", ws.digest("owner"))
            self.assertEqual(pool.allocate(key), ws.name_for(key))
            pool.warm_one()
            again = ws.WorkspacePool(":memory:", ws.digest("owner"))
            self.assertEqual(again.allocate(key), ws.name_for(key))
            self.assertEqual(db.execute("SELECT count(*) FROM guests WHERE visitor IS NULL").fetchone()[0], 1)

    def test_warm_assignments_are_unique_and_repeat_without_docker(self):
        self.assertTrue(self.pool.warm_one())
        self.assertTrue(self.pool.warm_one())
        self.assertFalse(self.pool.warm_one())
        self.compose.reset_mock()
        visitors = [ws.digest("one"), ws.digest("two")]
        with ThreadPoolExecutor(2) as workers:
            names = list(workers.map(lambda k: self.pool.allocate(k, create=True), visitors))
        self.assertEqual(len(set(names)), 2)
        self.assertEqual(names, [self.pool.allocate(k) for k in visitors])
        self.assertIsNone(self.pool.allocate(ws.digest("forged")))
        self.assertEqual(self.pool.allocate(ws.digest("owner")), ws.OWNER_CONTAINER)
        self.compose.assert_not_called()

    def test_existing_requests_never_wait_for_another_docker_start(self):
        visitor = ws.digest("existing")
        name = self.pool.allocate(visitor, create=True)
        starting, finish = threading.Event(), threading.Event()

        def hold(*args):
            starting.set()
            self.assertTrue(finish.wait(4))

        self.compose.side_effect = hold
        with ThreadPoolExecutor(2) as workers:
            warm = workers.submit(self.pool.warm_one)
            try:
                self.assertTrue(starting.wait(2))
                self.assertEqual(workers.submit(self.pool.allocate, visitor).result(timeout=1), name)
            finally:
                finish.set()
            warm.result()

    def test_failed_start_never_assigns_workspace(self):
        self.compose.side_effect = RuntimeError("docker unavailable")
        with self.assertRaises(RuntimeError):
            self.pool.warm_one()
        self.assertFalse(self.pool.ready or self.pool.busy)
        self.compose.side_effect = None
        self.assertTrue(self.pool.warm_one())
        self.assertEqual(len(self.pool.ready), 1)

    def test_capacity_never_reassigns_claimed_volumes(self):
        visitors = [ws.digest(str(i)) for i in ws.SLOTS]
        names = [self.pool.allocate(key, create=True) for key in visitors]
        self.assertFalse(self.pool.warm_one())
        new = ws.digest("another")
        with self.assertRaises(RuntimeError):
            self.pool.allocate(new, create=True)
        self.pool.db.execute("UPDATE guests SET seen=0 WHERE visitor=?", (visitors[0],))
        self.pool.db.commit()
        self.assertNotIn(self.pool.allocate(new, create=True), names)
        self.pool.db.execute("UPDATE guests SET seen=0 WHERE visitor=?", (visitors[1],))
        self.pool.db.commit()
        self.assertEqual(self.pool.allocate(visitors[0]), names[0])
        self.assertFalse(any("--volumes" in call.args for call in self.compose.mock_calls))


if __name__ == "__main__":
    unittest.main()
