"""Bake the shared V1 face renderer into a flash asset for the two SH1106s."""

from pathlib import Path

from yamper import face, persona

ASSET = Path(__file__).resolve().parents[1] / "firmware" / "eyes.bin"
STATES = ("idle", "listening", "thinking", "asleep", "searching", "reading", "writing")
STATE_FRAMES = 40
EXPRESSIONS = (*persona.EMOTIONS, *STATES)


def render() -> bytes:
    if (face.W, face.H) != (128, 64):
        raise ValueError("Build the V2 asset with the default 128x64 display settings.")
    frames = bytearray()
    for name in EXPRESSIONS:
        eyes = face.Face(seed=1)
        eyes.set_state(name if name in STATES else "speaking", 0)
        if name not in STATES:
            eyes.set_emotion(name)
        # Reach the requested pose before the first spontaneous blink.
        for i in range(24):
            eyes.frame(i / 20)
        if name in STATES:
            # Sample the original breathing, glances, eyelids and overlays at 10 fps.
            for tick in range(STATE_FRAMES):
                t = 1.2 + tick / 10
                eyes.frame(t)
                for image in eyes.frame(t + 0.05):
                    frames.extend(image.tobytes())
        else:
            for level in (0, 2500):
                eyes.loudness = level
                for image in eyes.frame(1.2):
                    frames.extend(image.tobytes())
    return bytes(frames)


if __name__ == "__main__":
    ASSET.write_bytes(render())
