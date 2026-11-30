import os

import requests

from .exceptions import (
    SmartupAuthenticationError,
    SmartupConfigError,
    SmartupCustomerAmbiguous,
    SmartupCustomerMismatch,
    SmartupCustomerNotFound,
)


class SmartupClient:
    ROOM_ID = "1162"

    def __init__(self):
        self.base_url = os.getenv("SMARTUP_BASE_URL", "").rstrip("/")
        self.login_value = os.getenv("SMARTUP_LOGIN", "")
        self.password = os.getenv("SMARTUP_PASSWORD", "")

        if not self.base_url or not self.login_value or not self.password:
            raise SmartupConfigError("Smartup configuration is incomplete")

        self.session = requests.Session()
        self.session.headers.update({
            "X-Requested-With": "XMLHttpRequest",
        })
        self.authenticated = False

    def login(self):
        response = self.session.post(
            f"{self.base_url}/b/anor/s$logon",
            data={
                "login": self.login_value,
                "password": self.password,
            },
            timeout=(5, 20),
        )
        response.raise_for_status()

        if not self.session.cookies:
            raise SmartupAuthenticationError(
                "Smartup login did not create session cookie"
            )

        response = self.session.post(
            f"{self.base_url}/b/anor/m$session",
            timeout=(5, 20),
        )
        response.raise_for_status()

        try:
            data = response.json()
        except ValueError as exc:
            raise SmartupAuthenticationError(
                "Invalid Smartup session response"
            ) from exc

        self.authenticated = True
        return data

    def ensure_login(self):
        if not self.authenticated:
            self.login()

    def find_customer(self, name):
        self.ensure_login()

        name = str(name or "").strip()
        if not name:
            raise SmartupCustomerNotFound(
                "Customer smartup_name is empty"
            )

        payload = {
            "p": {
                "column": ["person_id", "name", "inn"],
                "filter": [],
                "sort": [],
                "offset": 0,
                "limit": 5,
            },
            "d": {
                "person_name": name,
                "room_id": self.ROOM_ID,
            },
        }

        response = self.session.post(
            f"{self.base_url}/b/deal/deal_add+x&table_person",
            json=payload,
            timeout=(5, 20),
        )
        response.raise_for_status()

        data = response.json()
        rows = data.get("data") or []

        if not rows:
            raise SmartupCustomerNotFound(
                f"Smartup customer not found: {name}"
            )

        return [
            {
                "person_id": str(row[0]),
                "name": str(row[1]),
                "inn": str(row[2]) if len(row) > 2 else "",
            }
            for row in rows
        ]

    def verify_customer(self, customer):
        expected_id = str(customer.smartup_id or "").strip()
        search_name = str(customer.smartup_name or "").strip()

        if not expected_id:
            raise SmartupCustomerMismatch(
                "Customer smartup_id is empty"
            )

        # Smartup search works reliably with the person's name part.
        # The final identity check is always done using smartup_id.
        lookup_name = search_name.split("/", 1)[0].strip()

        results = self.find_customer(lookup_name)

        matches = [
            item
            for item in results
            if item["person_id"] == expected_id
        ]

        if len(matches) == 1:
            return matches[0]

        if len(matches) > 1:
            raise SmartupCustomerAmbiguous(
                f"Multiple results matched Smartup ID {expected_id}"
            )

        found = ", ".join(
            f'{item["name"]} [{item["person_id"]}]'
            for item in results
        )

        raise SmartupCustomerMismatch(
            f"Expected Smartup ID {expected_id}; found: {found}"
        )
