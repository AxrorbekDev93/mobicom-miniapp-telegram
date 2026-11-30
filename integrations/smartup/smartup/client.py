from .errors import ValidationIssue
"""Read-only Biruni transport. This release cannot perform any remote write."""
from urllib.parse import urlsplit
import requests
import re
from django.conf import settings
from .errors import (SmartupUnavailable, TemporarySmartupError, MappingError, InvalidPayloadError,
                     ProtocolError, SessionExpired, WriteNotReady, UnknownWriteResult,
                     AuthenticationResponseError, SessionConfigurationError)
from .diagnostics import response_metadata
from .protocol import (ADD_FORM, PRODUCT_FORM, ARCHIVE_FORM, DETAIL_FORM, PRODUCT_COLUMNS,
                       DETAIL_COLUMNS, SmartupActionResolver, model_envelope, rows,
                       table_response, exact_id_filter, exact_product)


class SmartupSessionProvider:
    def __init__(self):
        self.runtime_cookie = ""
        self.runtime_user_id = ""
        self.runtime_filial_id = ""

    def set_cookie(self, cookie):
        if not isinstance(cookie, str) or not cookie:
            raise SessionConfigurationError()
        if cookie.startswith("JSESSIONID="):
            cookie = cookie[len("JSESSIONID="):]
        if not re.fullmatch(r'[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]+', cookie):
            raise SessionConfigurationError()
        self.runtime_cookie = cookie

    def clear_cookie(self):
        self.runtime_cookie = ""

    def headers(self):
        cookie = self.runtime_cookie or getattr(settings, "SMARTUP_SESSION_COOKIE", "")
        user = getattr(settings, "SMARTUP_HEADER_USER_ID", "") or self.runtime_user_id
        filial = getattr(settings, "SMARTUP_HEADER_FILIAL_ID", "") or self.runtime_filial_id

        if not cookie or not user or not filial:
            raise SessionConfigurationError()

        if cookie.startswith("JSESSIONID="):
            cookie = cookie[len("JSESSIONID="):]

        self.set_cookie(cookie)

        values = {
            "Content-Type": "application/json",
            "Cookie": "JSESSIONID=" + self.runtime_cookie,
            "user_id": str(user),
            "filial_id": str(filial),
            "project_code": settings.SMARTUP_PROJECT_CODE,
            "lang_code": settings.SMARTUP_LANG_CODE,
        }

        if any("\r" in v or "\n" in v for v in values.values()):
            raise SessionConfigurationError()

        return values


