"""Cloud entrypoint: validate mounted storage, lock, backup/migrate, serve one worker."""
import os
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps/api/src"), str(ROOT / "algorithms/src")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--backup-only", action="store_true", help="Create a native online backup and exit")
    actions.add_argument("--restore-backup", help="Restore under the exclusive volume lock and EXIT; never starts the server")
    args = parser.parse_args()
    if os.environ.get("SKILLSMAP_ENV") != "production":
        raise RuntimeError("Cloud entrypoint requires SKILLSMAP_ENV=production")
    from skillsmap.core.config import Settings
    from skillsmap.core.cloud_deployment import instance_lock, prepare_sqlite, backup_sqlite, restore_sqlite

    settings = Settings.environment()
    directory = Path(settings.data_dir).resolve()
    mount = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "")
    if not mount or directory != Path(mount).resolve() or not directory.is_dir():
        raise RuntimeError("SKILLSMAP_DATA_DIR must equal the attached RAILWAY_VOLUME_MOUNT_PATH")
    if args.backup_only:
        print("Backup created: " + str(backup_sqlite(settings)), flush=True)
        return
    port = int(os.environ.get("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise RuntimeError("Invalid PORT")
    # Never expose credentials in startup output or enable live probes at boot.
    with instance_lock(directory):
        if args.restore_backup:
            restore_sqlite(settings, args.restore_backup)
            print("Restore completed; server remains stopped. Reset the start command before normal deployment.", flush=True)
            return
        result = prepare_sqlite(settings)
        print("Storage ready; revision=" + result["revision"]
              + "; upgrade_backup=" + str(result["backup_created"]), flush=True)
        from skillsmap.api.application import create_app
        import uvicorn
        uvicorn.run(create_app(settings), host="0.0.0.0", port=port, workers=1,
                    proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
