from fastapi import HTTPException, status

class UnauthorizedException(HTTPException):
    def __init__(self, detail: str = "Invalid or expired authentication credentials"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"}
        )

class ForbiddenException(HTTPException):
    def __init__(self, detail: str = "You do not have administrative permission to perform this action"):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail
        )

class NotFoundException(HTTPException):
    def __init__(self, resource: str = "Resource", identifier: str = ""):
        detail = f"{resource} '{identifier}' not found" if identifier else f"{resource} not found"
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail
        )

class BadRequestException(HTTPException):
    def __init__(self, detail: str = "Bad request"):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail
        )

class ConflictException(HTTPException):
    def __init__(self, detail: str = "Conflict detected with existing record"):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail
        )

class UpstreamDatabaseException(HTTPException):
    """The change could not be written to (or read from) the Supabase database."""
    def __init__(self, detail: str = "The database could not be updated. Please try again."):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail
        )


class EmailDeliveryException(HTTPException):
    """The email provider did not accept the message for sending."""
    def __init__(self, detail: str = "The email could not be sent. Please try again."):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail
        )
