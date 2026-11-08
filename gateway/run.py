"""Entry point of the Windows .exe and of `python run.py`. The exe only serves with --serve; see app/installer.py."""

import sys


def serve() -> None:
    import uvicorn

    from app.main import app
    from app.settings import settings

    uvicorn.run(app, host=settings.web_host, port=settings.web_port, log_config=None)


if __name__ == "__main__":
    args = sys.argv[1:]
    if not getattr(sys, "frozen", False) or args == ["--serve"]:
        serve()
    elif args == ["--service"]:
        from app.installer import supervise

        supervise()
    else:
        from app.installer import main

        main(args)
