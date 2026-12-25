"""Runs croniter's own test suite, as installed, against croniter_blood (or, with --original, against croniter)."""
import os, re, shutil, subprocess, sys, tempfile
import croniter

here = os.path.dirname(os.path.abspath(__file__))
source = os.path.join(os.path.dirname(croniter.__file__), "tests")
with tempfile.TemporaryDirectory(dir=here) as tmp:
    root = os.path.join(tmp, "run")
    if "--original" in sys.argv:
        shutil.copytree(os.path.dirname(source), os.path.join(root, "croniter"))
        package = "croniter"
    else:
        package = "croniter_blood"
        shutil.copytree(os.path.join(here, package), os.path.join(root, package))
        shutil.copytree(source, os.path.join(root, package, "tests"), dirs_exist_ok=True)
        for name in os.listdir(os.path.join(root, package, "tests")):
            path = os.path.join(root, package, "tests", name)
            if name.endswith(".py"):
                with open(path) as f:
                    text = f.read()
                with open(path, "w") as f:
                    f.write(re.sub(r"\bfrom croniter\b", "from croniter_blood", text))
    raise SystemExit(subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-t", root, "-s", os.path.join(root, package, "tests")],
        cwd=root, env={**os.environ, "PYTHONPATH": root}).returncode)
