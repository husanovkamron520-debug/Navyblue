import unittest
from types import SimpleNamespace

import retail_clothing_http


class FakeHandler:
    def __init__(self, role):
        self.context = {
            "company_id": "company-1",
            "user_id": "user-1",
            "role": role,
        }
        self.errors = []

    def _sc_tenant_context(self, permission):
        self.permission = permission
        return self.context

    def _sc_error(self, code, message, status):
        self.errors.append((code, message, status))


class RetailProfilePermissionTests(unittest.TestCase):
    def test_inventory_writer_cannot_enable_retail_profile(self):
        handler = FakeHandler("staff")
        retail_clothing_http.handle_post(
            handler,
            SimpleNamespace(path="/sc-api/v1/retail/profile"),
            db_request=None,
            db_enabled=True,
        )
        self.assertEqual(handler.permission, "inventory.write")
        self.assertEqual(handler.errors[0][0], "forbidden")
        self.assertEqual(handler.errors[0][2], 403)

    def test_unknown_role_cannot_enable_retail_profile(self):
        handler = FakeHandler(" ")
        retail_clothing_http.handle_post(
            handler,
            SimpleNamespace(path="/sc-api/v1/retail/profile"),
            db_request=None,
            db_enabled=True,
        )
        self.assertEqual(handler.errors[0][2], 403)

    def test_owner_passes_profile_role_gate(self):
        handler = FakeHandler("owner")
        # It proceeds beyond the role gate and then fails request validation,
        # proving the owner was not rejected by the role check.
        retail_clothing_http.handle_post(
            handler,
            SimpleNamespace(path="/sc-api/v1/retail/profile"),
            db_request=None,
            db_enabled=True,
        )
        self.assertNotEqual(handler.errors[0][0], "forbidden")
        self.assertNotEqual(handler.errors[0][2], 403)


if __name__ == "__main__":
    unittest.main()
