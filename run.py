"""Run BRON v4 with explicit PostgreSQL and persistent-volume settings."""
import os
from pathlib import Path
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parent
if os.getenv('BRON_ENV_FILE'):
    # An explicit deployment file must not inherit the local development user.
    config_path = Path(os.environ['BRON_ENV_FILE'])
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    if not config_path.is_file():
        raise FileNotFoundError('The configured BRON environment file is missing.')
    load_dotenv(config_path)
else:
    load_dotenv(ROOT/'.env.local')
    load_dotenv(ROOT/'.env')
# Development may explicitly opt into the existing organisation credential.
# Production receives BRON_SHARED_API_KEY from the hosting platform's secrets.
if os.getenv('BRON_DEV_USER') and os.getenv('BRON_DEV_INHERIT_API_KEY')=='1':
    from dotenv import dotenv_values
    inherited_path = os.getenv('BRON_DEV_API_ENV_FILE')
    if not inherited_path:
        raise ValueError('Set BRON_DEV_API_ENV_FILE explicitly when opting into inherited development credentials.')
    inherited_path = Path(inherited_path)
    if not inherited_path.is_absolute():
        inherited_path = ROOT / inherited_path
    if not inherited_path.is_file():
        raise FileNotFoundError('The explicitly configured development credential file is missing.')
    old=dotenv_values(inherited_path)
    os.environ.setdefault('BRON_SHARED_API_KEY',old.get('LLM_BINDING_API_KEY',''))
os.chdir(ROOT)
from backend.app import create_app
app=create_app()
if __name__=='__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app,host=os.getenv('BRON_HOST','127.0.0.1'),port=int(os.getenv('BRON_PORT','9635')),proxy_headers=False,access_log=False))
    # The desktop launcher requests graceful shutdown without killing a Windows
    # venv redirector and leaving its child interpreter/listener behind.
    if os.getenv('BRON_STARTER_CONTROL') == '1' and os.getenv('BRON_DEV_USER') and os.getenv('BRON_HOST', '127.0.0.1') == '127.0.0.1':
        import sys
        import threading
        def watch_shutdown():
            for command in sys.stdin:
                if command.strip() == 'stop':
                    server.should_exit = True
                    return
            # A lost launcher must not leave an unreachable background child.
            server.should_exit = True
        threading.Thread(target=watch_shutdown,daemon=True).start()
    server.run()
