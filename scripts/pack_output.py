"""Publish verified APKs and keep a local, per-application release history."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess


def check_upgrade(previous, app, certificate=None):
    if previous["id"] != app["id"]:
        raise ValueError("previous APK application ID does not match app.id")
    if app["versionCode"] <= previous["versionCode"]:
        raise ValueError(f"versionCode must exceed previous release {previous['versionCode']} for {app['id']}")
    if certificate and certificate != previous["certificateSha256"]:
        raise ValueError("signing certificate differs from previous release")


def check_history(history, app, certificate=None):
    if history.exists():
        previous = json.loads(history.read_text(encoding="utf-8"))
        if (not isinstance(previous, dict) or type(previous.get("versionCode")) is not int
                or not previous.get("certificateSha256") or not previous.get("id")):
            raise ValueError(f"invalid local release history: {history}")
        check_upgrade(previous, app, certificate)


@contextmanager
def release_lock(history, identity):
    if history is None:
        yield
        return
    history.parent.mkdir(parents=True, exist_ok=True)
    # Recheck after Gradle to serialize publishers, not the slow compilation.
    lock = history.with_suffix(".lock")
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError(f"another release is publishing, check {lock}") from None
    try:
        check_history(history, identity, identity["certificateSha256"])
        yield
    finally:
        lock.unlink()


def paths(output):
    return output, Path(str(output) + ".sha256"), Path(str(output) + ".build-info.json")


def publish(repo, snapshot, output, identity, variant, pack_id, sha256, underaligned, history):
    apk, checksum, report = paths(output)
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, stderr=subprocess.DEVNULL,
                                           encoding="ascii").strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=repo, stderr=subprocess.DEVNULL))
    except (OSError, subprocess.CalledProcessError):
        revision = None
        dirty = None
    info = dict(identity, variant=variant, packId=pack_id, sha256=sha256, file=apk.name, commit=revision,
                dirty=dirty, builtAt=datetime.now(timezone.utc).isoformat(), arm64ElfBelow16KB=underaligned)
    encoded = json.dumps(info, indent=2, ensure_ascii=False) + "\n"
    written = []
    with release_lock(history, identity):
        try:
            with snapshot.open("rb") as reader, apk.open("xb") as writer:
                written.append(apk)
                shutil.copyfileobj(reader, writer, length=1024 * 1024)
            for path, text in ((checksum, f"{sha256}  {apk.name}\n"), (report, encoded)):
                with path.open("x", encoding="utf-8", newline="\n") as f:
                    written.append(path)
                    f.write(text)
            if history:
                temp = history.with_suffix(".new")
                with temp.open("x", encoding="utf-8") as f:
                    written.append(temp)
                    f.write(encoded)
                temp.replace(history)
        except BaseException:
            for path in reversed(written):
                path.unlink(missing_ok=True)
            raise
