"""One-icon local startup and browser onboarding, with no application dependencies.

Database credentials never appear in command-line arguments or HTTP responses.
The temporary setup server binds only to loopback and requires a per-run token.
"""
import asyncio
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / '.env.starter'
STATE = ROOT / 'var/local-starter'
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class SetupError(Exception):
    """An actionable, safe-to-display setup error."""


def server_environment(values):
    # Never inherit the demo's identity, provider keys or database.
    env = {key: value for key, value in os.environ.items() if not key.startswith('BRON_')}
    env.update({key: str(value) for key, value in values.items() if value is not None})
    env['BRON_ENV_FILE'] = str(CONFIG)
    return env


def read_config():
    """Read only our generated dotenv subset, without requiring python-dotenv."""
    values = {}
    if CONFIG.is_file():
        for line in CONFIG.read_text(encoding='utf-8-sig').splitlines():
            if line.strip() and not line.lstrip().startswith('#'):
                key, separator, value = line.partition('=')
                if not separator:
                    raise SetupError('Het instellingenbestand .env.starter is ongeldig. Herstel je back-up.')
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def validate_config(values):
    if (values.get('BRON_HOST') != '127.0.0.1' or not values.get('BRON_DEV_USER')
            or values.get('BRON_ALLOWED_HOSTS') != '127.0.0.1,localhost'):
        raise SetupError('Deze starter accepteert uitsluitend lokale instellingen in .env.starter.')
    try:
        port = int(values['BRON_PORT'])
        if not 1024 <= port <= 65535:
            raise ValueError()
        database = urlsplit(values['BRON_DATABASE_URL'])
        if database.scheme not in ('postgresql', 'postgres') or database.hostname not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError()
        if not values['BRON_ENCRYPTION_KEY']:
            raise ValueError()
    except (ValueError, KeyError):
        raise SetupError('Controleer poort, lokale database en encryptiesleutel in .env.starter.') from None
    return port


def validate_database_form(data):
    if not isinstance(data, dict):
        raise SetupError('Vul de databasegegevens in.')
    try:
        port = int(data.get('port', 5432))
        if not 1 <= port <= 65535:
            raise ValueError()
    except (ValueError, TypeError):
        raise SetupError('Kies een PostgreSQL-poort tussen 1 en 65535.') from None
    mode = data.get('mode', 'create')
    if mode not in ('create', 'existing'):
        raise SetupError('Kies een nieuwe of een bestaande database.')
    result = {'mode': mode, 'port': port}
    for field, default in [('user', 'postgres'), ('password', ''), ('database', 'postgres')]:
        value = data.get(field, default)
        if not isinstance(value, str) or len(value) > 512 or any(ch in value for ch in '\r\n\x00'):
            raise SetupError('Controleer de databasegegevens.')
        result[field] = value if field == 'password' else value.strip()
    if not result['user'] or (mode == 'existing' and not result['database']):
        raise SetupError('Vul gebruikersnaam en databasenaam in.')
    return result


