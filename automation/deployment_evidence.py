import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp
from time import monotonic


ROOT = Path(__file__).resolve().parent.parent
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
BROWSER_SPECS = "automation/browser/suites/**/*.test.cjs"


def now():
    return datetime.now(timezone.utc)


def current_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, stderr=subprocess.DEVNULL, text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def working_tree_dirty():
    try:
        return bool(subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=ROOT, stderr=subprocess.DEVNULL,
        ))
    except (OSError, subprocess.CalledProcessError):
        return None


def run_suite(name, command, environment, write_log):
    started = now()
    start_time = monotonic()
    write_log(f"\n=== {name} ===")
    write_log(f"Started {started.isoformat(timespec='seconds')}")
    write_log(subprocess.list2cmdline(command))
    try:
        with subprocess.Popen(
            command, cwd=ROOT, env=environment, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
        ) as process:
            for line in process.stdout:
                write_log(line.rstrip("\r\n"))
            exit_code = process.wait()
    except OSError as error:
        write_log(f"Could not start the test command: {error}")
        exit_code = 1
    duration = round(monotonic() - start_time, 2)
    write_log(f"Finished with exit {exit_code} in {duration:.2f}s")
    return {"name": name, "exit_code": exit_code, "duration_seconds": duration}


def collect_evidence(output_root, commit):
    started = now()
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir = Path(mkdtemp(prefix=started.strftime("%Y%m%dT%H%M%SZ-"), dir=output_root))
    screenshots_dir = run_dir / "screenshots"
    environment = {
        **os.environ,
        "NO_COLOR": "1",
        "PYTHONIOENCODING": "utf-8",
        "SMARTLEDGER_TEST_PYTHON": sys.executable,
        "SMARTLEDGER_TEST_EVIDENCE_DIR": str(screenshots_dir),
    }
    node = shutil.which("node") or "node"
    suites = [
        ("Django", [sys.executable, "manage.py", "test", "automation.django",
                    "--settings=automation.settings", "--verbosity", "2"]),
        ("Playwright", [node, "--test", "--test-concurrency=1", BROWSER_SPECS]),
    ]
    dirty = working_tree_dirty()
    with (run_dir / "execution.log").open("w", encoding="utf-8") as log:
        def write_log(line):
            print(line, file=log, flush=True)
            print(line, flush=True)

        write_log("SmartLedger deployment test evidence")
        write_log(f"Commit {commit}")
        if dirty:
            write_log("This run includes local changes outside the commit.")
        write_log(f"Evidence directory {run_dir}")
        results = [run_suite(name, command, environment, write_log) for name, command in suites]
        screenshots = []
        valid_screenshots = True
        for file in sorted(screenshots_dir.rglob("*.png")):
            with file.open("rb") as stream:
                if stream.read(8) != PNG_SIGNATURE:
                    write_log(f"Invalid PNG {file.name}")
                    valid_screenshots = False
                    continue
            screenshots.append(file.relative_to(run_dir).as_posix())
        if not screenshots:
            write_log("No browser screenshots were captured. Review the Playwright output for startup or test errors.")
        passed = all(suite["exit_code"] == 0 for suite in results) and bool(screenshots) and valid_screenshots
        summary = {
            "commit": commit,
            "working_tree_dirty": dirty,
            "status": "passed" if passed else "failed",
            "started_at": started.isoformat(timespec="seconds"),
            "finished_at": now().isoformat(timespec="seconds"),
            "suites": results,
            "screenshots": screenshots,
        }
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        write_log(f"Overall {summary['status'].upper()} | {len(screenshots)} screenshots")
    return passed


def main():
    parser = argparse.ArgumentParser(description="Run SmartLedger tests and save deployment evidence.")
    parser.add_argument("--output-root", type=Path, default=ROOT / ".local-data" / "test-results" / "deploy")
    parser.add_argument("--commit", default=None)
    args = parser.parse_args()
    return 0 if collect_evidence(args.output_root.resolve(), args.commit or current_commit()) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