class SmartupBiruniClient:
    READ_PATHS = {
        "/b" + ADD_FORM + action for action in ["&model", "&table_room", "&table_user", "&table_person", "&next_step", "&products", "&find_extra_data"]
    } | {"/b" + PRODUCT_FORM + action for action in ["&model", "&price_types", "&get_products"]} | {
        "/b/deal/deal_list&table", "/b" + ARCHIVE_FORM + "&model", "/b" + ARCHIVE_FORM + "&table", "/b" + DETAIL_FORM + "&model"}

    READ_PATHS = READ_PATHS | {'/b/deal/deal_delete_list&model',
        '/b/deal/deal_delete_list&table', '/b/deal/deleted_deal_view+x&model'}

    READ_PATHS = READ_PATHS | {'/b/deal/room_legal_person_list+attach&table'}

    def __init__(self, session_provider=None, transport=None, diagnostic_sink=None):
        self.session_provider = session_provider or SmartupSessionProvider()
        self.transport = transport or requests.Session()
        # Avoid env proxies/netrc adding unexpected credentials or destinations.
        if isinstance(self.transport, requests.Session):
            self.transport.trust_env = False
        self.resolver = SmartupActionResolver()
        self.diagnostic_sink = diagnostic_sink
        self.authenticated_identity = None

    def login(self):
        self.authenticated_identity = None
        self.session_provider.clear_cookie()
        username = getattr(settings, "SMARTUP_USERNAME", "")
        password = getattr(settings, "SMARTUP_PASSWORD", "")

        if not username or not password:
            raise SessionConfigurationError()

        base = settings.SMARTUP_BASE_URL.rstrip("/")
        parsed = urlsplit(base)

        if (parsed.scheme != "https"
                or parsed.netloc != "aksessuar.smartup.one"
                or parsed.path
                or parsed.query
                or parsed.fragment):
            raise ProtocolError()

        try:
            response = self.transport.post(
                base + "/b/anor/s$logon",
                data={
                    "login": username,
                    "password": password,
                },
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept-Encoding": "identity",
                },
                timeout=(5, 15),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise SmartupUnavailable() from None

        if response.status_code != 200:
            raise AuthenticationResponseError()

        cookie = self.transport.cookies.get("JSESSIONID")
        if not cookie:
            raise AuthenticationResponseError()

        self.session_provider.set_cookie(cookie)
        try:
            response = self.transport.post(base + "/b/anor/m$session", headers={
                "Cookie": "JSESSIONID=" + self.session_provider.runtime_cookie,
                "X-Requested-With": "XMLHttpRequest", "Accept-Encoding": "identity"},
                timeout=(5, 15), allow_redirects=False)
            if response.status_code != 200:
                raise AuthenticationResponseError()
            data = response.json()
            user_id = str(data["user"]["user_id"])
            menus = [m for m in data["menus"] if m.get("project_code") == settings.SMARTUP_PROJECT_CODE]
            expected_filial = str(getattr(settings, "SMARTUP_EXPECTED_FILIAL_ID", ""))
            configured = str(getattr(settings, "SMARTUP_HEADER_FILIAL_ID", ""))
            if configured and expected_filial and configured != expected_filial:
                raise SessionConfigurationError()
            configured = expected_filial or configured
            filials = {str(m["filial_id"]) for m in menus}
            if configured:
                if configured not in filials:
                    raise SessionConfigurationError()
                filial_id = configured
            elif len(filials) == 1:
                filial_id = next(iter(filials))
            else:
                raise SessionConfigurationError()
            if not user_id.isdigit() or not filial_id.isdigit():
                raise SessionConfigurationError()
            configured_user = str(getattr(settings, "SMARTUP_HEADER_USER_ID", ""))
            if configured_user and configured_user != user_id:
                self.session_provider.clear_cookie()
                raise SessionConfigurationError()
            identity = {"user_id": user_id, "name": str(data["user"].get("name", "")),
                        "filial_id": filial_id, "project_code": settings.SMARTUP_PROJECT_CODE}
            if getattr(settings, "SMARTUP_EXPECTED_USER_ID", "") or expected_filial:
                from .identity import validate_identity
                try:
                    validate_identity(identity)
                except Exception:
                    self.session_provider.clear_cookie()
                    raise
            self.authenticated_identity = identity
            self.session_provider.runtime_user_id = user_id
            self.session_provider.runtime_filial_id = filial_id
        except requests.RequestException:
            raise SmartupUnavailable() from None
        except (KeyError, TypeError, ValueError):
            raise AuthenticationResponseError() from None
        return True

    def validate_automation_identity(self, *, room_id=None):
        from .identity import validate_identity, expected_identity
        expected_identity()
        if self.authenticated_identity is None:
            self.login()
        return validate_identity(self.authenticated_identity, room_id=room_id)

    def refresh_automation_identity(self, *, room_id, representative_id=None):
        # Re-authenticate using the configured account before reserving a write.
        # A copied browser cookie/header cannot establish automation identity.
        self.login()
        self.validate_automation_identity(room_id=room_id)
        _, model = self.get_add_model()
        allowed = model.get("room_ids")
        if not isinstance(allowed, list) or str(room_id) not in set(map(str, allowed)):
            from .errors import ValidationIssue
            raise ValidationIssue("session_room_not_allowed")
        if representative_id is not None and model.get("user_id") and str(model["user_id"]) != str(representative_id):
            from .errors import ValidationIssue
            raise ValidationIssue("session_representative_locked")
        return {**self.authenticated_identity, "allowed_room_ids": allowed}

    def _read_once(self, path, payload):
        if path not in self.READ_PATHS:
            raise ProtocolError()

        base = settings.SMARTUP_BASE_URL.rstrip("/")
        parsed = urlsplit(base)

        if (parsed.scheme != "https"
                or parsed.netloc != "aksessuar.smartup.one"
                or parsed.path
                or parsed.query
                or parsed.fragment):
            raise ProtocolError()

        headers = self.session_provider.headers()

        try:
            response = self.transport.post(
                base + path,
                json=payload,
                headers=headers,
                timeout=(5, 15),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise SmartupUnavailable() from None

        try:
            data = response.json()
            json_ok = True
        except (ValueError, TypeError):
            data = None
            json_ok = False

        if self.diagnostic_sink is not None:
            try:
                self.diagnostic_sink(
                    path,
                    response_metadata(response, headers, base, data, json_ok)
                )
            except Exception:
                pass

        if response.status_code in [301, 302, 303, 307, 308, 401, 403]:
            raise AuthenticationResponseError()

        if response.status_code == 429 or response.status_code >= 500:
            raise SmartupUnavailable()

        if response.status_code != 200:
            raise ProtocolError()

        if json_ok:
            return data

        if "text/html" in response.headers.get("Content-Type", "").lower():
            raise AuthenticationResponseError()

        raise ProtocolError()

    def _read(self, path, payload):
        try:
            return self._read_once(path, payload)

        except (AuthenticationResponseError, SessionConfigurationError):
            # Faqat READ request uchun:
            # session yo'q/tugagan bo'lsa bir marta login qilib qayta o'qiymiz.
            if not (getattr(settings, "SMARTUP_USERNAME", "") and getattr(settings, "SMARTUP_PASSWORD", "")):
                raise
            self.session_provider.clear_cookie()
            self.login()
            return self._read_once(path, payload)

    def get_add_model(self):
        return model_envelope(self._read("/b" + ADD_FORM + "&model", {}), ADD_FORM)

    def health_check(self):
        self.get_add_model()
        return True

    def _search(self, action, columns, filters, context=None):
        body = {"p": {"column": columns, "filter": filters, "sort": [], "offset": 0, "limit": 20}}
        if context is not None:
            body["d"] = context
        return table_response(self._read("/b" + ADD_FORM + "&" + action, body), columns)

    def search_workplace(self, room_id):
        return self._search("table_room", ["room_id", "name", "order_no", "min_order_amount"], ["room_id", "=", str(room_id)], {"room_name": ""})

    def search_representative(self, user_id, room_id):
        return self._search("table_user", ["user_id", "name"], ["user_id", "=", str(user_id)], {"room_id": str(room_id), "user_name": ""})

    def search_customer(self, person_id, room_id):
        return self._search("table_person", ["person_id", "name", "inn"], ["person_id", "=", str(person_id)], {"room_id": str(room_id), "person_name": ""})

    def search_unattached_customer(self, person_id, room_id):
        # Captured READ-only attachment picker; NEVER invokes the attach action.
        path='/b/deal/room_legal_person_list+attach&table'
        columns=['person_id','name','short_name','code']
        return table_response(self._read(path,{'p':{'column':columns,'filter':['person_id','=',str(person_id)],
            'sort':[],'offset':0,'limit':2},'d':{'room_id':str(room_id)}}),columns)

    def get_next_step(self, payload):
        result = self._read("/b" + ADD_FORM + "&next_step", payload)
        if not isinstance(result, dict):
            raise ProtocolError()
        return result

    def get_price_types(self, *, room_id, person_id, warehouse_id):
        result = self._read("/b" + PRODUCT_FORM + "&price_types", {
            "room_id": room_id, "person_id": person_id, "warehouse_id": warehouse_id, "ignore_ids": []})
        return rows(result, ["id", "name", "currency_id", "with_card", "margin_disabled"])

    def get_products(self, **payload):
        required = {"deal_id", "room_id", "person_id", "warehouse_id", "price_type_id", "similar_product_id",
                    "inn_product_type_id", "delivery_date", "split_card", "ignore_ids", "ignore_balance"}
        if set(payload) != required:
            raise ProtocolError()
        result = self._read("/b" + PRODUCT_FORM + "&get_products", payload)
        if not isinstance(result, list):
            raise ProtocolError()
        # Live read 2026-09-26 omits the last field; frontend resets it to null.
        result = [row + [None] if isinstance(row, list) and len(row) == len(PRODUCT_COLUMNS) - 1 else row
                  for row in result]
        return rows(result, PRODUCT_COLUMNS)

    def resolve_product_by_code(self, products, code):
        return exact_product(products, code)

    def build_order_payload(self, *args, **kwargs):
        from .payload import build_order_payload
        return build_order_payload(*args, **kwargs)

    def find_extra_data(self, payload):
        from .payload import number
        data = {
            "room_id": payload["room_id"], "person_id": payload["person_id"],
            "date": payload["deal_date"], "delivery_date": payload["delivery_date"],
            "currency_id": payload["currency_ids"][0], "warehouse_ids": payload["warehouses"],
            "product_ids": payload["product_ids"], "price_type_ids": payload["price_types"],
            "quants": payload["quants"],
            "amounts": [str(number(q) * number(p)) for q, p in zip(payload["quants"], payload["prices"])],
            "action_banned": "N", "ignore_product_ids": [],
        }
        result = self._read("/b" + ADD_FORM + "&find_extra_data", data)
        if not isinstance(result, dict) or any(not isinstance(result.get(k), list) for k in ("actions", "overloads")):
            raise ProtocolError()
        return result

    def resolve_save_action(self, metadata):
        return self.resolver.resolve(metadata, "save")

    def save_order(self, payload, metadata):
        from .payload import validate_parallel_arrays
        validate_parallel_arrays(payload)
        endpoint = self.resolve_save_action(metadata)
        if settings.SMARTUP_WRITE_ENABLED:
            # Phase two has no write transport. A flag alone cannot unlock $save.
            raise WriteNotReady()
        return {"dry_run": True, "endpoint": endpoint, "payload": payload}

    def get_archive_model(self):
        return model_envelope(self._read("/b" + ARCHIVE_FORM + "&model", {}), ARCHIVE_FORM)

    def find_archive_order_by_id(self, deal_id):
        columns = ["deal_id"]
        result = table_response(self._read("/b" + ARCHIVE_FORM + "&table", {
            "p": {"column": columns, "filter": exact_id_filter(deal_id),
                  "sort": [], "offset": 0, "limit": 2}}), columns)
        if result["count"] == 0 and not result["rows"]:
            return None
        if result["count"] != 1 or len(result["rows"]) != 1 or str(result["rows"][0]["deal_id"]) != str(deal_id):
            raise ProtocolError()
        return result["rows"][0]

    def find_live_order_by_id(self, deal_id):
        columns = ["deal_id"]
        result = table_response(self._read("/b/deal/deal_list&table", {
            "p": {"column": columns, "filter": exact_id_filter(deal_id),
                  "sort": [], "offset": 0, "limit": 2}}), columns)
        if result["count"] == 0 and not result["rows"]:
            return None
        if result["count"] != 1 or len(result["rows"]) != 1 or str(result["rows"][0]["deal_id"]) != str(deal_id):
            raise ProtocolError()
        return result["rows"][0]

    def get_deleted_model(self):
        return model_envelope(self._read('/b/deal/deal_delete_list&model', {}), '/deal/deal_delete_list')

    def find_deleted_order_by_id(self, deal_id):
        result = table_response(self._read('/b/deal/deal_delete_list&table', {
            'p': {'column': ['deal_id'], 'filter': exact_id_filter(deal_id),
                  'sort': [], 'offset': 0, 'limit': 2}}), ['deal_id'])
        if result['count'] == 0 and not result['rows']:
            return None
        if result['count'] != 1 or len(result['rows']) != 1 or str(result['rows'][0]['deal_id']) != str(deal_id):
            raise ProtocolError()
        return result['rows'][0]

    def get_deleted_order_detail(self, deal_id):
        from .protocol import matrix
        exact_id_filter(deal_id)
        form = '/deal/deleted_deal_view+x'
        _, model = model_envelope(self._read('/b' + form + '&model', {'deal_id': str(deal_id)}), form)
        if not isinstance(model.get('deal_data'), dict):
            raise ProtocolError()
        header = dict(model['deal_data'])
        if 'deal_id' in header and str(header['deal_id']) != str(deal_id):
            raise ProtocolError()
        header['deal_id'] = str(deal_id)  # established by exact deleted-list lookup
        for field in ('room_id', 'person_id', 'current_state'):
            if field in model:
                header[field] = model[field]
        products = matrix(model.get('products'), [
            'product_id', 'price_type_id', 'price', 'delivery_quant', 'return_quant',
            'sold_quant', 'margin_kind', 'margin', 'name', 'warehouse', 'price_type',
            'currency_id', 'card', 'region_id', 'producer_id'])
        return {'deal_data': header, 'products': products}

    def find_order_by_note(self, note):
        # Exact correlation in both current and archive lists; every result set
        # must be complete and unambiguous. No latest-order heuristic.
        if not isinstance(note, str) or not note.startswith("Mini App | ORD-"):
            raise ProtocolError()
        candidates = set()
        for form in ("/deal/deal_list", ARCHIVE_FORM):
            columns = ["deal_id"]
            result = table_response(self._read("/b" + form + "&table", {
                "p": {"column": columns, "filter": ["note", "=", note],
                      "sort": [], "offset": 0, "limit": 2}}), columns)
            if result["count"] != len(result["rows"]) or result["count"] > 1:
                raise ValidationIssue("remote_lookup_ambiguous")
            for row in result["rows"]:
                exact_id_filter(row["deal_id"])
                candidates.add(str(row["deal_id"]))
        if len(candidates) > 1:
            raise ValidationIssue("remote_lookup_ambiguous")
        return next(iter(candidates)) if candidates else None

    def find_order_for_payload(self, payload):
        """Complete customer/store/day search, then exact immutable evidence match.

        Smartup puts the Mini App correlation in note history, not list.note.
        Never select the most recent row or accept a truncated candidate set.
        """
        from .verification import verify_detail
        candidates = set()
        filters = ["and", [["person_id", "=", payload["person_id"]],
                           ["room_id", "=", payload["room_id"]],
                           ["deal_date", "=", payload["deal_date"][:10]]]]
        for form in ("/deal/deal_list", ARCHIVE_FORM):
            result = table_response(self._read("/b" + form + "&table", {
                "p": {"column": ["deal_id"], "filter": filters,
                      "sort": [], "offset": 0, "limit": 200}}), ["deal_id"])
            if result["count"] != len(result["rows"]) or result["count"] > 200:
                raise ValidationIssue("remote_lookup_ambiguous")
            for row in result["rows"]:
                exact_id_filter(row["deal_id"])
                candidates.add(str(row["deal_id"]))
        matches = []
        for deal_id in candidates:
            detail = self.get_order_detail(deal_id)
            if detail.get("services_present"):
                continue
            try:
                verify_detail(deal_id, detail, payload,
                    quantity_field=getattr(settings, "SMARTUP_CONFIRM_QUANTITY_FIELD", ""))
            except ValidationIssue as exc:
                if exc.code != "remote_order_mismatch":
                    raise
                continue
            matches.append(deal_id)
        if len(matches) > 1:
            raise ValidationIssue("remote_lookup_ambiguous")
        return matches[0] if matches else None

    def get_order_detail(self, deal_id):
        exact_id_filter(deal_id)
        _, model = model_envelope(self._read("/b" + DETAIL_FORM + "&model", {"deal_id": str(deal_id)}), DETAIL_FORM)
        if not isinstance(model.get("deal_data"), dict):
            raise ProtocolError()
        products = rows(model.get("products"), DETAIL_COLUMNS)
        header = dict(model["deal_data"])
        echoed = "deal_id" in header
        if echoed and str(header["deal_id"]) != str(deal_id):
            raise ProtocolError()
        # The captured detail model does not echo deal_id. Caller must use exact
        # archive lookup to establish identity before trusting this request ID.
        header.setdefault("deal_id", str(deal_id))
        for remote, canonical in (("room_id", "room_id"), ("person_id", "person_id"),
                                  ("agent_id", "user_id"), ("current_state", "state"), ("note", "note")):
            if remote in model:
                if canonical in header and str(header[canonical]) != str(model[remote]):
                    raise ProtocolError()
                header[canonical] = model[remote]
        if "round_value" in model and not model.get("services"):
            from .payload import number
            from decimal import Decimal, ROUND_HALF_UP
            precision = int(model["round_value"])
            if not 0 <= precision <= 6:
                raise ProtocolError()
            if len({str(p["currency_id"]) for p in products}) <= 1:
                quantum = Decimal(1).scaleb(-precision)
                total = Decimal(0)
                for p in products:
                    amount = (number(p["sold_quant"]) * number(p["price"])).quantize(quantum, rounding=ROUND_HALF_UP)
                    if p["margin_kind"] == "A":
                        margin = number(p["sold_quant"]) * number(p["margin"] or 0)
                    elif p["margin_kind"] in ("P", ""):
                        margin = amount * number(p["margin"] or 0) / 100
                    else:
                        raise ProtocolError()
                    total += amount + margin.quantize(quantum, rounding=ROUND_HALF_UP)
                header["total_amount"] = str(total)
        from .protocol import matrix
        notes = matrix(model.get("notes", []), ["note_id", "user_id", "user_name", "note_time", "note"])
        return {"deal_data": header, "products": products, "identity_echoed": echoed, "order_notes": notes,
                "raw_deal_data": model["deal_data"], "services_present": bool(model.get("services"))}


class StubSmartupClient:
    """Kept for offline compatibility with stage-one callers and tests."""
    def health_check(self):
        raise SmartupUnavailable()

    def find_customer(self, *, external_reference):
        raise SmartupUnavailable()

    def find_product(self, *, external_reference):
        raise SmartupUnavailable()

    def create_order(self, *, payload, external_reference):
        raise SmartupUnavailable()

    def find_order_by_external_reference(self, *, external_reference):
        raise SmartupUnavailable()

    def get_archived_order(self, *, smartup_order_id):
        raise SmartupUnavailable()


class SmartupArchiveClient(SmartupBiruniClient):
    """Connector 2's transport capability excludes add/finalize/restore routes."""
    READ_PATHS = {
        '/b/deal/deal_list&table', '/b/deal/deal_his_list&model',
        '/b/deal/deal_his_list&table', '/b/deal/deal_view+x&model',
        '/b/deal/deal_delete_list&model', '/b/deal/deal_delete_list&table',
        '/b/deal/deleted_deal_view+x&model',
    }
