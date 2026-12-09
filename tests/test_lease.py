import threading
import time

from openagi_desktop.safety.lease import InputLease

NAME = "Local\\oad-test"


def on_thread(fn):
    """Run fn on its own dedicated thread (named mutexes are re-entrant per thread)."""
    box = []
    t = threading.Thread(target=lambda: box.append(fn()))
    t.start()
    t.join()
    return box[0]


def test_lease_exclusive_and_idle_release():
    a = InputLease(name=NAME, idle_release_s=0.3, client="A")
    b = InputLease(name=NAME, idle_release_s=0.3, client="B")
    assert on_thread(a.acquire)[0]
    ok, holder = on_thread(b.acquire)
    assert not ok and holder == "A"
    time.sleep(0.6)
    assert on_thread(b.acquire)[0]
    b.release()


def test_touch_keeps_lease():
    n = NAME + "-touch"
    a = InputLease(name=n, idle_release_s=0.4, client="A")
    b = InputLease(name=n, idle_release_s=0.4, client="B")
    assert on_thread(a.acquire)[0]
    for _ in range(4):
        time.sleep(0.2)
        a.touch()
    ok, holder = on_thread(b.acquire)
    assert not ok and holder == "A"
    a.release()


def test_release_from_other_thread_frees():
    n = NAME + "-rel"
    a = InputLease(name=n, idle_release_s=30, client="A")
    b = InputLease(name=n, idle_release_s=30, client="B")
    assert on_thread(a.acquire)[0]
    on_thread(a.release)
    ok, _ = on_thread(b.acquire)
    assert ok
    b.release()


def test_reacquire_by_same_lease_is_ok():
    n = NAME + "-same"
    a = InputLease(name=n, idle_release_s=30, client="A")
    assert a.acquire()[0] and a.acquire() == (True, "A")
    a.release()


def test_held_and_on_release_callback():
    import uuid
    a = InputLease(name=NAME + "-cb-" + uuid.uuid4().hex, idle_release_s=0.3, client="A")
    released = []
    a.on_release = lambda: released.append(1)
    assert not a.held
    assert a.acquire()[0] and a.held
    time.sleep(0.7)  # idle release
    assert not a.held and released == [1]
    assert a.acquire()[0]
    a.release()
    assert released == [1, 1]
