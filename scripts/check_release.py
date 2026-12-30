"""Build and smoke-test a wheel in an isolated environment without network access."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import venv


def run(*args, cwd, env, capture=False):
    return subprocess.run(
        [str(arg) for arg in args], cwd=cwd, env=env, check=True, text=True,
        capture_output=capture,
    ).stdout


def main():
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "FRED_API_KEY", "TUSHARE_TOKEN"):
        env.pop(key, None)
    env["PIP_NO_INDEX"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PIP_NO_CACHE_DIR"] = "1"
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v",
        cwd=root, env=env)
    with tempfile.TemporaryDirectory(prefix="radar-release-") as work:
        workspace = Path(work)
        wheels = workspace / "wheels"
        run(sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps",
            "--no-build-isolation", "--wheel-dir", wheels, root, cwd=workspace, env=env)
        (wheel,) = wheels.glob("risk_intel_radar-*.whl")
        isolated = workspace / "venv"
        venv.EnvBuilder(with_pip=True).create(isolated)
        bin_dir = isolated / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = bin_dir / ("python" + suffix)
        run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel,
            cwd=workspace, env=env)
        run(python, "-m", "pip", "check", cwd=workspace, env=env)
        metadata = run(python, "-c",
                       "import importlib.metadata as m, risk_intel_radar as r; "
                       "d=m.distribution('risk-intel-radar'); "
                       "assert d.version == r.__version__ and not d.requires; "
                       "assert d.metadata['License-Expression'] == 'MIT'; "
                       "assert any(str(f).endswith('/licenses/LICENSE') for f in d.files); "
                       "print(d.version)",
                       cwd=workspace, env=env, capture=True).strip()
        run(bin_dir / ("risk-intel-radar" + suffix), "--help",
            cwd=workspace, env=env, capture=True)
        output = run(bin_dir / ("risk-intel-ashare" + suffix), "--csv",
                     root / "examples" / "ashare_synthetic.csv",
                     cwd=workspace, env=env, capture=True)
        report = json.loads(output)
        if report["observations"] != 6 or report["source_sha256"] is None:
            raise RuntimeError("unexpected result for bundled synthetic CSV")
        radar = bin_dir / ("risk-intel-radar" + suffix)
        baseline = workspace / "baseline.json"
        current = workspace / "compare.json"
        html = workspace / "compare.html"
        run(radar, "--demo", "baseline", "--out", baseline, cwd=workspace, env=env)
        run(radar, "--demo", "--compare", baseline, "--out", current, "--html", html,
            cwd=workspace, env=env)
        snapshot = json.loads(current.read_text(encoding="utf-8"))
        if (snapshot["data_mode"] != "synthetic" or
                snapshot["comparison"]["counts"]["revised"] != 1 or
                "SYNTHETIC DEMO" not in html.read_text(encoding="utf-8")):
            raise RuntimeError("unexpected packaged offline demo comparison")
        print(f"Release smoke passed: {metadata}, wheel metadata, both CLI entry points, synthetic CSV and snapshot comparison")


if __name__ == "__main__":
    main()
