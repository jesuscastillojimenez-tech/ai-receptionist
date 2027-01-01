"""Precios APROXIMADOS por millón de tokens (USD) para estimar el gasto en `uso_ia.costo_usd`.

Es una estimación: los precios cambian y la factura real manda. En el plan gratis de Gemini el costo real es $0; aquí
se anota lo que costaría con el plan de pago, para saber cuánto gastaría un cliente real.
- Claude Haiku 5.5: $0.10 entrada / $0.50 salida (prompts de hasta 100 mil tokens); leer de la caché cuesta 0.1x la
  entrada y escribir en ella 1.25x.
- Gemini: precios aproximados de la familia Flash / Flash-Lite; revisar en ai.google.dev/pricing.
"""

PRECIOS = {
    # modelo (o prefijo): (entrada, cache_lectura, salida)
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "gemini-flash-lite": (0.10, 0.01, 0.40),
    "gemini-flash": (0.30, 0.03, 2.50),
    "gemini-pro": (1.25, 0.125, 10.00),
}
ESCRITURA_CACHE_CLAUDE = 1.25  # Multiplicador sobre la entrada (caché de 5 minutos)


def precios_de(modelo: str) -> tuple[float, float, float]:
    m = (modelo or "").lower()
    if m in PRECIOS:
        return PRECIOS[m]
    if m.startswith("gemini"):
        if "lite" in m:
            return PRECIOS["gemini-flash-lite"]
        if "pro" in m:
            return PRECIOS["gemini-pro"]
        return PRECIOS["gemini-flash"]
    for nombre in ("haiku", "sonnet", "opus"):
        if nombre in m:
            return PRECIOS[f"claude-{nombre}-5-5"]
    return PRECIOS["gemini-flash"]


def estimar(modelo: str, entrada: int, cache: int, salida: int, escritura_cache: int = 0) -> float:
    """Costo en USD. `entrada` no incluye `cache` (lo leído de la caché) ni `escritura_cache`."""
    p_entrada, p_cache, p_salida = precios_de(modelo)
    total = (entrada * p_entrada + cache * p_cache + escritura_cache * p_entrada * ESCRITURA_CACHE_CLAUDE
             + salida * p_salida) / 1_000_000
    return round(total, 6)
