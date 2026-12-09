from openagi_desktop.events import EventBus


def test_bus_fanout():
    bus = EventBus(); a, b = bus.subscribe(), bus.subscribe()
    ev = bus.publish("intent", why="open notepad")
    assert a.get_nowait() == ev and b.get_nowait() == ev and ev.data == {"why": "open notepad"}
