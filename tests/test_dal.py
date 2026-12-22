"""Verify standalone DAL calls, compatibility, and multi-table transaction rollback."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import database
from common import AppError
from dal_pages import (
    a_dal_stores as stores,
    b_dal_users as users,
    c_dal_sessions as sessions,
    d_dal_imports as imports,
    e_dal_locations as locations,
    f_dal_counters as counters,
    g_dal_waves as waves,
    h_dal_wave_items as items,
)
from services import workflows
from services.excel import quantity


class StandaloneDAL(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = database.DB_PATH
        self.old_admin = os.environ.get("KLC_ADMIN_CODE")
        # Work only with a new temporary DB, never a live user database.
        database.DB_PATH = Path(self.temp.name) / "klc.db"
        os.environ["KLC_ADMIN_CODE"] = "test-admin-code-123"
        database.initialize_database()

    def tearDown(self):
        database.DB_PATH = self.original_db
        if self.old_admin is None:
            os.environ.pop("KLC_ADMIN_CODE", None)
        else:
            os.environ["KLC_ADMIN_CODE"] = self.old_admin
        self.temp.cleanup()

    def test_store_crud_without_connection(self):
        self.assertEqual(len(stores.get_store_table()), 43)
        self.assertEqual(stores.get_store(store_number=36)["store_name"], "רמות")
        self.assertIsNone(stores.get_store(999))
        added = stores.insert_new_store(store_number_f=999, store_name_f="בדיקה", store_area_f="צפון")
        self.assertEqual(added["store_number"], 999)
        changed = stores.patch_store_table(store_number=999, store_area="דרום")
        self.assertEqual(changed["store_name"], "בדיקה")
        self.assertEqual(changed["store_area"], "דרום")
        # A second initialization must not overwrite existing data.
        database.initialize_database()
        self.assertEqual(stores.get_store(999)["store_area"], "דרום")
        self.assertTrue(stores.delete_store(999))
        self.assertFalse(stores.delete_store(999))

    def test_users_sessions_independent(self):
        user = users.insert_user("worker", "1234", "worker")
        self.assertEqual(users.get_user(user["id"]), user)
        self.assertNotIn("password_hash", user)
        token = sessions.create_session(user["id"])
        self.assertEqual(sessions.get_session_user(token)["username"], "worker")
        sessions.delete_session(token)
        self.assertIsNone(sessions.get_session_user(token))
        token = sessions.create_session(user["id"])
        workflows.change_user(user["id"], {"code": "7654"})
        self.assertIsNone(sessions.get_session_user(token))
        self.assertTrue(workflows.remove_user(user["id"], user["username"]))

    def test_import_locations_waves_and_items_independent(self):
        self.assertEqual(locations.upsert_locations("daily", [("00123", "A-2")]), 1)
        self.assertEqual(locations.location_for("00123", "daily"), "A-2")
        import_id = imports.insert_import("demo.xlsx", "daily", 1, "digest")
        self.assertEqual(imports.find_digest("digest")["id"], import_id)
        wave = waves.insert_wave(36, "daily")
        self.assertEqual(wave["wave_no"], "36-D-00001")
        self.assertEqual(counters.get_counters()[0]["counter"], 1)
        items.insert_item(wave["id"], {"model": "00123", "mix": "A", "qty": 14}, "daily", "demo.xlsx", import_id)
        self.assertEqual(items.get_items(wave["id"])[0]["location"], "A-2")
        self.assertEqual(imports.get_imports()[0]["percent"], 0)
        self.assertEqual(workflows.save_locations("daily", [("00123", "B-3")]), (1, 1))
        self.assertEqual(items.get_items(wave["id"])[0]["location"], "B-3")
        workflows.remove_location("daily", "00123")
        self.assertEqual(items.get_items(wave["id"])[0]["location"], "")
        workflows.delete_picking_import(import_id)
        self.assertEqual(imports.get_imports(), [])
        self.assertIsNone(waves.get_wave(wave["id"]))

    def test_shared_transaction_rolls_back_all_dals(self):
        with self.assertRaises(RuntimeError):
            with database.get_connection(write=True) as conn:
                stores.insert_new_store(999, "בדיקה", "צפון", conn=conn)
                wave = waves.insert_wave(999, "daily", conn=conn)
                import_id = imports.insert_import("demo.xlsx", "daily", 1, "digest", conn=conn)
                items.insert_item(wave["id"], {"model": "001", "mix": "A", "qty": 1}, "daily", "demo.xlsx", import_id, conn=conn)
                self.assertEqual(items.total_count(wave["id"], conn=conn), 1)
                raise RuntimeError("simulate failure")
        self.assertIsNone(stores.get_store(999))
        self.assertEqual(counters.get_counters(), [])
        self.assertEqual(imports.get_imports(), [])
        self.assertEqual(waves.get_waves({"role": "admin"}), [])
        # SQLite must still be available for a subsequent independent write.
        self.assertEqual(stores.insert_new_store(999, "בדיקה", "צפון")["store_number"], 999)

    def test_failed_wave_does_not_consume_counter(self):
        waves.insert_wave(36, "daily")
        with self.assertRaises(sqlite3.IntegrityError):
            waves.insert_wave(36, "daily")  # one-open-wave index prohibits a duplicate
        self.assertEqual(counters.get_counters()[0]["counter"], 1)

    def test_previous_quantity_and_upload_ui_patches(self):
        for value in [None, "", 0, -1, "bad", "#VALUE!", float("nan")]:
            self.assertEqual(quantity(value), 1)
        self.assertEqual(quantity("14"), 14)
        self.assertEqual(quantity(14.0000000001), 14)
        with self.assertRaises(AppError):
            quantity(1.5)
        js = (Path(__file__).resolve().parents[1] / "static" / "common.js").read_text(encoding="utf-8")
        self.assertIn('locationBox("daily","דוח מיקומים"', js)
        self.assertNotIn('locationBox("melange",', js)


if __name__ == "__main__":
    unittest.main()
