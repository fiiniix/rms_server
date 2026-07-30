"""
websock_kubwa.py - RMS Kubwa multi-relay hardware simulator.

This simulates one gateway interfacing with up to 10 PCS-9611 relays. Each
relay publishes to its own MQTT topic, exactly like real hardware:

    rms/{company_slug}/{relay_code}/{protocol}/{data_type}

Use this when you want to test the multi-relay collector behavior, database
uploads, events, fault records, device status, and GUI/WebSocket updates without
physical relays.
"""
from __future__ import annotations

import argparse
import json
import random
import threading
import time
from datetime import datetime
from typing import Any

import paho.mqtt.client as mqtt

try:
    import tkinter as tk
    from tkinter import ttk
except Exception:  # pragma: no cover - headless hosts
    tk = None
    ttk = None

from websock import MODES, RelayProfile, RelaySimulator, make_mqtt_client

MAX_RELAYS = 10
DEFAULT_RELAY_CODES = [
    "AEDC-KUB-232371",
    "AEDC-KUB-232372",
    "AEDC-KUB-232373",
    "AEDC-KUB-232374",
    "AEDC-KUB-232375",
    "AEDC-KUB-232376",
    "AEDC-KUB-232377",
    "AEDC-KUB-232378",
    "AEDC-KUB-232379",
    "AEDC-KUB-232380",
]

DEFAULT_MODE_PATTERN = [
    "normal",
    "normal",
    "voltage_dip",
    "overcurrent",
    "earth_fault",
    "undervoltage",
    "frequency",
    "normal",
    "normal",
    "normal",
]


class MultiRelayGateway:
    def __init__(
        self,
        simulators: list[RelaySimulator],
        broker: str,
        port: int,
        device_id: str,
        interval: float,
        auto_faults: bool = False,
    ):
        if len(simulators) > MAX_RELAYS:
            raise ValueError(f"A simulated gateway supports up to {MAX_RELAYS} relays")
        self.simulators = simulators
        self.broker = broker
        self.port = port
        self.device_id = device_id
        self.interval = interval
        self.auto_faults = auto_faults
        self.running = False
        self.status_callback = None
        self.client = make_mqtt_client(device_id)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self._tick = 0

    def topic(self, simulator: RelaySimulator, data_type: str) -> str:
        p = simulator.profile
        return f"{p.topic_root}/{p.company_slug}/{p.relay_code}/{p.protocol}/{data_type}"

    def start(self) -> None:
        self.running = True
        while self.running:
            try:
                self.client.connect(self.broker, self.port, 60)
                self.client.loop_start()
                self._publish_loop()
            except Exception as exc:
                self._notify(f"MQTT error: {exc}; retrying in 5s")
                time.sleep(5)
            finally:
                try:
                    self.client.loop_stop()
                    self.client.disconnect()
                except Exception:
                    pass

    def stop(self) -> None:
        self.running = False

    def set_mode(self, relay_code: str, mode: str) -> None:
        for simulator in self.simulators:
            if simulator.profile.relay_code == relay_code:
                simulator.set_mode(mode)
                self._notify(f"{relay_code} -> {MODES[mode]}")
                return
        raise ValueError(f"Unknown relay {relay_code}")

    def _publish_loop(self) -> None:
        while self.running:
            if self.auto_faults and self._tick > 0 and self._tick % 12 == 0:
                self._randomize_one_relay()

            summaries = []
            for simulator in self.simulators:
                data = simulator.build_data()
                self.client.publish(self.topic(simulator, "data"), json.dumps(data), qos=1)

                event = simulator.maybe_event()
                if event:
                    self.client.publish(self.topic(simulator, "event"), json.dumps(event), qos=1)

                fault = simulator.maybe_fault(data)
                if fault:
                    self.client.publish(self.topic(simulator, "fault"), json.dumps(fault), qos=1)

                if self._tick == 0 or self._tick % max(1, int(30 / self.interval)) == 0:
                    status = simulator.build_status()
                    status["device_id"] = self.device_id
                    self.client.publish(self.topic(simulator, "status"), json.dumps(status), qos=1)

                summaries.append(
                    f"{simulator.profile.relay_code}:"
                    f"{data.get('active_power', 0):.2f}MW/"
                    f"{data.get('comms_quality', 0):.0f}%"
                )

            self._notify("Published " + " | ".join(summaries[:4]) + (" ..." if len(summaries) > 4 else ""))
            self._tick += 1
            time.sleep(self.interval)

    def _randomize_one_relay(self) -> None:
        simulator = random.choice(self.simulators)
        mode = random.choices(
            population=["normal", "voltage_dip", "overcurrent", "earth_fault", "undervoltage", "frequency"],
            weights=[5, 2, 1, 1, 2, 1],
            k=1,
        )[0]
        simulator.set_mode(mode)
        self._notify(f"Auto scenario: {simulator.profile.relay_code} -> {MODES[mode]}")

    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        self._notify(f"Connected to MQTT rc={rc}; gateway has {len(self.simulators)} relays")
        for simulator in self.simulators:
            client.subscribe(self.topic(simulator, "command"), qos=1)

    def _on_message(self, client, userdata, msg) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            payload = {"type": "raw", "payload": msg.payload.decode("utf-8", "ignore")}

        relay_code = self._relay_from_topic(msg.topic)
        simulator = self._find_simulator(relay_code)
        if not simulator:
            return
        event = simulator.apply_command(payload)
        client.publish(self.topic(simulator, "event"), json.dumps(event), qos=1)
        self._notify(f"{relay_code}: {event['description']}")

    def _relay_from_topic(self, topic: str) -> str:
        parts = topic.split("/")
        return parts[2] if len(parts) >= 3 else ""

    def _find_simulator(self, relay_code: str) -> RelaySimulator | None:
        for simulator in self.simulators:
            if simulator.profile.relay_code == relay_code:
                return simulator
        return None

    def _notify(self, message: str) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        if self.status_callback:
            self.status_callback(message)


