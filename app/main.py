from fastapi import FastAPI

app = FastAPI(
    title="Promotion Engine",
    description="Calculate the best valid price for a shopping cart.",
    version="0.1.0",
)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return the service health status."""
    return {"status": "ok"}
