"""Convenience entry point: ``uv run python main.py``."""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("tripmind.main:app", host="127.0.0.1", port=8000)
