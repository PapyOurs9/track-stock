"""
Run before migration 002.
Takes a BACKUP DATABASE of MarketAgent to C:\MarketAgent\backups\.
"""
import sys, os, datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from logging_setup.logger import setup_logger
setup_logger()

from database.db_client import execute_ddl

os.makedirs(r'C:\MarketAgent\backups', exist_ok=True)

ts       = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
bak_file = rf'C:\MarketAgent\backups\MarketAgent_pre_migration002_{ts}.bak'

sql = (
    "BACKUP DATABASE [MarketAgent] "
    f"TO DISK = N'{bak_file}' "
    "WITH NOFORMAT, NOINIT, "
    "NAME = N'MarketAgent-pre-migration-002', "
    "SKIP, NOREWIND, NOUNLOAD, STATS = 10"
)

execute_ddl(sql)
print(f"[OK] Backup: {bak_file}")