async def configure_database(data, old_values=None, connect=None):
    """Provision a separate role/database, or verify an existing database owner."""
    import asyncpg
    from cryptography.fernet import Fernet
    data = validate_database_form(data)
    connect = connect or asyncpg.connect
    kwargs = dict(host='127.0.0.1', port=data['port'], user=data['user'],
                  password=data['password'], timeout=10)
    connection = None
    created_name = None
    try:
        connection = await connect(database='postgres' if data['mode'] == 'create' else data['database'], **kwargs)
        if data['mode'] == 'create':
            created_name = 'bron_local_' + secrets.token_hex(4)
            password = secrets.token_hex(24)
            await connection.execute(f"CREATE ROLE {created_name} LOGIN PASSWORD '{password}'")
            try:
                await connection.execute(f'CREATE DATABASE {created_name} OWNER {created_name}')
            except Exception:
                await connection.execute(f'DROP ROLE {created_name}')
                raise
            # pgvector is optional. Install it with the administrator while we can;
            # the ordinary app role must never need superuser privileges.
            try:
                target = await connect(database=created_name, **kwargs)
                try:
                    available = await target.fetchval("SELECT EXISTS(SELECT 1 FROM pg_available_extensions WHERE name='vector')")
                    if available:
                        try:
                            await target.execute('CREATE EXTENSION IF NOT EXISTS vector')
                        except asyncpg.InsufficientPrivilegeError:
                            pass  # The app supports ordinary PostgreSQL without pgvector.
                finally:
                    await target.close()
            except Exception:
                # These resources were generated by this attempt and contain no
                # user data. Do not leave them behind when initialization fails.
                await connection.execute(f'DROP DATABASE {created_name}')
                await connection.execute(f'DROP ROLE {created_name}')
                raise
            username = database = created_name
        else:
            username, password, database = data['user'], data['password'], data['database']
            await validate_existing_database(connection, old_values, database)
            # Confirm this role can create BRON tables; roll the probe back.
            transaction = connection.transaction()
            await transaction.start()
            try:
                await connection.execute('CREATE TABLE bron_setup_permission_probe (id integer)')
            finally:
                await transaction.rollback()
        values = dict(old_values or {})
        values.update({
            'BRON_DATABASE_URL': f'postgresql://{quote(username, safe="")}:{quote(password, safe="")}@127.0.0.1:{data["port"]}/{quote(database, safe="")}',
            'BRON_ENCRYPTION_KEY': values.get('BRON_ENCRYPTION_KEY') or Fernet.generate_key().decode(),
            'BRON_DEV_USER': 'local@scp.nl', 'BRON_HOST': '127.0.0.1', 'BRON_PORT': values.get('BRON_PORT', '9636'),
            'BRON_ALLOWED_HOSTS': '127.0.0.1,localhost', 'BRON_DATA_DIR': values.get('BRON_DATA_DIR', 'var/local-starter/data'),
        })
        validate_config(values)
        return values
    except SetupError:
        raise
    except asyncpg.InvalidPasswordError:
        raise SetupError('PostgreSQL weigert de gebruikersnaam of het wachtwoord. Controleer ze en probeer opnieuw.') from None
    except asyncpg.InvalidCatalogNameError:
        raise SetupError('Deze database bestaat niet. Kies een bestaande BRON-database of laat BRON een nieuwe maken.') from None
    except asyncpg.InsufficientPrivilegeError:
        raise SetupError('Dit account heeft onvoldoende rechten. Gebruik voor een nieuwe database een PostgreSQL-beheerder; voor een bestaande database de eigenaar.') from None
    except (OSError, TimeoutError):
        raise SetupError('PostgreSQL is niet bereikbaar. Start de lokale PostgreSQL-service en controleer de poort.') from None
    except Exception:
        raise SetupError('De database kon niet worden voorbereid. Controleer PostgreSQL en de rechten van dit account.') from None
    finally:
        if connection is not None:
            await connection.close()


async def validate_existing_database(connection, restored, database):
    """Never attach existing BRON data to a new encryption key or empty folder."""
    if not await connection.fetchval("SELECT to_regclass('public.schema_migrations')"):
        return  # A manually created, empty database can safely be initialized.
    instruction = 'Deze database bevat al BRON-gegevens. Herstel eerst de bijbehorende .env.starter met de oorspronkelijke encryptiesleutel en opslagmap, samen met de documentbestanden. Open BRON daarna opnieuw.'
    if not restored or not restored.get('BRON_ENCRYPTION_KEY') or not restored.get('BRON_DATA_DIR'):
        raise SetupError(instruction)
    previous = urlsplit(restored.get('BRON_DATABASE_URL', ''))
    if unquote(previous.path.lstrip('/')) != database:
        raise SetupError(instruction)
    try:
        from cryptography.fernet import Fernet
        cipher = Fernet(restored['BRON_ENCRYPTION_KEY'].encode())
        rows = await connection.fetch("SELECT to_jsonb(c)->>'ciphertext' AS chat, to_jsonb(c)->>'embedding_ciphertext' AS embedding FROM credentials c")
        for row in rows:
            for field in ('chat', 'embedding'):
                if row[field]:
                    cipher.decrypt(row[field].encode())
    except Exception:
        raise SetupError('De encryptiesleutel past niet bij deze database. Herstel de oorspronkelijke .env.starter; opgeslagen API-sleutels worden niet overschreven.') from None
    directory = Path(restored['BRON_DATA_DIR'])
    if not directory.is_absolute():
        directory = ROOT / directory
    for row in await connection.fetch('SELECT collection_id,storage_path FROM documents'):
        if not (directory / 'collections' / str(row['collection_id']) / row['storage_path']).is_file():
            raise SetupError('De oorspronkelijke documentbestanden ontbreken in de ingestelde opslagmap. Herstel deze map en .env.starter uit dezelfde back-up voordat je deze database opent.')


def save_config(values):
    validate_config(values)
    temporary = CONFIG.with_suffix('.starter.tmp')
    temporary.write_text(''.join(f'{key}={value}\n' for key, value in values.items()), encoding='utf-8')
    os.chmod(temporary, 0o600)
    temporary.replace(CONFIG)


