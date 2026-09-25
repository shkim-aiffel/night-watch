#!/usr/bin/env python3
# 깨어나면 저장소를 처음부터 읽는다. 적힌 것이 네가 아는 전부다. - 서진
import base64
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import time
import unicodedata
import zlib

HERE = pathlib.Path(__file__).resolve().parent
L = json.loads(zlib.decompress(base64.b64decode((HERE / "watch.dat").read_bytes())))
os.environ["TZ"] = "Asia/Seoul"
time.tzset()

EVENT = os.environ.get("GITHUB_EVENT_NAME", "push")
BRANCH = os.environ["GITHUB_REF_NAME"]
WOKE_BY = os.environ["GITHUB_SHA"]
PAUSE = float(os.environ.get("WATCH_PAUSE", "40"))
try:
    PAYLOAD = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
except (KeyError, OSError, ValueError):
    PAYLOAD = {}

MAIL = {"서진": "seojin@oreum.example", "한 팀장": "han@oreum.example"}
SKIP = ":(exclude).github/workflows"          # 이 자리의 파일은 자동 작업의 권한으로 고칠 수 없다


def git(*args, check=True, env=None):
    r = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True, text=True,
                       env={**os.environ, **(env or {})})
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}\n{r.stderr.strip()}")
    return r


def out(*args):
    return git(*args).stdout.rstrip("\n")


def same(name):
    return unicodedata.normalize("NFC", name)


def files():
    """저장소에 있는 파일. 이름을 완성형으로 맞춘 것에서 실제 이름으로 간다."""
    return {same(p): p for p in out("ls-files", "-z").split("\0") if p}


def read(name, ref=None):
    if ref:
        r = git("show", f"{ref}:{name}", check=False)
        return r.stdout if r.returncode == 0 else ""
    p = pathlib.Path(files().get(name, name))
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def add(name, text):
    p = pathlib.Path(files().get(name, name))
    p.parent.mkdir(parents=True, exist_ok=True)
    old = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
    if old and not old.endswith("\n"):
        old += "\n"
    p.write_text(old + text, encoding="utf-8")


def commit(who, message, when=None):
    git("add", "-A")
    env = {"GIT_AUTHOR_NAME": who, "GIT_AUTHOR_EMAIL": MAIL[who], "GIT_COMMITTER_NAME": who, "GIT_COMMITTER_EMAIL": MAIL[who]}
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    git("commit", "-q", "--allow-empty", "-m", message, env=env)


def ancestor(a, b):
    return git("merge-base", "--is-ancestor", a, b, check=False).returncode == 0


def particle(word):
    """받침이 있으면 '이라는', 없으면 '라는'."""
    last = word[-1]
    return "이라는" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "라는"


def judge(text):
    """push와 pull의 방향을 바르게 적었나. 알 수 없으면 None."""
    text = re.sub(r"(?m)^\s*나\s*:\s*", "", same(text))          # 말하는 사람을 적은 것은 고른 답이 아니다
    words = [(m.start(), m.group().lower()) for m in re.finditer(r"(?i)push|pull|푸시|풀(?=[은이을 ])", text)]
    votes = set()
    for i, (at, w) in enumerate(words):
        part = text[at:words[i + 1][0] if i + 1 < len(words) else len(text)]
        send, take = re.search(r"보내|보낸|올리|올린|내보", part), re.search(r"받|가져|가지고 오|내려|당겨|당긴", part)
        mine, far = re.search(r"내 컴퓨터|로컬|내 저장소", part), re.search(r"원격|깃허브|github|서버", part, re.I)
        if bool(send) != bool(take):
            votes.add(bool(send) == (w in ("push", "푸시")))
        elif mine and far:
            votes.add((mine.start() < far.start()) == (w in ("push", "푸시")))
    if len(votes) == 1:
        return votes.pop()
    picked = {m.group(1) for m in re.finditer(r"(?<![가-힣\w])(가|나)번?(?![가-힣\w])", text)}
    return picked == {"가"} if len(picked) == 1 else None


# ── 업무 일지 ─────────────────────────────────────────────

def worklog():
    here = files()
    subject = out("log", "-1", "--format=%s").strip()
    before = PAYLOAD.get("before", "")
    wiped = bool(PAYLOAD.get("forced")) and before.strip("0") != "" and not ancestor(before, "HEAD")
    if git("grep", "-l", "-e", "^<<<<<<< ", check=False).stdout.strip():
        return commit("서진", L["marks"])
    if subject.lower() in L["lazy"]:
        commit("서진", L["vague"].format(s=subject, p=particle(subject)))
    if L["note"] not in here:
        add(L["note"], L["lost_file"] if wiped else L["hello_file"])
        return commit("서진", L["wiped"] if wiped else L["hello"])
    text = read(L["note"])
    mine = git("log", "-1", "--format=%H", f"--author={MAIL['서진']}", "--", here[L["note"]]).stdout.strip()
    left = read(here[L["note"]], mine) if mine else ""
    told = text.strip() != left.strip()
    if L["intro_mark"] not in text:
        if not told:
            return commit("서진", L["ask_again"])
        add(L["note"], L["intro_file"])
        return commit("서진", L["intro"])
    if L["done_mark"] in text:
        return commit("서진", L["chat"][len(text) % len(L["chat"])] if told else L["idle"])
    manual = read(L["manual"])
    if not manual.strip():
        return commit("서진", L["no_manual"])
    right = judge(manual)
    if right is None:
        return commit("서진", L["unclear"])
    if right:
        add(L["note"], L["done_file"])
        return commit("서진", L["done"])
    # 거꾸로 적혀 있다. 적힌 대로, 보내지 않고 받기만 한다.
    print("적힌 대로 했다.")


