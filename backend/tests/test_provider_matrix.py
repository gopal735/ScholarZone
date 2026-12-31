import os


def _clean_purge_env():
    for key in list(os.environ.keys()):
        if key == 'DATABASE_PROVIDER' or key.startswith(('SCHOLARZONE_', 'EXPECTED_', 'GPG_', 'RESTORE_TEST_', 'TEST_DATABASE_', 'ARTIFACT_', 'DURABLE_', 'AZURE_')):
            del os.environ[key]


def _base_gate4_env():
    os.environ['DATABASE_PROVIDER'] = 'neon'
    os.environ['SCHOLARZONE_DATABASE_URL_BACKUP'] = 'postgresql://backup@localhost/db'
    os.environ['GPG_RECIPIENT'] = 'test@example.com'
    os.environ['GPG_EXPECTED_FINGERPRINT'] = 'A' * 40
    os.environ['RESTORE_TEST_PGHOST'] = 'localhost'
    os.environ['RESTORE_TEST_PGPORT'] = '5432'
    os.environ['RESTORE_TEST_PGUSER'] = 'test'
    os.environ['RESTORE_TEST_PGPASSWORD'] = 'test'
    os.environ['EXPECTED_NEON_PROJECT_ID'] = 'proj'
    os.environ['EXPECTED_NEON_BRANCH_ID'] = 'br'
    os.environ['EXPECTED_NEON_BRANCH_NAME'] = 'main'
    os.environ['EXPECTED_DATABASE_NAME'] = 'db'
    os.environ['EXPECTED_DATABASE_HOST'] = 'localhost'


def test_provider_azure_valid_without_secret():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'container'
    os.environ['DURABLE_STORAGE_REGION'] = 'accountname'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'storageaccount'
    config = PreflightConfig.from_env(gates_to_run={'gate4'})
    assert config.durable_storage.provider == 'azure'
    assert config.durable_storage.credential_secret == ''


def test_provider_azure_missing_credential():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'container'
    os.environ['DURABLE_STORAGE_REGION'] = 'accountname'
    try:
        PreflightConfig.from_env(gates_to_run={'gate4'})
        assert False, "Should require credential for azure"
    except ValueError as e:
        assert "DURABLE_STORAGE_CREDENTIAL" in str(e)


def test_provider_azure_missing_bucket():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_REGION'] = 'accountname'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'storageaccount'
    try:
        PreflightConfig.from_env(gates_to_run={'gate4'})
        assert False, "Should require bucket for azure"
    except ValueError as e:
        assert "DURABLE_STORAGE_BUCKET" in str(e)


def test_provider_azure_missing_region():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'container'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'storageaccount'
    try:
        PreflightConfig.from_env(gates_to_run={'gate4'})
        assert False, "Should require region for azure"
    except ValueError as e:
        assert "DURABLE_STORAGE_REGION" in str(e)


def test_provider_invalid_rejected():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'ftp'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'bucket'
    os.environ['DURABLE_STORAGE_REGION'] = 'us'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'cred'
    try:
        PreflightConfig.from_env(gates_to_run={'gate4'})
        assert False, "Should reject invalid provider"
    except ValueError as e:
        assert "must be one of" in str(e)


def test_provider_azure_unused_secret_does_not_become_required():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'container'
    os.environ['DURABLE_STORAGE_REGION'] = 'accountname'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'storageaccount'
    # secret absent -> still ok
    config = PreflightConfig.from_env(gates_to_run={'gate4'})
    assert config.durable_storage.provider == 'azure'


def test_provider_azure_allows_unused_secret_value():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'container'
    os.environ['DURABLE_STORAGE_REGION'] = 'accountname'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'storageaccount'
    os.environ['DURABLE_STORAGE_CREDENTIAL_SECRET'] = 'ignored'
    config = PreflightConfig.from_env(gates_to_run={'gate4'})
    assert config.durable_storage.provider == 'azure'


