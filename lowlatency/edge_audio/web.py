"""Serve the local control panel and its versioned settings API."""

from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
from threading import Lock

from historical_catalog import catalog, draft
from profile_library import ProfileLibrary, preview
from settings import DEFAULT, FIELDS, FIXED, MODES, RevisionMismatch


UI = Path(__file__).resolve().parents[1] / "ui"
FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
         "/app.js": ("app.js", "text/javascript")}
MAX_BODY = 4096
MAX_SWEEP_BODY = 32 * 1024
PORT = 43131
HOST = f"127.0.0.1:{PORT}"
ORIGIN = "http://" + HOST
PACKETS = re.compile(r"/api/packets(?:\?after=([0-9]{1,12}))?\Z")
RECORDING_ID = re.compile(r"[0-9a-f]{16}")
WINDOWS = re.compile(rf"/api/harness/windows(?:\?recording=({RECORDING_ID.pattern}))?\Z")
SAVED_WINDOWS = re.compile(rf"/api/harness/(latest|completed)-windows(?:\?recording=({RECORDING_ID.pattern}))?\Z")


def stop_id(payload, key, pattern):
    if payload == {}:
        return None
    if (not isinstance(payload, dict) or payload.keys() != {key}
            or not isinstance(payload[key], str) or not pattern.fullmatch(payload[key])):
        raise ValueError(f"Use an empty object or include the active {key} ID.")
    return payload[key]


