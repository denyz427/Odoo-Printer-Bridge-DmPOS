"""The "one DmPOS per PC" guard (app/winutil.py): a second Windows user is not refused but waits and takes over.
Mutex and other session are simulated (another socket holds the marker; create_app_mutex is replaced).
Run: python tests/test_instance.py"""
import socket, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import winutil


def _port_empty() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _prepare(windows: bool, mutex_fresh: bool) -> None:
    """Initial state: holding nothing yet, on a free marker port."""
    if winutil._instance_socket is not None:
        winutil._instance_socket.close()
    winutil._instance_socket = None
    winutil.INSTANCE_PORT = _port_empty()
    winutil.IS_WINDOWS = windows
    winutil.create_app_mutex = lambda: mutex_fresh


def _hold_marker() -> socket.socket:
    """Another user's DmPOS: holds this PC's marker socket."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", winutil.INSTANCE_PORT))
    s.listen(1)
    return s


def test_first_becoming_owner():
    _prepare(windows=True, mutex_fresh=True)
    assert winutil.claim_instance() == winutil.INSTANCE_OWNER
    assert winutil.take_over_instance(), "the owner stays the owner"


def test_opened_two_times_by_user_that_same():
    _prepare(windows=True, mutex_fresh=False)          # this session's mutex already exists
    assert winutil.claim_instance() == winutil.INSTANCE_SAME_SESSION
    assert winutil._instance_socket is None, "does not touch the marker socket"


def test_user_windows_other_waiting_ago_taking_over():
    _prepare(windows=True, mutex_fresh=True)           # this session has no DmPOS yet ...
    other = _hold_marker()                          # ... but another user is running it
    try:
        assert winutil.claim_instance() == winutil.INSTANCE_OTHER_SESSION, "not 'already running'"
        assert not winutil.take_over_instance(), "while the other user still runs it: not possible yet"
    finally:
        other.close()                                  # the other user's DmPOS is closed
    assert winutil.take_over_instance(), "after that this DmPOS takes over"
    second = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        second.bind(("127.0.0.1", winutil.INSTANCE_PORT))
        raise AssertionError("the marker must be held by this DmPOS")
    except OSError:
        pass
    finally:
        second.close()


def test_outside_windows_socket_in_use_means_already_running():
    _prepare(windows=False, mutex_fresh=True)
    other = _hold_marker()
    try:
        assert winutil.claim_instance() == winutil.INSTANCE_SAME_SESSION
    finally:
        other.close()


def test_main_employing_third_role():
    code = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    for content in ("winutil.claim_instance()", "winutil.INSTANCE_SAME_SESSION", "winutil.INSTANCE_OTHER_SESSION",
                "winutil.take_over_instance()", "minimized=args.autostart"):
        assert content in code, content


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("PASS", t.__name__)
    print(f"\n{len(tests)} instance tests passed")
