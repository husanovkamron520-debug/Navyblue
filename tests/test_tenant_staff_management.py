import unittest
from urllib.parse import parse_qs, urlparse

import supply_chain_tenants


class TenantStaffManagementTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.actor_role = "owner"
        self.members = [
            {"company_id": "11111111-1111-4111-8111-111111111111",
             "telegram_user_id": 101, "role": "owner", "status": "active"},
            {"company_id": "11111111-1111-4111-8111-111111111111",
             "telegram_user_id": 202, "role": "sales", "status": "active"},
        ]

        def db_request(method, path, payload=None):
            self.calls.append((method, path, payload))
            if path.startswith("sc_company_members?"):
                return [dict(row) for row in self.members]
            if path == "rpc/sc_update_company_member_role":
                return None
            if path == "rpc/sc_set_company_member_status":
                return None
            return []

        self.store = supply_chain_tenants.TenantStore(db_request)
        self.store.membership = lambda company_id, actor_id: (
            {"role": self.actor_role} if actor_id == 101 else None
        )

    def test_member_list_is_company_scoped_and_minimal(self):
        rows = self.store.list_company_members(
            "11111111-1111-4111-8111-111111111111", 101)
        self.assertEqual(len(rows), 2)
        method, path, _ = self.calls[-1]
        self.assertEqual(method, "GET")
        self.assertIn("company_id=eq.", path)
        self.assertIn("telegram_user_id%2Crole%2Cstatus%2Cjoined_at", path)

    def test_non_admin_cannot_list_staff(self):
        self.actor_role = "sales"
        with self.assertRaises(supply_chain_tenants.PermissionDenied):
            self.store.list_company_members(
                "11111111-1111-4111-8111-111111111111", 101)

    def test_role_update_calls_guarded_rpc(self):
        self.store.update_company_member_role(
            "11111111-1111-4111-8111-111111111111", 101, 202, "sales")
        self.assertEqual(self.calls[-1][1], "rpc/sc_update_company_member_role")
        self.assertEqual(self.calls[-1][2]["p_target_telegram_id"], 202)

    def test_owner_role_cannot_be_assigned(self):
        with self.assertRaises(ValueError):
            self.store.update_company_member_role(
                "11111111-1111-4111-8111-111111111111", 101, 202, "owner")

    def test_invalid_member_status_rejected(self):
        with self.assertRaises(ValueError):
            self.store.set_company_member_status(
                "11111111-1111-4111-8111-111111111111", 101, 202, "deleted")


if __name__ == "__main__":
    unittest.main()
