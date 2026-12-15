"""Helpers and manual demo runner for the overlay."""
from __future__ import annotations

import sys
import time

from deskreins.config import Config
from deskreins.events import EventBus
from deskreins.overlay.controller import start_overlay
from deskreins.safety.approval import ApprovalBroker
from deskreins.safety.control import ControlState
from deskreins.safety.policy import AppPolicy


def run_overlay_demo(duration_s: float = 30.0) -> None:
    bus = EventBus()
    cfg = Config()
    policy = AppPolicy(cfg)
    broker = ApprovalBroker(bus, policy)
    control = ControlState(bus)
    start_overlay(bus, cfg, broker, control)
    bus.publish("client", name="demo")
    bus.publish("plan", plan="Demo overlay sequence", step=1)
    bus.publish("intent", tool="click", why="Demonstrating overlay visibility")
    bus.publish("action_started", tool="click", point=(400, 300), app="notepad.exe")
    time.sleep(0.5)
    bus.publish("action_done", tool="click", ok=True, summary="clicked demo")
    time.sleep(duration_s)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        run_overlay_demo(10.0)