def test_provider_s3_requires_secret():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 's3'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'bucket'
    os.environ['DURABLE_STORAGE_REGION'] = 'us-east-1'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = 'AKIAEXAMPLE'
    try:
        PreflightConfig.from_env(gates_to_run={'gate4'})
        assert False, "Should require credential secret for s3"
    except ValueError as e:
        assert "DURABLE_STORAGE_CREDENTIAL_SECRET" in str(e)


def test_provider_gcs_does_not_require_secret():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'gcs'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'bucket'
    os.environ['DURABLE_STORAGE_REGION'] = 'us'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = '/path/sa.json'
    config = PreflightConfig.from_env(gates_to_run={'gate4'})
    assert config.durable_storage.provider == 'gcs'
    assert config.durable_storage.credential_secret == ''


def test_provider_no_cross_provider_fallback_azure_missing_credential_not_s3():
    # Ensure azure missing credential is not satisfied by s3-style secret
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'azure'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'container'
    os.environ['DURABLE_STORAGE_REGION'] = 'accountname'
    os.environ['DURABLE_STORAGE_CREDENTIAL_SECRET'] = 'AKIASECRET'
    try:
        PreflightConfig.from_env(gates_to_run={'gate4'})
        assert False, "Should require credential even if secret present"
    except ValueError as e:
        assert "DURABLE_STORAGE_CREDENTIAL" in str(e)


def test_host_normalization_case_and_trailing_dot():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(provider='neon', expected_database_name='db', expected_neon_project_id='p',
                          expected_neon_branch_id='b', expected_neon_branch_name='main',
                          expected_database_host='Example.COM.')
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='db', server_version='v', current_user='u',
        server_address='example.com', server_port=5432, connection_host=None,
        neon_project_id='p', neon_branch_id='b', neon_branch_name='main',
        is_read_only=True, in_transaction=False, provider='neon',
    )
    errors = accessor.validate_identity(identity)
    assert errors == [], errors


def test_host_normalization_mismatch():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(provider='neon', expected_database_name='db', expected_neon_project_id='p',
                          expected_neon_branch_id='b', expected_neon_branch_name='main',
                          expected_database_host='expected.example.com')
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='db', server_version='v', current_user='u',
        server_address='other.example.com', server_port=5432, connection_host=None,
        neon_project_id='p', neon_branch_id='b', neon_branch_name='main',
        is_read_only=True, in_transaction=False, provider='neon',
    )
    errors = accessor.validate_identity(identity)
    assert any('host mismatch' in e.lower() or 'Database host mismatch' in e for e in errors), errors


def test_host_malformed_fails_closed():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(provider='neon', expected_database_name='db', expected_neon_project_id='p',
                          expected_neon_branch_id='b', expected_neon_branch_name='main',
                          expected_database_host='prod.example.com')
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='db', server_version='v', current_user='u',
        server_address='prod.example.com.evil.com', server_port=5432, connection_host=None,
        neon_project_id='p', neon_branch_id='b', neon_branch_name='main',
        is_read_only=True, in_transaction=False, provider='neon',
    )
    errors = accessor.validate_identity(identity)
    assert len(errors) > 0, errors


def test_host_missing_observed_fails():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(provider='neon', expected_database_name='db', expected_neon_project_id='p',
                          expected_neon_branch_id='b', expected_neon_branch_name='main',
                          expected_database_host='prod.example.com')
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='db', server_version='v', current_user='u',
        server_address=None, server_port=5432, connection_host=None,
        neon_project_id='p', neon_branch_id='b', neon_branch_name='main',
        is_read_only=True, in_transaction=False, provider='neon',
    )
    errors = accessor.validate_identity(identity)
    assert len(errors) > 0, errors


def _set_gate2_common_env(provider):
    os.environ['SCHOLARZONE_DATABASE_URL_RO'] = 'postgresql://ro@localhost/db'
    os.environ['EXPECTED_DATABASE_NAME'] = 'scholarzone'
    os.environ['DATABASE_PROVIDER'] = provider


def test_database_provider_missing_rejected_for_gate2():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _set_gate2_common_env('neon')
    del os.environ['DATABASE_PROVIDER']
    try:
        PreflightConfig.from_env(gates_to_run={'gate2'})
        assert False, "Should require DATABASE_PROVIDER"
    except ValueError as e:
        assert 'DATABASE_PROVIDER' in str(e)


