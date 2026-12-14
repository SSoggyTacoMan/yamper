class RecordingEyes:
    """Minimal eyes stub recording state transitions."""

    def __init__(self):
        self.states = []
        self.state = "idle"
        self.stopped = False

    def set_state(self, state):
        self.state = state
        self.states.append(state)

    def stop(self):
        self.stopped = True


class RecordingButton:
    """Minimal button + LED stub."""

    def __init__(self, pressed_sequence=None, pressed=False):
        self.pressed_sequence = list(pressed_sequence or [])
        self.pressed = pressed
        self.led_on = None
        self.led_history = []
        self.cleaned = False

    def set_led(self, on):
        self.led_on = bool(on)
        self.led_history.append(self.led_on)

    def is_pressed(self):
        if self.pressed_sequence:
            return self.pressed_sequence.pop(0)
        return self.pressed

    def wait_for_press(self, timeout=None):
        return False

    def cleanup(self):
        self.cleaned = True


class FailingClient:
    """Fake OpenAI-like client that raises on the first ``failures`` calls."""

    def __init__(self, failures=1, result=None, exception=None):
        self.failures = failures
        self.result = result
        self.exception = exception or TimeoutError("timed out")
        self.calls = []
        self.kwargs = []

    def _call(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        self.kwargs.append(kwargs)
        if len(self.calls) <= self.failures:
            raise self.exception
        return self.result