def serve(config, playback, harness, sweep, radio, trace, ready):
    from session import CHOICES, DEFAULT as HARNESS_DEFAULT, ONE_PASS, RecorderBusy, save_recorder
    from sweep import MAX_ARMS, RUN_ID, plan, windows_filename

    sweep_history = re.compile(rf"/api/sweeps(?:\?before=({RUN_ID.pattern}))?")
    sweep_page = re.compile(rf"/api/sweep\?run=({RUN_ID.pattern})(?:&before=([1-9][0-9]{{0,2}}))?")
    sweep_receipt = re.compile(rf"/api/sweep/receipt(?:\?run=({RUN_ID.pattern}))?")
    sweep_windows = re.compile(rf"/api/sweep/windows\?run=({RUN_ID.pattern})&arm=([1-9][0-9]{{0,2}})")

    token = secrets.token_urlsafe(24)
    service_id = secrets.token_hex(12)
    assets = {path: ((UI / filename).read_bytes(), content_type)
              for path, (filename, content_type) in FILES.items()}
    panel_revision = sha256(b"".join(sha256(data).digest() for data, _ in assets.values())).hexdigest()
    html, content_type = assets.pop("/")
    for path in assets:
        html = html.replace(f'"{path}"'.encode(), f'"{path}?v={panel_revision}"'.encode())
    panel = {f"{path}?v={panel_revision}": asset for path, asset in assets.items()}
    panel["/"] = (html, content_type)
    actions = Lock()
    library = ProfileLibrary(config.path.with_name("profiles.json"), UI.parent)

    class Handler(BaseHTTPRequestHandler):
        def begin_response(self, status, length, content_type, filename=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; frame-ancestors 'none'; object-src 'none'")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()

        def send_data(self, status, data, content_type):
            self.begin_response(status, len(data), content_type + "; charset=UTF-8")
            self.wfile.write(data)

        def send_json(self, status, data):
            self.send_data(status, json.dumps(data).encode(), "application/json")

        def do_GET(self):
            if self.headers.get("Host") != HOST:
                self.send_error(403)
            elif self.path == "/api/state":
                self.send_json(200, config.read() | {"playback": playback.state(), "classic_scan": radio.status(),
                                                    "service_id": service_id,
                                                    "external_capture": harness.external_capture_active(),
                                                    "capture_active": not harness.wait(0),
                                                    "sweep_active": sweep.active()})
            elif matches := PACKETS.fullmatch(self.path):
                self.send_json(200, trace.read(int(matches[1]) if matches[1] is not None else None))
            elif self.path == "/api/catalog":
                try:
                    self.send_json(200, catalog())
                except (OSError, ValueError):
                    self.send_json(503, {"error": "The archived profile catalog is unavailable."})
            elif self.path == "/api/presets":
                try:
                    self.send_json(200, library.read())
                except ValueError as error:
                    self.send_json(503, {"error": str(error)})
                except OSError:
                    self.send_json(503, {"error": "The saved recipe library is unavailable."})
            elif self.path == "/api/options":
                self.send_json(200, {"default": DEFAULT, "fields": FIELDS, "fixed": FIXED,
                                     "modes": {key: value["name"] for key, value in MODES.items()},
                                     "restart_on_apply": True,
                                     "harness": {"choices": CHOICES, "defaults": HARNESS_DEFAULT,
                                                 "one_pass": ONE_PASS, "recorder_setup": True},
                                     "sweep_max_arms": MAX_ARMS,
                                     "token": token, "service_id": service_id, "panel_revision": panel_revision})
            elif self.path == "/api/harness":
                self.send_json(200, harness.panel_status())
            elif matches := SAVED_WINDOWS.fullmatch(self.path):
                slot, recording = matches.groups()
                try:
                    raw = harness.archived_windows(recording=recording, completed=slot == "completed")
                except RecorderBusy as error:
                    self.send_json(409, {"error": str(error)})
                except (OSError, ValueError, RecursionError):
                    self.send_json(404, {"error": "Saved manual capture windows are unavailable."})
                else:
                    filename = "latest-capture.windows.json" if slot == "latest" else "latest-completed-capture.windows.json"
                    self.begin_response(200, len(raw), "application/json", filename=filename)
                    self.wfile.write(raw)
            elif matches := WINDOWS.fullmatch(self.path):
                chart = harness.panel_status()
                if chart.get("external"):
                    self.send_json(409, {"error": "The standalone recorder retains its own window data."})
                elif chart.get("sweep_owned"):
                    self.send_json(409, {"error": "Use the Sweeps page to save the comparison data."})
                else:
                    try:
                        metadata = harness.window_metadata(recording=matches[1])
                    except RecorderBusy as error:
                        self.send_json(409, {"error": str(error)})
                    else:
                        if metadata is None:
                            self.send_json(404, {"error": "No captured windows are available."})
                        else:
                            self.send_json(200, metadata)
            elif self.path == "/api/sweep":
                self.send_json(200, sweep.status())
            elif matches := sweep_history.fullmatch(self.path):
                try:
                    history = sweep.history(matches[1])
                except OSError:
                    self.send_json(503, {"error": "Saved sweep history is unavailable."})
                else:
                    self.send_json(200, history)
            elif matches := sweep_page.fullmatch(self.path):
                result = sweep.page(matches[1], int(matches[2]) if matches[2] is not None else None)
                if result is None:
                    self.send_json(404, {"error": "The requested sweep results are unavailable."})
                else:
                    self.send_json(200, result)
            elif matches := sweep_receipt.fullmatch(self.path):
                receipt = sweep.receipt(matches[1])
                if receipt is None:
                    self.send_json(404, {"error": "No saved sweep receipt is available."})
                else:
                    self.send_json(200, receipt)
            elif matches := sweep_windows.fullmatch(self.path):
                run, arm = matches[1], int(matches[2])
                with sweep.window_export(run, arm) as export:
                    if export is None:
                        self.send_json(404, {"error": "Verified window data are unavailable for this sweep arm."})
                    else:
                        file, size = export
                        try:
                            self.begin_response(200, size, "application/gzip", filename=windows_filename(run, arm))
                            remaining = size
                            while remaining and (chunk := file.read(min(64 * 1024, remaining))):
                                self.wfile.write(chunk)
                                remaining -= len(chunk)
                        except OSError:
                            return
            elif self.path in panel:
                data, content_type = panel[self.path]
                self.send_data(200, data, content_type)
            else:
                self.send_error(404)

        def do_POST(self):
            if self.headers.get("Host") != HOST or self.headers.get("Origin") != ORIGIN:
                self.send_error(403)
                return
            if self.headers.get("X-Edge-Control") != token:
                self.send_json(403, {"code": "connection_expired",
                                     "error": "The control connection expired. Check the current state before trying again."})
                return
            if self.path not in ("/api/profile", "/api/preview", "/api/harness/start", "/api/harness/stop",
                                 "/api/harness/recorder", "/api/harness/game-phase",
                                 "/api/sweep/preview", "/api/sweep/start", "/api/sweep/stop", "/api/reprime", "/api/restart",
                                 "/api/controller", "/api/radio/classic-scan", "/api/packets/mark", "/api/catalog/draft",
                                 "/api/presets/save", "/api/presets/remove"):
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                limit = MAX_SWEEP_BODY if self.path in ("/api/sweep/preview", "/api/sweep/start") else MAX_BODY
                if (not 0 < size <= limit or self.headers.get_content_type() != "application/json"):
                    raise ValueError(f"Expected an application/json body of up to {limit} bytes.")
                payload = json.loads(self.rfile.read(size))
                if self.path == "/api/preview":
                    self.send_json(200, preview(payload, library))
                    return
                if self.path == "/api/catalog/draft":
                    if not isinstance(payload, dict) or payload.keys() != {"id"} or not isinstance(payload["id"], str):
                        raise ValueError("Choose an archived picker profile.")
                    self.send_json(200, draft(payload["id"]))
                    return
                if self.path == "/api/sweep/preview":
                    profiles, capture, restart_each, design, keep_windows = plan(payload)
                    self.send_json(200, {"profiles": len(profiles), "capture": capture, "restart_each": restart_each,
                                         "design": design, "keep_windows": keep_windows})
                    return
                with actions:
                    status, response = self.mutate(payload)
            except (RecorderBusy, RevisionMismatch) as error:
                self.send_json(409, {"error": str(error)})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except OSError:
                self.send_json(500, {"error": "SteamOS could not complete the requested action."})
            else:
                self.send_json(status, response)

        def mutate(self, payload):
            path = self.path
            if path in ("/api/presets/save", "/api/presets/remove"):
                return 200, library.change(path.rsplit("/", 1)[-1], payload)
            if path == "/api/packets/mark":
                if payload != {}:
                    raise ValueError("The marker action takes an empty object.")
                return 201, trace.mark()
            if path == "/api/sweep/start":
                saved_revision = None
                if isinstance(payload, dict) and "saved_revision" in payload:
                    saved_revision = payload.pop("saved_revision")
                    if type(saved_revision) is not int or saved_revision < 0:
                        raise ValueError("Include a valid saved profile revision.")
                sweep.start(payload, saved_revision=saved_revision)
                return 202, sweep.status()
            if path == "/api/sweep/stop":
                sweep.stop(run=stop_id(payload, "run", RUN_ID))
                return 202, sweep.status()
            if path == "/api/radio/classic-scan":
                if not isinstance(payload, dict) or payload.keys() != {"enabled"} or type(payload["enabled"]) is not bool:
                    raise ValueError("Choose whether the experiment is enabled.")
                if payload["enabled"] and (sweep.active() or not harness.wait(0)):
                    raise RevisionMismatch("Stop the current measurement before enabling the scan experiment.")
                if not payload["enabled"]:
                    return 202, radio.request(False)
                with harness.control():
                    return 202, radio.request(True)
            if sweep.active():
                raise RevisionMismatch("The sweep currently owns the audio profile and capture.")
            if path == "/api/harness/recorder":
                if not harness.wait(0):
                    raise RecorderBusy("Stop the current probe before changing the recorder setup.")
                with harness.control():
                    return 200, save_recorder(payload)
            if path == "/api/controller":
                if (not isinstance(payload, dict) or payload.keys() != {"controller"}
                        or payload["controller"] is not None and not isinstance(payload["controller"], str)):
                    raise ValueError("Choose a connected DualSense Edge or automatic selection.")
                if not harness.wait(0):
                    raise RevisionMismatch("Stop the probe before switching controllers.")
                with harness.control():
                    playback.choose_controller(payload["controller"])
                return 200, playback.controller_status()
            if path == "/api/reprime":
                if payload != {}:
                    raise ValueError("The re-prime action takes an empty object.")
                with harness.control():
                    playback.request_reprime()
                return 202, {"requested": True}
            if path == "/api/restart":
                if (not isinstance(payload, dict) or payload.keys() != {"revision", "generation"}
                        or any(type(value) is not int for value in payload.values())):
                    raise ValueError("Include the saved revision and current sender generation.")
                if not harness.wait(0):
                    raise RevisionMismatch("Finish the capture before restarting the sender.")
                with harness.control():
                    generation = playback.request_restart(payload["revision"], payload["generation"])
                return 202, {"sender_generation": generation}
            if path == "/api/harness/start":
                harness.start(payload, scan_readback=radio.capture_readback, page_timing=radio.capture_page_timing)
                return 202, harness.status()
            if path == "/api/harness/game-phase":
                if (not isinstance(payload, dict) or payload.keys() != {"recording", "phase"}
                        or not isinstance(payload["recording"], str) or not RECORDING_ID.fullmatch(payload["recording"])
                        or not isinstance(payload["phase"], str)):
                    raise ValueError("Include the current recording ID and gameplay phase.")
                harness.mark_game_phase(payload["recording"], payload["phase"])
                return 200, harness.status()
            if path == "/api/harness/stop":
                if harness.external_capture_active():
                    raise RecorderBusy("The standalone recorder controls its own playback.")
                harness.stop(recording=stop_id(payload, "recording", RECORDING_ID))
                return 202, harness.status()
            required = {"settings", "revision"}
            if not isinstance(payload, dict) or not required <= payload.keys() <= required | {"restart"}:
                raise ValueError("Include the settings and current revision.")
            with harness.control():
                saved = config.apply(payload["settings"], payload["revision"], restart=payload.get("restart", False))
            return 200, saved

        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        server.timeout = .5
        ready()
        while not playback.stop.is_set():
            server.handle_request()
