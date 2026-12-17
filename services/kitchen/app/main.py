from _common.health import create_service_app

from .routers import stream, tickets
from .workers.lifespan import kitchen_lifespan

app = create_service_app(
    service_name="kitchen",
    description="KDS: cola FIFO de pedidos listos para cocinar y avance ACCEPTED -> PREPARING -> READY -> DELIVERED.",
    root_path="/api/kitchen",
    lifespan=kitchen_lifespan,
)
app.include_router(tickets.router)
app.include_router(stream.router)