def ui_source_files():
    ui = ROOT / 'ui'
    for base, directories, names in os.walk(ui, followlinks=False):
        directories[:] = sorted(d for d in directories if d not in {'node_modules', '.git', 'dist'})
        for name in sorted(names):
            yield Path(base) / name


def source_digest():
    digest = hashlib.sha256()
    for path in ui_source_files():
        digest.update(path.relative_to(ROOT / 'ui').as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def packaged_ui_current():
    """A release can skip Bun only while its shipped sources/build are intact."""
    try:
        manifest = json.loads((ROOT / 'manifest.sha256.json').read_text(encoding='utf-8'))
        if not isinstance(manifest, dict) or 'webui/index.html' not in manifest:
            return False
        files = list(ui_source_files())
        files.extend(path for path in (ROOT / 'webui').rglob('*') if path.is_file())
        if not files:
            return False
        actual = {path.relative_to(ROOT).as_posix() for path in files}
        expected = {name for name in manifest if name.startswith(('ui/', 'webui/'))}
        if actual != expected:
            return False
        return all(manifest.get(path.relative_to(ROOT).as_posix()) == hashlib.sha256(path.read_bytes()).hexdigest() for path in files)
    except (OSError, ValueError):
        return False


def acquire_instance_lock():
    """Keep one launcher per installation, including simultaneous double-clicks."""
    handle = (STATE / 'launcher.lock').open('a+b')
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b'0')
        handle.flush()
    handle.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        handle.close()
        return None


