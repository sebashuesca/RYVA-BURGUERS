"""Dependencias de autorización de Admin API."""

from _common.auth import require_roles

# RBAC estricto en servidor: todas las rutas administrativas exigen rol ADMIN.
require_admin = require_roles("ADMIN")
