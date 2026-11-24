from dataclasses import dataclass, field
import os
from pathlib import Path
from uuid import UUID
from .email_domains import normalize_domains

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ORG = UUID('c3cbcfc8-982c-41a2-a110-4fa84848b784')
DEFAULT_COLLECTION = UUID('9db687fc-320a-4e75-95d9-b7a5fe8c09e0')

@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ['BRON_DATABASE_URL'])
    encryption_key: str = field(default_factory=lambda: os.environ['BRON_ENCRYPTION_KEY'])
    data_dir: Path = field(default_factory=lambda: Path(os.getenv('BRON_DATA_DIR', str(ROOT/'var'))).resolve())
    shared_api_key: str = field(default_factory=lambda: os.getenv('BRON_SHARED_API_KEY', ''))
    api_base: str = field(default_factory=lambda: os.getenv('BRON_API_BASE', 'https://api.openai.com/v1'))
    model: str = field(default_factory=lambda: os.getenv('BRON_MODEL', 'gpt-6-luna'))
    embedding_api_base: str = field(default_factory=lambda: os.getenv('BRON_EMBEDDING_API_BASE', os.getenv('BRON_API_BASE', 'https://api.openai.com/v1')))
    embedding_model: str = field(default_factory=lambda: os.getenv('BRON_EMBEDDING_MODEL', 'text-embedding-3-small'))
    shared_embedding_api_key: str = field(default_factory=lambda: os.getenv('BRON_SHARED_EMBEDDING_API_KEY', ''))
    # Keep the singular option for existing deployments. The plural setting
    # takes precedence; with neither configured, allow the three partner domains.
    allowed_domain: str | None = field(default_factory=lambda: os.getenv('BRON_ALLOWED_DOMAIN'))
    allowed_domains: tuple | str | None = field(default_factory=lambda: os.getenv('BRON_ALLOWED_DOMAINS'))
    admin_emails: tuple = field(default_factory=lambda: tuple(e.strip().lower() for e in os.getenv('BRON_ADMIN_EMAILS','').split(',') if e.strip()))
    access_config: str = field(default_factory=lambda: os.getenv('BRON_ACCESS_CONFIG',''))
    dev_user: str = field(default_factory=lambda: os.getenv('BRON_DEV_USER',''))
    allowed_hosts: tuple = field(default_factory=lambda: tuple(os.getenv('BRON_ALLOWED_HOSTS','127.0.0.1,localhost').split(',')))
    import_roots: dict = field(default_factory=dict)
    max_concurrent: int = field(default_factory=lambda: int(os.getenv('BRON_MAX_CONCURRENT','20')))
    per_user_concurrent: int = field(default_factory=lambda: int(os.getenv('BRON_PER_USER_CONCURRENT','2')))
    max_upload_bytes: int = 50*1024*1024
    max_batch_files: int = 500
    max_batch_bytes: int = 500*1024*1024
    ingestion_workers: int = field(default_factory=lambda: int(os.getenv('BRON_INGESTION_WORKERS','2')))
    ingestion_llm_concurrency: int = field(default_factory=lambda: int(os.getenv('BRON_INGESTION_LLM_CONCURRENCY','4')))
    ingestion_embedding_concurrency: int = field(default_factory=lambda: int(os.getenv('BRON_INGESTION_EMBEDDING_CONCURRENCY','4')))
    batch_quota_group: str = field(default_factory=lambda: os.getenv('BRON_BATCH_QUOTA_GROUP','default'))
    batch_enabled: bool = field(default_factory=lambda: os.getenv('BRON_BATCH_ENABLED','1') == '1')
    batch_queue_tokens: int = field(default_factory=lambda: int(os.getenv('BRON_BATCH_QUEUE_TOKENS','100000')))
    provider_quota_rules: list = field(default_factory=list)
    provider_default_rpm: int = field(default_factory=lambda: int(os.getenv('BRON_PROVIDER_RPM','120')))
    provider_default_tpm: int = field(default_factory=lambda: int(os.getenv('BRON_PROVIDER_TPM','300000')))
    provider_headroom: float = field(default_factory=lambda: float(os.getenv('BRON_PROVIDER_HEADROOM','0.9')))
    provider_fair_wait: float = field(default_factory=lambda: float(os.getenv('BRON_PROVIDER_FAIR_WAIT','5')))

    def __post_init__(self):
        import json
        from cryptography.fernet import Fernet
        self.allowed_domains = normalize_domains(self.allowed_domains if self.allowed_domains is not None else self.allowed_domain)
        self.allowed_domain = self.allowed_domains[0]
        Fernet(self.encryption_key.encode())
        if not 1<=self.max_concurrent<=100 or not 1<=self.per_user_concurrent<=self.max_concurrent or not 1<=self.ingestion_workers<=8:
            raise ValueError('Invalid concurrency limits.')
        if not (1 <= self.ingestion_llm_concurrency <= 16 and 1 <= self.ingestion_embedding_concurrency <= 16):
            raise ValueError('Ingestion concurrency must be between 1 and 16.')
        if not self.batch_quota_group.strip() or len(self.batch_quota_group) > 160:
            raise ValueError('Invalid Batch quota group.')
        if not self.provider_quota_rules:
            self.provider_quota_rules = json.loads(os.getenv('BRON_PROVIDER_QUOTA_RULES','[]'))
        if (self.batch_queue_tokens < 1 or not isinstance(self.provider_quota_rules, list) or self.provider_default_rpm < 1
                or self.provider_default_tpm < 1 or not 0 < self.provider_headroom <= 1
                or not 0 < self.provider_fair_wait <= 60):
            raise ValueError('Invalid provider capacity settings.')
        for rule in self.provider_quota_rules:
            if (not isinstance(rule, dict) or not isinstance(rule.get('group'), str)
                    or not rule['group'].strip() or len(rule['group']) > 160
                    or type(rule.get('rpm')) is not int or rule['rpm'] < 1
                    or type(rule.get('tpm')) is not int or rule['tpm'] < 1
                    or not isinstance(rule.get('model', '*'), str)
                    or not isinstance(rule.get('endpoint', ''), str)):
                raise ValueError('Each provider quota rule needs a group and positive rpm/tpm limits.')
        if not self.import_roots:
            self.import_roots = json.loads(os.getenv('BRON_IMPORT_ROOTS','{}'))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.dev_user and not self.access_config:
            raise ValueError('Configure BRON_ACCESS_CONFIG for authenticated access, or explicit loopback-only BRON_DEV_USER.')
