"""The tool web app."""
from flask import Flask

app = Flask(__name__)


@app.get("/items")
def items():
    """List items."""
    return []