def test_database_provider_invalid_rejected():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _set_gate2_common_env('mysql')
    try:
        PreflightConfig.from_env(gates_to_run={'gate2'})
        assert False, "Should reject unknown DATABASE_PROVIDER"
    except ValueError as e:
        assert 'neon, postgres' in str(e)


def test_database_provider_neon_requires_neon_vars():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _set_gate2_common_env('neon')
    try:
        PreflightConfig.from_env(gates_to_run={'gate2'})
        assert False, "Should require Neon identity vars for provider=neon"
    except ValueError as e:
        message = str(e)
        assert 'EXPECTED_NEON_PROJECT_ID' in message
        assert 'EXPECTED_NEON_BRANCH_ID' in message
        assert 'EXPECTED_NEON_BRANCH_NAME' in message


def test_database_provider_neon_lowercase_normalized():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _set_gate2_common_env('NeOn')
    os.environ['EXPECTED_NEON_PROJECT_ID'] = 'proj'
    os.environ['EXPECTED_NEON_BRANCH_ID'] = 'br'
    os.environ['EXPECTED_NEON_BRANCH_NAME'] = 'main'
    config = PreflightConfig.from_env(gates_to_run={'gate2'})
    assert config.database.provider == 'neon'


def test_database_provider_postgres_requires_host_without_neon_vars():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _set_gate2_common_env('postgres')
    try:
        PreflightConfig.from_env(gates_to_run={'gate2'})
        assert False, "Should require EXPECTED_DATABASE_HOST for provider=postgres"
    except ValueError as e:
        assert 'EXPECTED_DATABASE_HOST' in str(e)

    os.environ['EXPECTED_DATABASE_HOST'] = 'prod.example.com'
    config = PreflightConfig.from_env(gates_to_run={'gate2'})
    assert config.database.provider == 'postgres'
    assert config.database.expected_database_host == 'prod.example.com'


def test_database_provider_postgres_gate4_without_neon_vars():
    from app.services.purge_preflight.config import PreflightConfig
    _clean_purge_env()
    _base_gate4_env()
    del os.environ['EXPECTED_NEON_PROJECT_ID']
    del os.environ['EXPECTED_NEON_BRANCH_ID']
    del os.environ['EXPECTED_NEON_BRANCH_NAME']
    os.environ['DATABASE_PROVIDER'] = 'postgres'
    os.environ['DURABLE_STORAGE_PROVIDER'] = 'gcs'
    os.environ['DURABLE_STORAGE_BUCKET'] = 'bucket'
    os.environ['DURABLE_STORAGE_REGION'] = 'us'
    os.environ['DURABLE_STORAGE_CREDENTIAL'] = '/path/sa.json'
    config = PreflightConfig.from_env(gates_to_run={'gate4'})
    assert config.database.provider == 'postgres'
    assert config.database.expected_neon_project_id == ''


def test_validate_identity_postgres_exact_host_and_no_neon_fields():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(
        provider='postgres',
        expected_database_name='scholarzone',
        expected_database_host='DB.Example.COM.',
    )
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='scholarzone', server_version='v', current_user='u',
        server_address='db.example.com', server_port=5432, connection_host=None,
        neon_project_id=None, neon_branch_id=None, neon_branch_name=None,
        is_read_only=True, in_transaction=False,
        provider='postgres', is_in_recovery=False,
    )
    assert accessor.validate_identity(identity) == []

    mismatch = DatabaseIdentity(
        database_name='scholarzone', server_version='v', current_user='u',
        server_address='other.example.com', server_port=5432, connection_host=None,
        neon_project_id=None, neon_branch_id=None, neon_branch_name=None,
        is_read_only=True, in_transaction=False,
        provider='postgres', is_in_recovery=False,
    )
    errors = accessor.validate_identity(mismatch)
    assert any('Database host mismatch' in e for e in errors), errors