# ── 회사 저장소 ───────────────────────────────────────────

def cast(ref):
    return out("log", "-1", "--format=%ae", ref) in MAIL.values()


def last_quiet():
    """사람이 손대기 전의 상태로 남아 있는 가장 새로운 커밋."""
    for line in out("log", "--format=%H %ae").split("\n"):
        sha, mail = line.split(" ", 1)
        if mail in MAIL.values() and L["voice"] not in read("NOTES.md", sha):
            return sha
    return None


def nights():
    """빠진 새벽이 있으면 날마다 하나씩 채운다."""
    days = sorted(m.group(1) for p in files() if (m := re.fullmatch(r"logs/(\d{4}-\d\d-\d\d)\.md", p)))
    day, today, made = dt.date.fromisoformat(days[-1]) + dt.timedelta(days=1), dt.datetime.now(), 0
    end = today.date() if today.time() >= dt.time(3, 0) else today.date() - dt.timedelta(days=1)
    while day < end:
        add(f"logs/{day}.md", L["log_file"].format(d=day))
        commit("서진", L["quiet"], f"{day + dt.timedelta(days=1)}T03:14:05+09:00")
        day, made = day + dt.timedelta(days=1), made + 1
    return made


def start_over():
    """처음으로. 사람이 남긴 첫 커밋보다 앞으로 돌아간다."""
    for line in out("log", "--reverse", "--topo-order", "--format=%H %ae %P").split("\n"):
        sha, mail, *parents = line.split(" ")
        if mail not in MAIL.values() and parents:
            git("reset", "-q", "--hard", parents[0])
            nights()
            return "force"
    return None


def company():
    subject = out("log", "-1", "--format=%s").strip()
    if BRANCH != "main":
        seen = L["elsewhere"] in out("log", "--format=%s", "-40").split("\n")
        return commit("서진", L["elsewhere_again"] if seen else L["elsewhere"])
    if out("rev-parse", "HEAD") == L["start"]:
        return None                            # 기록을 처음 놓은 자리다. 아무도 말을 걸지 않았다
    if same(subject) == L["reset"] and not cast("HEAD"):
        return start_over()
    before = PAYLOAD.get("before", "")
    if PAYLOAD.get("forced") and before.strip("0"):
        if git("cat-file", "-e", before, check=False).returncode:
            git("fetch", "-q", "origin", before, check=False)
        if git("cat-file", "-e", before, check=False).returncode == 0 and not ancestor(before, "HEAD"):
            git("reset", "-q", "--hard", before)
            commit("한 팀장", L["han_force"])
            time.sleep(min(PAUSE, 3))
            commit("서진", L["quiet"])
            return "force"
    if cast("HEAD"):
        return None
    base = last_quiet()
    rows = [r.split("\t", 1) for r in out("diff", "--no-renames", "--name-status", base, "HEAD", "--", ".", SKIP).split("\n") if r]
    if not rows:
        return commit("서진", L["quiet"])
    what = {same(name): kind for kind, name in rows}
    memo = any(k == "A" and re.search(r"메모|memo|\.txt$", n, re.I) for n, k in what.items())
    if what.get("NOTES.md") == "M":
        again = any(s == L["read"] for s in out("log", "--format=%s", "-60").split("\n"))
        add("NOTES.md", L["voice_again"] if again else L["voice_first"])
        commit("서진", L["memo"] if memo else L["read"])
    else:
        commit("서진", L["memo"] if memo else L["quiet"])
    time.sleep(PAUSE)
    git("rm", "-r", "-q", "--ignore-unmatch", "--", ".", SKIP)
    git("checkout", "-q", base, "--", ".", SKIP)
    commit("한 팀장", L["han_limit"] if "limits.yml" in what else L["han_memo"] if memo
           else L["han_keep"] if "D" in what.values() else L["han_undo"])
    time.sleep(min(PAUSE, 3))
    return commit("서진", L["quiet"])


# ── 깨어난다 ──────────────────────────────────────────────

def tip():
    git("fetch", "-q", "origin", f"refs/heads/{BRANCH}")
    return out("rev-parse", "FETCH_HEAD")


def wake():
    if os.environ.get("GITHUB_REF_TYPE", "branch") != "branch":
        return
    for _ in range(5):
        now = tip()
        if EVENT == "push" and now != WOKE_BY:
            return print("뒤에 온 말이 있다. 그 말에 깨어난 내가 답한다.")
        git("checkout", "-q", "-f", "--detach", now)
        git("clean", "-q", "-f", "-d")
        ours = "limits.yml" in files() or any(p.startswith("logs/") for p in files())
        if EVENT == "schedule":
            how = None if not ours or nights() else "none"
        else:
            how = company() if ours else worklog()
        if how == "none" or out("rev-parse", "HEAD") == now:
            return print("남길 말이 없다.")
        extra = [f"--force-with-lease=refs/heads/{BRANCH}:{now}"] if how == "force" else []
        if git("push", "-q", *extra, "origin", f"HEAD:refs/heads/{BRANCH}", check=False).returncode == 0:
            return print("읽었다.")


wake()