class MultiRelayGui:
    def __init__(self, gateway: MultiRelayGateway):
        if tk is None or ttk is None:
            raise RuntimeError("tkinter is not available on this host")
        self.gateway = gateway
        self.root = tk.Tk()
        self.root.title("RMS Kubwa Multi-Relay Gateway Simulator")
        self.root.geometry("760x560")
        self.root.configure(bg="#111827")
        self.status_var = tk.StringVar(value="Starting multi-relay simulator")
        self.selected_relay = tk.StringVar(value=gateway.simulators[0].profile.relay_code)
        self.mode_vars: dict[str, tk.StringVar] = {}
        self.reading_vars: dict[str, tk.StringVar] = {}
        self.gateway.status_callback = self._set_status_threadsafe
        self._build()

    def run(self) -> None:
        thread = threading.Thread(target=self.gateway.start, daemon=True)
        thread.start()
        self._refresh()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.mainloop()

    def _build(self) -> None:
        header = tk.Frame(self.root, bg="#0f172a", padx=16, pady=14)
        header.pack(fill="x")
        tk.Label(header, text="RMS Kubwa Multi-Relay Gateway Simulator", bg="#0f172a", fg="#e5e7eb", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(header, text=f"Gateway: {self.gateway.device_id} | Relays: {len(self.gateway.simulators)}", bg="#0f172a", fg="#93c5fd", font=("Consolas", 9)).pack(anchor="w", pady=(4, 0))

        main = tk.Frame(self.root, bg="#111827")
        main.pack(fill="both", expand=True, padx=16, pady=12)

        table = tk.Frame(main, bg="#111827")
        table.pack(side="left", fill="both", expand=True)
        for col, label in enumerate(["Relay", "Mode", "Readings"]):
            tk.Label(table, text=label, bg="#111827", fg="#d1d5db", font=("Segoe UI", 9, "bold")).grid(row=0, column=col, sticky="w", padx=4, pady=4)

        for row, simulator in enumerate(self.gateway.simulators, start=1):
            code = simulator.profile.relay_code
            self.mode_vars[code] = tk.StringVar(value=MODES[simulator.state.mode])
            self.reading_vars[code] = tk.StringVar(value="waiting")
            tk.Radiobutton(table, text=code, variable=self.selected_relay, value=code, bg="#111827", fg="#e5e7eb", selectcolor="#1f2937", activebackground="#111827", activeforeground="#ffffff").grid(row=row, column=0, sticky="w", padx=4, pady=3)
            tk.Label(table, textvariable=self.mode_vars[code], bg="#111827", fg="#93c5fd", width=24, anchor="w").grid(row=row, column=1, sticky="w", padx=4)
            tk.Label(table, textvariable=self.reading_vars[code], bg="#111827", fg="#d1d5db", width=34, anchor="w", font=("Consolas", 8)).grid(row=row, column=2, sticky="w", padx=4)

        controls = tk.Frame(main, bg="#111827")
        controls.pack(side="right", fill="y", padx=(16, 0))
        tk.Label(controls, text="Set selected relay", bg="#111827", fg="#d1d5db", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))
        for mode in MODES:
            tk.Button(controls, text=MODES[mode], command=lambda m=mode: self._set_selected(m), bg=self._mode_color(mode), fg="white", activebackground=self._mode_color(mode), relief="flat", width=26, pady=6).pack(pady=3)

        footer = tk.Frame(self.root, bg="#111827")
        footer.pack(fill="x", padx=16, pady=(0, 12))
        tk.Label(footer, textvariable=self.status_var, bg="#111827", fg="#9ca3af", anchor="w", wraplength=720, font=("Consolas", 8)).pack(fill="x")

    def _set_selected(self, mode: str) -> None:
        relay_code = self.selected_relay.get()
        self.gateway.set_mode(relay_code, mode)
        self.mode_vars[relay_code].set(MODES[mode])

    def _refresh(self) -> None:
        for simulator in self.gateway.simulators:
            data = simulator.build_data()
            code = simulator.profile.relay_code
            self.mode_vars[code].set(MODES[simulator.state.mode])
            self.reading_vars[code].set(
                f"P={data.get('active_power', 0):.2f}MW Ia={data.get('current_a', 0):.0f}A "
                f"V={data.get('voltage_ab', 0):.1f}kV Q={data.get('comms_quality', 0):.0f}%"
            )
        self.root.after(1000, self._refresh)

    def _set_status_threadsafe(self, message: str) -> None:
        self.root.after(0, self.status_var.set, f"[{datetime.now().strftime('%H:%M:%S')}] {message}")

    def _mode_color(self, mode: str) -> str:
        return {
            "normal": "#16a34a",
            "outage": "#dc2626",
            "voltage_dip": "#f97316",
            "overcurrent": "#7c3aed",
            "earth_fault": "#b45309",
            "undervoltage": "#2563eb",
            "frequency": "#0891b2",
            "comms_fail": "#475569",
        }[mode]

    def _close(self) -> None:
        self.gateway.stop()
        self.root.destroy()


