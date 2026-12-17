"""RBAC del KDS: quién ve la cola y quién mueve cada estado."""

from _common.auth import require_roles

# Ver la cola y el stream: cocina, caja (para entregar) y administración.
require_queue_viewer = require_roles("KITCHEN", "CASHIER", "ADMIN")
# Cocinar (PREPARING/READY): solo cocina y administración.
require_cook = require_roles("KITCHEN", "ADMIN")
# Entregar al cliente (DELIVERED): cocina, caja y administración.
require_deliverer = require_roles("KITCHEN", "CASHIER", "ADMIN")
