class UserError(Exception):
    """A problem the operator can fix. `code` is the process exit status."""

    def __init__(self, message: str, code: int = 4) -> None:
        super().__init__(message)
        self.code = code
