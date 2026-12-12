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
            db.execute("INSERT INTO guests(id,slot,seen,visitor) VALUES(?,1,0,NULL)", (ws.digest("old spare"),))
            db.commit()
            again = ws.WorkspacePool(":memory:", ws.digest("owner"))
            self.assertEqual(again.allocate(key), ws.name_for(key))
            self.assertTrue(again.reclaim_one())
            self.assertEqual(db.execute("SELECT slot FROM guests WHERE visitor IS NULL").fetchone(), (None,))
            self.assertFalse(any("--volumes" in call.args for call in self.compose.mock_calls))

    def test_on_demand_assignments_are_unique_and_repeat_without_docker(self):
        self.compose.assert_not_called()
        visitors = [ws.digest("one"), ws.digest("two")]
        with ThreadPoolExecutor(2) as workers:
            names = list(workers.map(lambda k: self.pool.allocate(k, create=True), visitors))
        self.assertEqual(len(set(names)), 2)
        self.assertEqual(self.compose.call_count, 2)
        self.compose.reset_mock()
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
            cold = workers.submit(self.pool.allocate, ws.digest("second"), True)
            try:
                self.assertTrue(starting.wait(2))
                self.assertEqual(workers.submit(self.pool.allocate, visitor).result(timeout=1), name)
            finally:
                finish.set()
            cold.result()

    def test_failed_start_preserves_storage_binding_for_retry(self):
        key = ws.digest("retry")
        self.compose.side_effect = [RuntimeError("docker unavailable"), None]
        with self.assertRaises(RuntimeError):
            self.pool.allocate(key, create=True)
        self.assertFalse(self.pool.ready or self.pool.busy)
        original = self.compose.call_args_list[0].args[0]
        self.compose.side_effect = None
        self.assertEqual(self.pool.allocate(key), ws.name_for(original))

    def test_simultaneous_first_requests_share_only_the_same_users_worker(self):
        visitor = ws.digest("one")
        with ThreadPoolExecutor(6) as workers:
            names = list(workers.map(lambda _: self.pool.allocate(visitor, create=True), range(6)))
        self.assertEqual(len(set(names)), 1)
        self.compose.assert_called_once()

    def test_reap_only_after_explicit_idle_signal(self):
        key = ws.digest("long-running")
        name = self.pool.allocate(key, create=True)
        with patch.object(ws, "worker_idle", return_value=True) as probe:
            self.assertFalse(self.pool.reclaim_one())
            probe.assert_not_called()
        self.pool.db.execute("UPDATE guests SET seen=0")
        self.pool.db.commit()
        with patch.object(ws, "worker_idle", return_value=False):
            self.assertFalse(self.pool.reclaim_one())
        with patch.object(ws, "worker_idle", return_value=True):
            self.assertTrue(self.pool.reclaim_one())
        self.assertTrue(self.pool.assigned(key))
        self.assertFalse(self.pool.ready)
        self.assertEqual(self.pool.allocate(key), name)
        self.assertFalse(any("--volumes" in c.args for c in self.compose.mock_calls))

    def test_reboot_frees_stopped_slots_but_preserves_data_bindings(self):
        key = ws.digest("returning")
        name = self.pool.allocate(key, create=True)
        with patch.object(ws.subprocess, "check_output", return_value=f"{name} exited Exited (0)"):
            self.pool.refresh()
        self.assertFalse(self.pool.ready)
        self.assertEqual(self.pool._free_slot(), 1)
        self.assertTrue(self.pool.assigned(key))
        self.assertEqual(self.pool.allocate(key), name)

    def test_idle_check_fails_closed_when_probe_unavailable(self):
        with patch.object(ws.subprocess, "run", side_effect=OSError):
            self.assertFalse(ws.worker_idle(ws.digest("job")))
        with patch.object(ws.subprocess, "run", return_value=Mock(returncode=1)):
            self.assertFalse(ws.worker_idle(ws.digest("job")))

    @patch.object(ws, "worker_idle", return_value=True)
    def test_capacity_never_reassigns_claimed_volumes(self, _probe):
        visitors = [ws.digest(str(i)) for i in ws.SLOTS]
        names = [self.pool.allocate(key, create=True) for key in visitors]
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
