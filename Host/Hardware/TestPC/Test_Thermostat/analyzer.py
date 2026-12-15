from pathlib import Path
import os
import shutil
import signal
import subprocess
import threading
import time

# --- Configuration & Custom Pin Mapping ---
ANALYZER_CONN = os.environ.get("ANALYZER_CONN")  # Set to USB "bus.address" (e.g., "1.5") or None to auto-detect
SAMPLE_RATE = "1M"  # 1 MHz (1 microsecond timestamp resolution)

CHANNEL_MAP = {
    "D0": "DUT_ON",
    "D1": "RTOS_ALIVE",
    "D2": "DUT_IDLE",
    "D3": "DUT_FAULT",
    "D4": "TX_TRIG",
    "D5": "ISR_ACTIVE",
}

CHANNELS = list(CHANNEL_MAP.keys())
SIGNAL_NAMES = list(CHANNEL_MAP.values())

BASE_DIR = Path(__file__).resolve().parent
ARTIFACTS_DIR = BASE_DIR / "artifacts"
TRANSITIONS_LOG_FILE = ARTIFACTS_DIR / "transitions.txt"

# --- Live & Recorded State ---
_capture_process = None
_reader_thread = None
_log_file_handle = None
_lock = threading.Lock()
_start_epoch = 0.0

_latest_state = {name: None for name in SIGNAL_NAMES}
_transition_history = []


def _stream_worker(proc):
  """Background thread: detects edge changes, appends to list, and writes live to file."""
  global _latest_state
  header_cols = ["Time", *CHANNELS]
  is_first_sample = True

  for raw_line in iter(proc.stdout.readline, ""):
    line = raw_line.strip()
    if not line or line.startswith(";"):
      continue

    parts = [p.strip() for p in line.split(",")]


    if len(parts) != len(header_cols):
      continue

    row = dict(zip(header_cols, parts))

    if "Time" in row:
      try:
        ts = round(float(row["Time"]), 6)
      except ValueError:
        ts = round(time.monotonic() - _start_epoch, 6)
    else:
      ts = round(time.monotonic() - _start_epoch, 6)

    with _lock:
      changed_entry = {"timestamp_s": ts}
      has_change = False

      for ch, custom_name in CHANNEL_MAP.items():
        if ch in row:
          if row[ch] not in ("0", "1"):
            continue
          val = int(row[ch])
          if is_first_sample or val != _latest_state[custom_name]:
            changed_entry[custom_name] = val
            has_change = True
          _latest_state[custom_name] = val

      if has_change:
        _transition_history.append(changed_entry)
        if _log_file_handle and not _log_file_handle.closed:
          _log_file_handle.write(f"{changed_entry}\n")
          _log_file_handle.flush()

      is_first_sample = False


def start_recording(name="capture"):
  """Opens the log file and starts live streaming capture in a background thread."""
  global _capture_process, _reader_thread, _log_file_handle, _start_epoch, _transition_history, _latest_state, TRANSITIONS_LOG_FILE

  if _capture_process is not None and _capture_process.poll() is None:
    print("[Analyzer] Already recording.")
    return

  ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
  TRANSITIONS_LOG_FILE = ARTIFACTS_DIR / f"{name}-transitions.txt"
  with _lock:
    _transition_history = []
    _latest_state = {name: None for name in SIGNAL_NAMES}
    _log_file_handle = open(TRANSITIONS_LOG_FILE, "w", encoding="utf-8")

  driver_arg = f"fx2lafw:conn={ANALYZER_CONN}" if ANALYZER_CONN else "fx2lafw"

  cmd = [
      "sigrok-cli",
      "--driver",
      driver_arg,
      "--config",
      f"samplerate={SAMPLE_RATE}",
      "--channels",
      ",".join(CHANNELS),
      "--continuous",
      "--output-format",
      "csv:dedup=true:time=true:label=off:header=false",
  ]

  if shutil.which("stdbuf"):
    cmd = ["stdbuf", "-oL", *cmd]

  _start_epoch = time.monotonic()
  with (ARTIFACTS_DIR / f"{name}-sigrok-stderr.log").open("w") as err:
    _capture_process = subprocess.Popen(
      cmd,
      stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,
      stderr=err,
      text=True,
      bufsize=1
    )

  _reader_thread = threading.Thread(
      target=_stream_worker, args=(_capture_process,), daemon=True
  )
  _reader_thread.start()
  deadline = time.monotonic() + 5
  while time.monotonic() < deadline:
    if _capture_process.poll() is not None:
      raise RuntimeError("Sigrok exited; see analyzer stderr artifact")
    with _lock:
      if all(value is not None for value in _latest_state.values()):
        break
    time.sleep(0.02)
  else:
    raise RuntimeError("No valid analyzer samples received")
  print(f"[Analyzer] Live capture started on: {', '.join(SIGNAL_NAMES)}")


def insert_break(test_name):
  """Inserts blank lines and a labeled test header into the open log file and history."""
  ts = round(time.monotonic() - _start_epoch, 6)
  banner = f"\n\n=== {test_name} (@ {ts}s) ===\n"

  with _lock:
    _transition_history.append(banner.strip())
    if _log_file_handle and not _log_file_handle.closed:
      _log_file_handle.write(banner)
      _log_file_handle.flush()


def read_channel(signal_name):
  """Returns the current live logic level (0 or 1) by custom signal name or raw channel."""
  if _capture_process is None or _capture_process.poll() is not None:
    raise RuntimeError("Analyzer capture is not running")
  target = CHANNEL_MAP.get(signal_name.upper(), signal_name)
  if target not in _latest_state:
    raise ValueError(
        f"Unknown signal '{signal_name}'. Valid signals: {SIGNAL_NAMES}"
    )
  with _lock:
    return _latest_state[target]


def get_transitions():
  """Returns a copy of all recorded transition events and break headers."""
  with _lock:
    return list(_transition_history)


def stop_recording():
  """Stops live capture, closes the open log file cleanly, and returns recorded entries."""
  global _capture_process, _log_file_handle

  if _capture_process is not None:
    if _capture_process.poll() is None:
      _capture_process.send_signal(signal.SIGINT)
      try:
        _capture_process.wait(timeout=3.0)
      except subprocess.TimeoutExpired:
        _capture_process.kill()
        _capture_process.wait()

    if _reader_thread is not None:
      _reader_thread.join(timeout=1.0)

    _capture_process = None

  with _lock:
    if _log_file_handle and not _log_file_handle.closed:
      _log_file_handle.flush()
      _log_file_handle.close()
    _log_file_handle = None

  print(f"[Analyzer] Stopped. Saved transitions to: {TRANSITIONS_LOG_FILE}")
  return get_transitions()


def print_analyzer_output():
  """Prints the contents of the saved transitions log file."""
  print("\n--- Recorded Transition Log ---")
  if TRANSITIONS_LOG_FILE.exists():
    print(TRANSITIONS_LOG_FILE.read_text(encoding="utf-8"))
  else:
    print("(No transitions recorded)")
  print("-------------------------------\n")
