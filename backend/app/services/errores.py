"""Error con código HTTP y texto en español para mostrar (CONTRATOS.md 2: `{"detail": "..."}`)."""


class ErrorAPI(Exception):
    def __init__(self, status: int, detalle: str):
        super().__init__(detalle)
        self.status = status
        self.detalle = detalle
