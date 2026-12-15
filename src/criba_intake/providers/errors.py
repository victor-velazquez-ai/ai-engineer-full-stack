class ProviderError(Exception):
    """Base para fallos sanitizados del proveedor."""


class ProviderTimeout(ProviderError):
    pass


class ProviderUnavailable(ProviderError):
    pass


class ProviderQuotaExceeded(ProviderUnavailable):
    pass


class ProviderBadResponse(ProviderError):
    pass