class Starter:
    def __init__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.status = {'stage': 'starting', 'message': 'Je lokale BRON voorbereiden…', 'busy': True, 'configured': CONFIG.exists()}
        self.process = None
        self.python = ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        self.token = secrets.token_urlsafe(32)
        self.stopping = False

    def update(self, **values):
        with self.lock:
            if 'stage' in values and values['stage'] != 'ready':
                self.status.pop('url', None)
            self.status.update(values)

    def snapshot(self):
        with self.lock:
            return dict(self.status)

    def command(self, arguments, cwd=ROOT):
        with (STATE / 'install.log').open('a', encoding='utf-8') as log:
            result = subprocess.run([str(arg) for arg in arguments], cwd=cwd, stdout=log,
                                    stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
        if result.returncode:
            raise SetupError('Installatie of build mislukt. Controleer je internetverbinding en var/local-starter/install.log; klik daarna opnieuw proberen.')

    def prepare(self):
        try:
            new_environment = not self.python.is_file()
            if new_environment:
                self.update(message='Python-werkomgeving maken…')
                self.command([sys.executable, '-m', 'venv', ROOT / '.venv'])
            digest = hashlib.sha256((ROOT / 'requirements.txt').read_bytes()).hexdigest()
            receipt = STATE / 'dependencies.sha256'
            if new_environment or not receipt.exists() or receipt.read_text().strip() != digest:
                self.update(message='Benodigde onderdelen installeren. De eerste keer kan dit enkele minuten duren…')
                self.command([self.python, '-m', 'pip', 'install', '-r', ROOT / 'requirements.txt'])
                receipt.write_text(digest)
            build_receipt = STATE / 'ui.sha256'
            source_hash = source_digest()
            packaged = packaged_ui_current()
            if not packaged and (not (ROOT / 'webui/index.html').exists() or not build_receipt.exists() or build_receipt.read_text().strip() != source_hash):
                bun = shutil.which('bun')
                fallback = Path.home() / '.bun/bin/bun.exe'
                if not bun and fallback.is_file():
                    bun = str(fallback)
                if not bun:
                    raise SetupError('Installeer Bun via de link hieronder en open BRON opnieuw. De broncode heeft Bun nodig om de interface te bouwen; het releasepakket bevat deze al.')
                self.update(message='Browserinterface voorbereiden…')
                self.command([bun, 'install', '--frozen-lockfile'], ROOT / 'ui')
                self.command([bun, 'run', 'build'], ROOT / 'ui')
                build_receipt.write_text(source_hash)
            if CONFIG.exists():
                self.launch()
            else:
                self.update(stage='database', busy=False, message='Welkom bij BRON. Koppel nu je lokale PostgreSQL-database.')
        except SetupError as error:
            self.update(stage='error', busy=False, message=str(error))
        except Exception:
            self.update(stage='error', busy=False, message='Voorbereiden is mislukt. Controleer of deze BRON-map schrijfbaar is en of Python 3.12 of 3.13 volledig is geïnstalleerd.')

    def configure(self, data):
        try:
            # The bootstrap interpreter has no dependencies; pass credentials over
            # stdin to the prepared environment, never via process arguments.
            self.update(stage='database', busy=True, message='Databaseverbinding controleren…')
            payload = {'data': validate_database_form(data), 'old_values': read_config()}
            result = subprocess.run([str(self.python), '-B', str(Path(__file__).resolve()), '--configure'],
                                    input=json.dumps(payload), text=True, encoding='utf-8', capture_output=True,
                                    cwd=ROOT, timeout=45, creationflags=CREATE_NO_WINDOW)
            response = json.loads(result.stdout)
            if result.returncode or not response.get('ok'):
                raise SetupError(response.get('error', 'De database kon niet worden ingesteld.'))
            self.launch()
        except SetupError as error:
            self.update(stage='database', busy=False, message=str(error))
        except Exception:
            self.update(stage='database', busy=False, message='De database reageerde niet op tijd. Controleer PostgreSQL en probeer opnieuw.')

    def launch(self):
        values = read_config()
        port = validate_config(values)
        database = urlsplit(values['BRON_DATABASE_URL'])
        self.update(database_fields={'port': database.port or 5432,
                                     'user': unquote(database.username or ''),
                                     'database': unquote(database.path.lstrip('/'))})
        url = f'http://127.0.0.1:{port}'
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
            except OSError:
                raise SetupError(f'Poort {port} is bezet. Sluit de andere lokale BRON of kies een vrije BRON_PORT in .env.starter.') from None
        self.update(stage='starting', busy=True, configured=True, message='BRON starten en je opgeslagen database openen…')
        log = (STATE / 'server.log').open('a', encoding='utf-8')
        try:
            environment = server_environment(values)
            environment['BRON_STARTER_CONTROL'] = '1'
            self.process = subprocess.Popen([str(self.python), '-B', 'run.py'], cwd=ROOT,
                                            env=environment, stdout=log, stderr=subprocess.STDOUT,
                                            stdin=subprocess.PIPE, text=True, encoding='utf-8',
                                            creationflags=CREATE_NO_WINDOW)
        finally:
            log.close()
        for _ in range(90):
            if self.process.poll() is not None:
                self.update(stage='database', busy=False, message='BRON kon niet starten. Controleer de startmelding in var/local-starter/server.log en of PostgreSQL draait. Probeer opnieuw, of herstel hieronder zo nodig de verbinding met je bestaande database.')
                return
            try:
                with urllib.request.urlopen(url + '/health', timeout=1) as response:
                    health = json.load(response)
                if health.get('status') == 'healthy' and health.get('storage') == 'postgresql':
                    self.update(stage='ready', busy=False, message='BRON staat klaar op deze computer.', url=url + '/webui/')
                    return
            except (OSError, ValueError):
                pass
            time.sleep(1)
        self.stop_app()
        raise SetupError('BRON is na 90 seconden nog niet bereikbaar. Bekijk var/local-starter/server.log en probeer opnieuw.')

    def stop_app(self):
        if self.process and self.process.poll() is None:
            try:
                self.process.stdin.write('stop\n')
                self.process.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                # Let owned ingestion children cancel and save their checkpoints
                # before falling back to terminating the complete Windows tree.
                self.process.wait(timeout=30)
                return
            except subprocess.TimeoutExpired:
                pass
            if os.name == 'nt':
                # A Windows venv can be a redirector with a child interpreter.
                # Terminating only the wrapper leaves the listener running.
                subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=CREATE_NO_WINDOW, timeout=15)
            else:
                self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)


