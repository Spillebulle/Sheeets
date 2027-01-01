"""What a round found, in capitals at the top of the run's summary and in result.md / result.json (artifact RESULT).

On a qa- branch the run is green whatever it finds (no "Run failed" mail): a green tick says only that the round ran.  So every job's own log is read here:
FOUND   the job says that something is wrong in the app (BAD, LOST)
BROKE   the job itself failed, stopped before its end, or said nothing at all: no build, no emulator, no result
CLEAN   it ran to its end and every line is good
Jobs of an older build stand apart: they are there to show that the test finds the fault.

    python tools/qa/result.py <run id>          in the workflow, or by hand for any run; needs gh
"""
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

REPO = os.environ.get("GITHUB_REPOSITORY", "Spillebulle/Sheeets")
GOOD = re.compile(r"^\s*(?:[0-9.]+\s+)?(ok  ?\S|all right\b|kept\b|STROKE kept)")
WRONG = re.compile(r"^\s*(?:[0-9.]+\s+)?(BAD\b|LOST\b|STROKE LOST|[1-9][0-9]* BAD\b)|^ok  kept \d+, lost [1-9]")
STOPPED = re.compile(r"to the end|\(stopped\)|Target crashed|page\.waitFor\w*: Timeout")
SILENT = {"pick", "beta"}   # they have no verdict of their own: what they make is the result
OLDER = re.compile(r"\((OLD|PRIOR|BETA)\b")


def gh(*args):
    for _ in range(4):
        r = subprocess.run(["gh", "api", *args], capture_output=True)
        if r.returncode == 0:
            return r.stdout.decode("utf-8", "replace")
    raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[:200])


def judge(name, conclusion, steps, log):
    """One job: its verdict, and the lines that say why."""
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ", "", l)).rstrip() for l in log.splitlines()]
    said = [l for l in lines if not l.startswith("before| ")]     # the build before, which has to fail
    wrong = [l for l in said if WRONG.search(l)]
    stopped = [l for l in wrong if STOPPED.search(l)]
    found = [l for l in wrong if l not in stopped and not re.match(r"^\s*(?:[0-9.]+\s+)?[0-9]+ BAD\b", l)]
    good = sum(bool(GOOD.search(l)) for l in said)
    failed = [s["name"] for s in steps if s.get("conclusion") in ("failure", "cancelled", "timed_out")]
    broke = []
    if stopped:
        broke.append("stopped before its end")
    if conclusion != "success" and not wrong:
        broke.append("failed without a verdict" + (f", at: {', '.join(failed)}" if failed else ""))
    if conclusion == "success" and not good and not wrong and name not in SILENT:
        broke.append("ended without a word on what it tested")
    if conclusion in ("cancelled", "timed_out") and "stopped before its end" not in broke:
        broke.append("was cut off")
    return {"name": name, "conclusion": conclusion, "found": found, "broke": broke, "stopped": stopped, "good": good, "failed": failed}


def one(job):
    try:
        log = gh("--allow-escape-sequences", f"repos/{REPO}/actions/jobs/{job['id']}/logs") if "--allow-escape-sequences" in HELP else gh(f"repos/{REPO}/actions/jobs/{job['id']}/logs")
    except RuntimeError as e:
        return {"name": job["name"], "conclusion": job["conclusion"], "found": [], "broke": [f"its log could not be read ({e})"], "stopped": [], "good": 0, "failed": []}
    return judge(job["name"], job["conclusion"], job["steps"], log)


def page(run, jobs, skipped):
    cut = lambda l: l.strip().replace("`", "'")[:220]
    older, tested = [j for j in jobs if OLDER.search(j["name"])], [j for j in jobs if not OLDER.search(j["name"])]
    found, broke = [j for j in tested if j["found"]], [j for j in jobs if j["broke"]]
    clean = [j for j in tested if not j["found"] and not j["broke"]]
    out = []
    out.append(f"# FOUND: SOMETHING IS WRONG IN {len(found)} OF {len(tested)} JOBS ON THE TESTED BUILD" if found else
               "# THE ROUND BROKE: NOTHING WAS TESTED" if not clean else f"# NOTHING FOUND IN THE {len(clean)} JOBS THAT RAN TO THEIR END")
    if broke:
        out.append(f"# BROKE: {len(broke)} OF {len(jobs)} JOBS DID NOT DO THEIR WORK")
    out.append("\nA green tick says only that the round ran. Read this page.\n")
    for title, group in (("FOUND", found), ("BROKE", broke)):
        if group:
            out.append(f"## {title}\n")
        for j in group:
            why = j["found"] if title == "FOUND" else j["stopped"]
            out.append(f"- **{j['name']}**" + (f": {'; '.join(j['broke'])}" if title == "BROKE" else f": {len(why)} lines, {j['good']} good"))
            out += [f"  - `{cut(l)}`" for l in why[:6]] + ([f"  - and {len(why) - 6} more"] if len(why) > 6 else [])
        if group:
            out.append("")
    if clean:
        out.append("## Clean\n\n" + "\n".join(f"- {j['name']}" + (f": {j['good']} good lines" if j["good"] else "") for j in clean) + "\n")
    if older:
        out.append("## Older builds, for comparison\n\n" + "\n".join(f"- {j['name']}: {len(j['found'])} lines of faults, {j['good']} good" for j in older) + "\n")
    out.append(f"Run {run}. Not asked for: {', '.join(sorted(set(skipped))) or 'nothing'}.")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    run = sys.argv[1]
    HELP = subprocess.run(["gh", "api", "--help"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    everything = [json.loads(l) for l in gh("--paginate", f"repos/{REPO}/actions/runs/{run}/jobs?per_page=100", "-q", ".jobs[]|{id,name,status,conclusion,steps}").splitlines() if l]
    done = [j for j in everything if j["status"] == "completed" and j["conclusion"] != "skipped"]
    with ThreadPoolExecutor(6) as pool:
        jobs = sorted(pool.map(one, done), key=lambda j: j["name"])
    jobs = [j for j in jobs if j["name"] != "pick" or j["broke"]]
    text = page(run, jobs, [j["name"] for j in everything if j["conclusion"] == "skipped"])
    with open("result.md", "w", encoding="utf-8") as f:
        f.write(text)
    with open("result.json", "w", encoding="utf-8") as f:
        json.dump({"run": run, "jobs": jobs}, f, indent=1)
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
