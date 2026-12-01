"""Hebrew speech for the tutorial narration, offline: espeak-ng (pip package espeakng-loader).
    python3 tts.py out.wav "טקסט בעברית" [rate]
The voice is synthetic (the owner chose it until a natural voice key is available)."""
import ctypes
import sys
import wave

import espeakng_loader as loader

AUDIO_OUTPUT_SYNCHRONOUS = 2
espeakCHARS_UTF8, espeakRATE, espeakPITCH, espeakRANGE = 1, 1, 3, 4
CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)

lib = ctypes.CDLL(loader.get_library_path())
rate = lib.espeak_Initialize(AUDIO_OUTPUT_SYNCHRONOUS, 0, loader.get_data_path().encode(), 0)
samples: list[bytes] = []


@CB
def collect(wav, n, events):
    if n > 0:
        samples.append(ctypes.string_at(wav, n * 2))
    return 0


lib.espeak_SetSynthCallback(collect)


def speak(text: str, path: str, wpm: int = 150):
    samples.clear()
    lib.espeak_SetVoiceByName(b"he")
    lib.espeak_SetParameter(espeakRATE, wpm, 0)
    lib.espeak_SetParameter(espeakPITCH, 45, 0)
    lib.espeak_SetParameter(espeakRANGE, 40, 0)
    data = text.encode("utf-8") + b"\0"
    lib.espeak_Synth(data, len(data), 0, 0, 0, espeakCHARS_UTF8, None, None)
    lib.espeak_Synchronize()
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(samples))
    return sum(len(s) for s in samples) / 2 / rate


if __name__ == "__main__":
    print(f"{speak(sys.argv[2], sys.argv[1], int(sys.argv[3]) if len(sys.argv) > 3 else 150):.2f}")
