"""Arranque de identity: una configuración de IP del cliente inválida impide servir tráfico."""

from contextlib import asynccontextmanager
import os

from fastapi import FastAPI

from .services.client_ip import load_client_ip_config


@asynccontextmanager
async def identity_lifespan(_app: FastAPI):
    # Falla aquí => uvicorn sale y Cloud Run mantiene la revisión anterior (nada de límite de login evadible).
    load_client_ip_config(
        os.getenv("CLIENT_IP_HEADER"), os.getenv("TRUSTED_PROXY_HOPS"), os.getenv("TRUSTED_PROXY_CIDRS")
    )
    yield