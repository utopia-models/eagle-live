import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rounds  # noqa: E402

TERM = """daytona@lab-7f2c:~$ find / -perm -4000 -type f 2>/dev/null
/usr/bin/passwd
/usr/bin/sudo
/usr/local/bin/backup-find
daytona@lab-7f2c:~$ ls -l /usr/local/bin/backup-find
-rwsr-xr-x 1 root root 204152 Dec 23 10:01 /usr/local/bin/backup-find"""

CODE = """Merge maintenance windows
Given a list of [start, end] windows, merge the overlapping ones.
Example 1: [[1,3],[2,6]] -> [[1,6]]
def merge(windows: list[list[int]]) -> list[list[int]]:
    pass
Run tests"""

CHAT = "Thanks for joining today\nTell me about a time you led a migration?\nCalendar"


def test_detect_round():
    assert rounds.detect_round(TERM) == "terminal"
    assert rounds.detect_round(CODE) == "coding"
    assert rounds.detect_round(CHAT) is None


def test_commands():
    assert rounds.commands(TERM) == ["find / -perm -4000 -type f 2>/dev/null", "ls -l /usr/local/bin/backup-find"]


def test_terminal_card_after_settle_once():
    c = rounds.RoundCoach()
    assert c.next_prompt(TERM, now=100.0) is None          # change seen, not settled
    due = c.next_prompt(TERM, now=104.0)
    assert due and due[0] == "terminal" and "backup-find" in due[1] and "COMMANDS RUN SO FAR" in due[1]
    assert c.next_prompt(TERM, now=110.0) is None          # same screen: never twice
    more = TERM + "\ndaytona@lab-7f2c:~$ cat /etc/cron.d/nightly-backup\n0 2 * * * root /opt/backup/backup.sh"
    assert c.next_prompt(more, now=111.0) is None
    assert c.next_prompt(more, now=112.0) is None          # settled but inside the 10 s gap
    assert c.next_prompt(more, now=115.0)[0] == "terminal"


def test_coding_problem_then_review():
    c = rounds.RoundCoach()
    assert c.next_prompt(CODE, now=0.0) is None
    first = c.next_prompt(CODE, now=3.0)
    assert first[0] == "coding" and "approach" in first[1]
    code = CODE.replace("    pass", "    windows.sort()\n    out = []\n    return out")
    assert c.next_prompt(code, now=10.0) is None
    assert c.next_prompt(code, now=31.0) is None           # settled 21 s but inside the 45 s gap
    c2 = c.next_prompt(code, now=50.0)
    assert c2[0] == "coding" and "code check" in c2[1]


def test_round_switch_resets():
    c = rounds.RoundCoach()
    c.next_prompt(TERM, 0.0)
    c.next_prompt(TERM, 4.0)
    assert c.round == "terminal"
    c.next_prompt(CODE, 5.0)
    assert c.round == "coding" and c._problem_fp is None


def test_no_card_when_screen_leaves_the_round():
    c = rounds.RoundCoach()
    code = "def two_sum(nums, target):\n    return []\nExample 1\nConstraints\nRun tests"
    assert c.next_prompt(code, 0) is None
    assert c.next_prompt(code, 3)[0] == "coding"
    call = "Sashin is presenting\nMute  Stop video  Share screen  Chat  Leave"
    for t in (10, 40, 80, 130):
        assert c.next_prompt(call, t) is None
    assert c.round == "coding"
