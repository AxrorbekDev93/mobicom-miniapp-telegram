class SmartupUnavailable(Exception):
    pass


class SessionExpired(SmartupUnavailable):
    pass


class TemporarySmartupError(Exception):
    pass


class MappingError(Exception):
    pass


class InvalidPayloadError(Exception):
    pass


class ProtocolError(InvalidPayloadError):
    pass


class ValidationIssue(MappingError):
    def __init__(self, code, report=None):
        self.code = code
        self.report = report or {}
        super().__init__(code)


class WriteNotReady(InvalidPayloadError):
    pass


class UnknownWriteResult(Exception):
    """An attempted write may have committed. Never automatically resend."""
    pass


class AuthenticationResponseError(SmartupUnavailable):
    """HTTP authentication/access response; does not prove session expiration."""
    pass


class SessionConfigurationError(SmartupUnavailable):
    """Missing or malformed local session input, before any HTTP request."""
    pass
