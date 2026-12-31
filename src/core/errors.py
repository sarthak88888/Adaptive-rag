class UpstreamError(Exception):
    """A provider (Gemini) failed. The message is safe to show to users."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code