def build_simulators(args: argparse.Namespace) -> list[RelaySimulator]:
    relay_codes = [code.strip() for code in args.relays.split(",") if code.strip()]
    if not relay_codes:
        relay_codes = DEFAULT_RELAY_CODES[: args.count]
    relay_codes = relay_codes[:MAX_RELAYS]

    simulators = []
    for index, code in enumerate(relay_codes):
        protocol = "iec_103" if args.mixed_protocols and index % 2 else args.protocol
        profile = RelayProfile(
            relay_code=code,
            company_slug=args.company,
            protocol=protocol,
            device_id=args.device_id,
            nominal_current_a=315.0 + index * 35,
            rated_current_a=630.0 + index * 25,
            ip_address=f"192.168.10.{110 + index}",
        )
        simulator = RelaySimulator(profile, interval=args.interval)
        simulator.set_mode(DEFAULT_MODE_PATTERN[index % len(DEFAULT_MODE_PATTERN)] if args.scenario else "normal")
        simulators.append(simulator)
    return simulators


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RMS Kubwa multi-relay hardware simulator")
    parser.add_argument("--broker", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--company", default="aedc")
    parser.add_argument("--device-id", default="AEDC-KUBWA-FCT-K2")
    parser.add_argument("--protocol", default="modbus_rtu", choices=["modbus_rtu", "iec_103", "modbus_tcp"])
    parser.add_argument("--mixed-protocols", action="store_true", help="Alternate Modbus RTU and IEC-103 topics")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--count", type=int, default=5, help="Number of default relays to simulate, max 10")
    parser.add_argument("--relays", default="AEDC-KUB-232371,AEDC-KUB-232372,AEDC-KUB-232373,AEDC-KUB-232374,AEDC-KUB-232375,AEDC-KUB-232376,AEDC-KUB-232377,AEDC-KUB-232378,AEDC-KUB-232379,AEDC-KUB-232380", help="Comma-separated relay codes. Overrides --count")
    parser.add_argument("--scenario", action="store_true", help="Start relays in varied modes")
    parser.add_argument("--auto-faults", action="store_true", help="Periodically change one relay mode")
    parser.add_argument("--no-gui", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    args.count = max(1, min(MAX_RELAYS, args.count))
    simulators = build_simulators(args)
    gateway = MultiRelayGateway(
        simulators=simulators,
        broker=args.broker,
        port=args.port,
        device_id=args.device_id,
        interval=args.interval,
        auto_faults=args.auto_faults,
    )
    if args.no_gui:
        gateway.start()
    else:
        MultiRelayGui(gateway).run()


if __name__ == "__main__":
    main()
