# Installation

## Requirements

- **Python 3.12+**
- **SurrealDB 1.0+** (running locally or remotely)

## Install from PyPI

```bash
pip install surdantic
```

Or with uv:

```bash
uv add surdantic
```

## Install from Source

```bash
git clone https://github.com/your-username/surdantic.git
cd surdantic
pip install -e ".[dev]"
```

## Start SurrealDB

You need a running SurrealDB instance. The easiest way is with Docker:

```bash
docker run --rm -p 8000:8000 surrealdb/surrealdb:latest start \
    --user root --pass root memory
```

Or install SurrealDB directly:

```bash
# macOS
brew install surrealdb/tap/surreal

# Linux
curl -sSf https://install.surrealdb.com | sh

# Start the server
surreal start --user root --pass root memory
```

## Verify Installation

```python
from surdantic import Surdantic, Model

app = Surdantic(
    surreal_url="ws://localhost:8000/rpc",
    surreal_namespace="test",
    surreal_database="test",
)

class Hello(Model):
    message: str

app.register(Hello)
print("Surdantic is ready!")
```

## Next Steps

Continue to the [Quick Start Guide](quickstart.md) to build your first app.