def create_server(starter):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log URL tokens or database requests.

        def respond(self, status, value, content_type='application/json; charset=utf-8'):
            body = value.encode('utf-8') if isinstance(value, str) else json.dumps(value).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            expected = f'127.0.0.1:{self.server.server_port}'
            token = self.headers.get('X-BRON-Setup-Token') or parse_qs(urlsplit(self.path).query).get('token', [''])[0]
            return (self.client_address[0] == '127.0.0.1' and self.headers.get('Host') == expected
                    and secrets.compare_digest(token.encode('utf-8'), starter.token.encode('utf-8')))

        def do_GET(self):
            if not self.authorized():
                return self.respond(403, {'error': 'Open BRON via het startpictogram.'})
            path = urlsplit(self.path).path
            if path == '/status':
                return self.respond(200, starter.snapshot())
            if path != '/':
                return self.respond(404, {})
            page = (ROOT / 'scripts/local_setup.html').read_text(encoding='utf-8')
            return self.respond(200, page, 'text/html; charset=utf-8')

        def do_POST(self):
            origin = f'http://127.0.0.1:{self.server.server_port}'
            if not self.authorized() or self.headers.get('Origin') != origin or self.headers.get('Sec-Fetch-Site') == 'cross-site':
                return self.respond(403, {'error': 'Deze aanvraag moet vanuit het BRON-startvenster komen.'})
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 8192 or self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                    return self.respond(400, {'error': 'Ongeldige aanvraag.'})
                data = json.loads(self.rfile.read(size))
                path = urlsplit(self.path).path
                with starter.lock:
                    if starter.status['busy']:
                        return self.respond(409, {'error': 'BRON is nog bezig.'})
                    if path == '/database':
                        data = validate_database_form(data)
                        target = lambda: starter.configure(data)
                    elif path == '/retry':
                        target = starter.prepare
                    elif path == '/stop':
                        starter.stopping = True
                        target = lambda: None  # The main thread owns shutdown.
                    else:
                        return self.respond(404, {})
                    starter.status['busy'] = True
                threading.Thread(target=target, daemon=True).start()
                return self.respond(202, {'ok': True})
            except (ValueError, SetupError) as error:
                return self.respond(400, {'error': str(error) if isinstance(error, SetupError) else 'Ongeldige aanvraag.'})
    return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if not (3, 12) <= sys.version_info[:2] <= (3, 13):
        print('BRON requires Python 3.12 or 3.13. Select that interpreter in your IDE, then run start_bron.py.')
        return 1
    os.chdir(ROOT)
    if '--configure' in arguments:
        try:
            payload = json.load(sys.stdin)
            save_config(asyncio.run(configure_database(payload['data'], payload.get('old_values'))))
            print(json.dumps({'ok': True}))
            return 0
        except SetupError as error:
            print(json.dumps({'ok': False, 'error': str(error)}))
            return 1
        except Exception:
            print(json.dumps({'ok': False, 'error': 'De lokale instellingen konden niet worden opgeslagen.'}))
            return 1
    STATE.mkdir(parents=True, exist_ok=True)
    session_file = STATE / 'session.json'
    if '--stop' in arguments:
        try:
            previous = json.loads(session_file.read_text())
            address = urlsplit(previous['url'])
            if address.scheme != 'http' or address.hostname != '127.0.0.1':
                raise ValueError()
            origin = f'http://{address.netloc}'
            token = parse_qs(address.query)['token'][0]
            request = urllib.request.Request(origin + '/stop', data=b'{}', headers={
                'Origin': origin, 'Content-Type': 'application/json', 'X-BRON-Setup-Token': token}, method='POST')
            with urllib.request.urlopen(request, timeout=3):
                pass
            return 0
        except (OSError, ValueError, KeyError):
            print('Geen bereikbare lokale BRON gevonden, of BRON is nog bezig met starten.')
            return 1
    instance_lock = acquire_instance_lock()
    if instance_lock is None:
        # Give the first process time to publish its setup address.
        for _ in range(20):
            if session_file.exists():
                break
            time.sleep(0.1)
    if session_file.exists():
        try:
            previous = json.loads(session_file.read_text())
            address = urlsplit(previous['url'])
            if address.scheme != 'http' or address.hostname != '127.0.0.1':
                raise ValueError()
            with urllib.request.urlopen(previous['url'].replace('/?token=', '/status?token='), timeout=2) as response:
                state = json.load(response)
            webbrowser.open(state['url'] if state.get('stage') == 'ready' and state.get('url') else previous['url'])
            if instance_lock:
                instance_lock.close()
            return 0
        except (OSError, ValueError, KeyError):
            pass
    if instance_lock is None:
        print('BRON wordt al gestart. Wacht even en open het pictogram opnieuw.')
        return 0
    starter = Starter()
    server = create_server(starter)
    url = f'http://127.0.0.1:{server.server_port}/?token={starter.token}'
    session_file.write_text(json.dumps({'url': url, 'pid': os.getpid()}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=starter.prepare, daemon=True).start()
    webbrowser.open(url)
    print('BRON-startvenster: ' + url)
    try:
        while not starter.stopping:
            if starter.snapshot()['stage'] == 'ready' and starter.process and starter.process.poll() is not None:
                starter.update(stage='error', busy=False, message='BRON is gestopt. Klik opnieuw proberen om te herstarten.')
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        starter.stop_app()
        server.shutdown()
        server.server_close()
        try:
            if json.loads(session_file.read_text()).get('pid') == os.getpid():
                session_file.unlink()
        except (OSError, ValueError):
            pass
        instance_lock.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
