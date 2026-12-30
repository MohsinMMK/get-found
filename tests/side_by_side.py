"""Runs every test of this folder in several processes at once. An audit watches each page for 13 seconds, so the tests mostly wait.

    python3 tests/side_by_side.py [-j 6] [name-part ...]

`python3 -m unittest discover -s tests` runs the same tests one after another, which takes close to an hour.
"""
import argparse
import concurrent.futures as cf
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def single(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from single(t)
        else:
            yield t


def parts(names):
    """One part per test; a class that prepares something for all its tests stays together."""
    found, count = {}, 0
    for t in single(unittest.defaultTestLoader.discover(str(HERE))):
        if type(t).__module__ == "unittest.loader":
            sys.exit(f"{t.id()} can't be loaded:\n{getattr(t, '_exception', '')}")
        whole = type(t).setUpClass.__func__ is not unittest.TestCase.setUpClass.__func__
        name = f"{type(t).__module__}.{type(t).__qualname__}" if whole else t.id()
        if not names or any(n in t.id() for n in names):
            found[name] = found.get(name, 0) + 1
            count += 1
    return found, count


def run(name):
    start = time.time()
    r = subprocess.run([sys.executable, "-m", "unittest", name], cwd=HERE, capture_output=True, text=True)
    ran = re.search(r"^Ran (\d+) tests?", r.stderr, re.M)
    skipped = re.search(r"skipped=(\d+)", r.stderr)
    return name, r.returncode, int(ran.group(1)) if ran else 0, int(skipped.group(1)) if skipped else 0, time.time() - start, r.stdout + r.stderr


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-j", type=int, default=6, help="how many at once (default 6)")
    ap.add_argument("names", nargs="*", help="only tests with one of these in their name")
    a = ap.parse_args()
    start, (todo, count) = time.time(), parts(a.names)
    if not count:
        sys.exit("No test has that name.")
    order = sorted(todo, key=lambda n: -todo[n])  # the classes that stay together take longest: first
    done = skipped = 0
    failed = []
    with cf.ThreadPoolExecutor(a.j) as pool:
        for name, code, ran, left_out, took, said in pool.map(run, order):
            done, skipped = done + ran, skipped + left_out
            if code or ran < todo[name] and not left_out:
                failed.append(name)
                print(f"FAILED {name} ({took:.0f} s)\n{said}", flush=True)
            elif took > 60 or left_out:
                print(f"ok {name} ({took:.0f} s{f', {left_out} skipped' if left_out else ''})", flush=True)
    print(f"\nRan {done} of {count} tests in {time.time() - start:.0f} s, {skipped} skipped, {len(failed)} parts failed" + "".join(f"\n  {n}" for n in failed))
    sys.exit(1 if failed or done < count and not skipped else 0)


if __name__ == "__main__":
    main()
