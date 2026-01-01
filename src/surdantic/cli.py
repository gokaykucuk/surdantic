"""CLI interface for Surdantic."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="surdantic",
    help="Surdantic CLI - A Pydantic-first Python framework for SurrealDB",
    add_completion=False,
)
console = Console()


def load_app(app_path: str) -> Any:
    """Load a Surdantic application from a module path.

    Args:
        app_path: Module path in format 'module:app' or 'module'

    Returns:
        Surdantic application instance
    """
    if ":" in app_path:
        module_path, app_name = app_path.rsplit(":", 1)
    else:
        module_path = app_path
        app_name = "app"

    # Add current directory to path
    sys.path.insert(0, str(Path.cwd()))

    try:
        module = importlib.import_module(module_path)
        return getattr(module, app_name)
    except ImportError as e:
        console.print(f"[red]Error importing module '{module_path}': {e}[/red]")
        raise typer.Exit(1)
    except AttributeError:
        console.print(f"[red]App '{app_name}' not found in module '{module_path}'[/red]")
        raise typer.Exit(1)


@app.command()
def run(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
    host: str = typer.Option("0.0.0.0", "--host", "-h", help="Host to bind to"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind to"),
    reload: bool = typer.Option(False, "--reload", "-r", help="Enable auto-reload"),
    workers: int = typer.Option(1, "--workers", "-w", help="Number of workers"),
    log_level: str = typer.Option("info", "--log-level", "-l", help="Log level"),
) -> None:
    """Run the Surdantic application."""
    console.print(f"[green]Starting Surdantic server...[/green]")

    if reload:
        # Use uvicorn's reload mechanism
        import uvicorn

        uvicorn.run(
            app_path,
            host=host,
            port=port,
            reload=reload,
            log_level=log_level.lower(),
        )
    else:
        surdantic_app = load_app(app_path)
        surdantic_app.run(
            host=host,
            port=port,
            reload=reload,
            workers=workers,
            log_level=log_level,
        )


@app.command()
def worker(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
    queues: str = typer.Option(
        "default",
        "--queues", "-q",
        help="Comma-separated list of queues to process"
    ),
    concurrency: int = typer.Option(4, "--concurrency", "-c", help="Number of concurrent workers"),
) -> None:
    """Run background workers."""
    console.print(f"[green]Starting Surdantic worker...[/green]")
    console.print(f"Queues: {queues}")
    console.print(f"Concurrency: {concurrency}")

    surdantic_app = load_app(app_path)

    from surdantic.worker.process import WorkerProcess

    queue_list = [q.strip() for q in queues.split(",")]
    worker_process = WorkerProcess(
        surdantic_app.db,
        surdantic_app.config,
        queues=queue_list,
        concurrency=concurrency,
    )

    worker_process.run()


db_app = typer.Typer(help="Database commands")
app.add_typer(db_app, name="db")


@db_app.command("init")
def db_init(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
) -> None:
    """Initialize the database schema."""
    console.print("[green]Initializing database...[/green]")

    surdantic_app = load_app(app_path)

    async def init_db() -> None:
        await surdantic_app.db.connect()

        # Create tables for all registered models
        from surdantic.model.base import _model_registry

        for table_name, model in _model_registry.all().items():
            console.print(f"Creating table: {table_name}")

            # Create table with schema
            await surdantic_app.db.query(f"DEFINE TABLE {table_name} SCHEMALESS;")

            # Create indexes based on model config
            config = getattr(model, "_config", None)
            if config and config.indexes:
                for idx in config.indexes:
                    fields = idx.get("fields", [])
                    unique = idx.get("unique", False)
                    field_str = ", ".join(fields)
                    idx_name = f"idx_{table_name}_{'_'.join(fields)}"
                    unique_str = "UNIQUE" if unique else ""
                    await surdantic_app.db.query(
                        f"DEFINE INDEX {idx_name} ON {table_name} FIELDS {field_str} {unique_str};"
                    )

            # Create history table if needed
            if config and config.track_history:
                history_table = f"{table_name}_history"
                await surdantic_app.db.query(f"DEFINE TABLE {history_table} SCHEMALESS;")
                await surdantic_app.db.query(
                    f"DEFINE INDEX idx_{history_table}_record ON {history_table} FIELDS record_id;"
                )

        # Initialize job queue table
        await surdantic_app.queue.initialize()

        await surdantic_app.db.disconnect()
        console.print("[green]Database initialized successfully![/green]")

    asyncio.run(init_db())


@db_app.command("migrate")
def db_migrate(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
) -> None:
    """Run database migrations."""
    console.print("[yellow]Migration system not yet implemented.[/yellow]")
    console.print("Use 'surdantic db init' to initialize the schema.")


@db_app.command("seed")
def db_seed(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
    seed_file: str = typer.Option(
        "seeds.py",
        "--file", "-f",
        help="Path to seed file"
    ),
) -> None:
    """Seed the database with initial data."""
    console.print(f"[green]Running seeds from {seed_file}...[/green]")

    surdantic_app = load_app(app_path)
    seed_path = Path(seed_file)

    if not seed_path.exists():
        console.print(f"[red]Seed file not found: {seed_file}[/red]")
        raise typer.Exit(1)

    async def run_seeds() -> None:
        await surdantic_app.db.connect()

        # Import and run seeds
        spec = importlib.util.spec_from_file_location("seeds", seed_path)
        if spec and spec.loader:
            seeds_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(seeds_module)

            if hasattr(seeds_module, "run"):
                await seeds_module.run(surdantic_app)
            else:
                console.print("[yellow]No 'run' function found in seed file[/yellow]")

        await surdantic_app.db.disconnect()
        console.print("[green]Seeding completed![/green]")

    asyncio.run(run_seeds())


@app.command()
def routes(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
) -> None:
    """Show all registered routes."""
    surdantic_app = load_app(app_path)

    table = Table(title="Registered Routes")
    table.add_column("Method", style="cyan")
    table.add_column("Path", style="green")
    table.add_column("Name", style="yellow")

    for route in surdantic_app.starlette.routes:
        if hasattr(route, "methods"):
            methods = ", ".join(route.methods - {"HEAD"})  # type: ignore
            table.add_row(methods, route.path, route.name or "")  # type: ignore
        else:
            table.add_row("*", route.path, route.name or "")  # type: ignore

    console.print(table)


@app.command()
def shell(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
) -> None:
    """Start an interactive shell with the app context."""
    console.print("[green]Starting interactive shell...[/green]")

    surdantic_app = load_app(app_path)

    # Get all registered models
    from surdantic.model.base import _model_registry
    models = _model_registry.all()

    async def setup() -> dict[str, Any]:
        await surdantic_app.db.connect()
        return {
            "app": surdantic_app,
            "db": surdantic_app.db,
            "queue": surdantic_app.queue,
            **models,
        }

    context = asyncio.run(setup())

    console.print("Available in context:")
    for name in context:
        console.print(f"  - {name}")
    console.print()

    # Start IPython if available, otherwise use code.interact
    try:
        from IPython import embed
        embed(user_ns=context)
    except ImportError:
        import code
        code.interact(local=context)


auth_app = typer.Typer(help="Authentication commands")
app.add_typer(auth_app, name="auth")


@auth_app.command("create-admin")
def create_admin(
    app_path: str = typer.Argument(
        "main:app",
        help="Path to app in format 'module:app'"
    ),
    email: str = typer.Option(..., "--email", "-e", help="Admin email"),
    password: str = typer.Option(..., "--password", "-p", help="Admin password", hide_input=True),
    username: str = typer.Option(None, "--username", "-u", help="Admin username"),
) -> None:
    """Create an admin user."""
    console.print(f"[green]Creating admin user: {email}[/green]")

    surdantic_app = load_app(app_path)

    if not surdantic_app._user_model:
        console.print("[red]No user model registered with the application[/red]")
        raise typer.Exit(1)

    async def create() -> None:
        await surdantic_app.db.connect()

        user_model = surdantic_app._user_model
        data: dict[str, Any] = {
            "email": email,
            "is_superuser": True,
            "roles": ["admin"],
            "email_verified": True,
        }
        if username:
            data["username"] = username

        try:
            user = await user_model.register(password=password, **data)
            console.print(f"[green]Created admin user: {user.id}[/green]")
        except Exception as e:
            console.print(f"[red]Error creating user: {e}[/red]")

        await surdantic_app.db.disconnect()

    asyncio.run(create())


@app.command()
def version() -> None:
    """Show Surdantic version."""
    from surdantic import __version__
    console.print(f"Surdantic v{__version__}")


if __name__ == "__main__":
    app()
