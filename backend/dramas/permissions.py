from rest_framework.permissions import BasePermission


class IsAppAdmin(BasePermission):
    """Staff, superuser, or username 'admin'."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (
                user.is_staff
                or user.is_superuser
                or user.username.lower() == 'admin'
            )
        )
