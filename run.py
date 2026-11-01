"""Run BRON v3.5 with explicit PostgreSQL and persistent-volume settings."""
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
    old=dotenv_values(ROOT.parents[1].parent/'LightRAG/.env')
    os.environ.setdefault('BRON_SHARED_API_KEY',old.get('LLM_BINDING_API_KEY',''))
os.chdir(ROOT)
from backend.app import create_app
app=create_app()
if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host=os.getenv('BRON_HOST','127.0.0.1'),port=int(os.getenv('BRON_PORT','9635')),proxy_headers=False,access_log=False)