def test_validate_identity_postgres_missing_expected_host_fails_closed():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(provider='postgres', expected_database_name='scholarzone')
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='scholarzone', server_version='v', current_user='u',
        server_address='db.example.com', server_port=5432, connection_host=None,
        neon_project_id=None, neon_branch_id=None, neon_branch_name=None,
        is_read_only=True, in_transaction=False,
        provider='postgres', is_in_recovery=False,
    )
    errors = accessor.validate_identity(identity)
    assert any('EXPECTED_DATABASE_HOST is required' in e for e in errors), errors


def test_validate_identity_unknown_provider_rejected():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(provider='mystery', expected_database_name='scholarzone')
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='scholarzone', server_version='v', current_user='u',
        server_address='db.example.com', server_port=5432, connection_host=None,
        neon_project_id=None, neon_branch_id=None, neon_branch_name=None,
        is_read_only=True, in_transaction=False,
    )
    errors = accessor.validate_identity(identity)
    assert any('Unsupported database provider' in e for e in errors), errors


def test_validate_identity_rejects_server_in_recovery():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    cfg = DatabaseConfig(
        provider='postgres',
        expected_database_name='scholarzone',
        expected_database_host='db.example.com',
    )
    accessor = DatabaseAccessor(cfg)
    identity = DatabaseIdentity(
        database_name='scholarzone', server_version='v', current_user='u',
        server_address='db.example.com', server_port=5432, connection_host=None,
        neon_project_id=None, neon_branch_id=None, neon_branch_name=None,
        is_read_only=True, in_transaction=False,
        provider='postgres', is_in_recovery=True,
    )
    errors = accessor.validate_identity(identity)
    assert any('recovery' in e.lower() for e in errors), errors


def test_database_config_provider_default_is_empty():
    from app.services.purge_preflight.config import DatabaseConfig
    assert DatabaseConfig().provider == ''


def test_validate_identity_missing_provider_fails_closed():
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig, DatabaseIdentity
    accessor = DatabaseAccessor(DatabaseConfig(expected_database_name='scholarzone'))
    identity = DatabaseIdentity(
        database_name='scholarzone', server_version='v', current_user='u',
        server_address='db.example.com', server_port=5432, connection_host=None,
        neon_project_id=None, neon_branch_id=None, neon_branch_name=None,
        is_read_only=True, in_transaction=False,
    )
    errors = accessor.validate_identity(identity)
    assert any('Unsupported database provider' in e for e in errors), errors


def test_verify_identity_missing_provider_fails_closed():
    import pytest
    from unittest.mock import MagicMock
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig
    accessor = DatabaseAccessor(DatabaseConfig(expected_database_name='scholarzone'))
    with pytest.raises(ValueError, match='Unsupported database provider'):
        accessor.verify_identity(MagicMock())


def test_verify_identity_unknown_provider_fails_closed():
    import pytest
    from unittest.mock import MagicMock
    from app.services.purge_preflight.database import DatabaseAccessor, DatabaseConfig
    accessor = DatabaseAccessor(DatabaseConfig(provider='mystery', expected_database_name='scholarzone'))
    with pytest.raises(ValueError, match='Unsupported database provider'):
        accessor.verify_identity(MagicMock())


def test_get_pitr_status_missing_provider_fails_closed():
    from unittest.mock import MagicMock
    from app.services.purge_preflight.gate4_backup import get_pitr_status
    conn = MagicMock()
    status, retention, details = get_pitr_status(conn)
    assert status == 'UNVERIFIED'
    assert retention is None
    assert details['provider'] == ''
    assert 'Unsupported database provider' in details['error']
    conn.cursor.assert_not_called()


def test_get_pitr_status_unknown_provider_fails_closed():
    from unittest.mock import MagicMock
    from app.services.purge_preflight.gate4_backup import get_pitr_status
    conn = MagicMock()
    status, retention, details = get_pitr_status(conn, provider='mystery')
    assert status == 'UNVERIFIED'
    assert retention is None
    assert details['provider'] == 'mystery'
    assert 'Unsupported database provider' in details['error']
    conn.cursor.assert_not_called()
