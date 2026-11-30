class SmartupError(Exception):
    pass


class SmartupConfigError(SmartupError):
    pass


class SmartupAuthenticationError(SmartupError):
    pass


class SmartupCustomerNotFound(SmartupError):
    pass


class SmartupCustomerAmbiguous(SmartupError):
    pass


class SmartupCustomerMismatch(SmartupError):
    pass
