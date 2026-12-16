"""Offline speech synthesis through sherpa-onnx.

sherpa-onnx 1.x and 2.x disagree on the generate() callback: in 1.x a non-zero return stops
synthesis, in 2.x zero stops it. The wrapper reads the installed version and returns the right
value, so the stop works on both.
"""

from __future__ import annotations

import importlib.metadata
import re
import threading
from pathlib import Path

import httpx
import numpy as np
import sherpa_onnx

from localdive.voice.audio import AudioPlayer
from localdive.voice.models import DEFAULT_TTS, ModelInfo, Progress, ensure_models, get

KOKORO_V0_19_VOICES = (
    "af",
    "af_bella",
    "af_nicole",
    "af_sarah",
    "af_sky",
    "am_adam",
    "am_michael",
    "bf_emma",
    "bf_isabella",
    "bm_george",
    "bm_lewis",
)
"""Speaker ids of the Kokoro v0.19 voices.bin file, in file order."""

_JOIN_TIMEOUT = 30.0


class TTSError(RuntimeError):
    """A synthesizer could not be built or speaking failed."""


def sherpa_major(module: object = None) -> int:
    """Major version of the installed sherpa-onnx."""
    source = module if module is not None else sherpa_onnx
    raw = getattr(source, "__version__", None) or getattr(source, "version", None)
    if not raw:
        raw = importlib.metadata.version("sherpa-onnx")
    match = re.match(r"\s*(\d+)", str(raw))
    if match is None:
        raise TTSError(f"cannot read the sherpa-onnx version {raw!r}")
    return int(match.group(1))


def stop_value(major: int) -> int:
    """What the generate() callback must return to stop synthesis."""
    return 1 if major < 2 else 0


def _continue_value(major: int) -> int:
    return 0 if major < 2 else 1


def _pick(model_dir: Path, pattern: str) -> Path:
    matches = sorted(p for p in model_dir.glob(pattern) if p.is_file())
    if not matches:
        raise TTSError(f"{model_dir}: no file matches {pattern}")
    quantized = [p for p in matches if ".int8." in p.name]
    return (quantized or matches)[0]


def _or_empty(path: Path | None) -> str:
    return str(path) if path is not None and path.exists() else ""


def voice_sid(model_dir: Path, engine: str, voice: str | None, default: int) -> int:
    """Translate a voice name into the speaker id sherpa-onnx expects."""
    if voice is None:
        return default
    if engine == "kokoro" and voice in KOKORO_V0_19_VOICES:
        return KOKORO_V0_19_VOICES.index(voice)
    names = sorted(p.stem for p in (model_dir / "voices").glob("*.bin"))
    if voice in names:
        return names.index(voice)
    raise TTSError(f"unknown voice {voice!r} for the {engine} model")


def build_tts(
    info: ModelInfo,
    model_dir: Path,
    *,
    lexicon: Path | None = None,
    text_normalisation: Path | None = None,
    num_threads: int = 1,
) -> object:
    """Create the sherpa-onnx synthesizer for a registry entry.

    The lexicon is the text frontend in sherpa-onnx 2.x. The bundled espeak-ng data is kept
    for 1.x, where it still handles words the lexicon does not know.
    """
    espeak = model_dir / "espeak-ng-data"
    tokens = _pick(model_dir, "tokens.txt")
    if info.engine == "kokoro":
        voices = model_dir / "voices.bin"
        if not voices.is_file():
            voices = model_dir / "voices"
        model_config = sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(_pick(model_dir, "model*.onnx")),
                voices=str(voices),
                tokens=str(tokens),
                lexicon=_or_empty(lexicon),
                data_dir=_or_empty(espeak),
            ),
            num_threads=num_threads,
            provider="cpu",
            debug=False,
        )
    elif info.engine == "vits":
        model_config = sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(_pick(model_dir, "*.onnx")),
                tokens=str(tokens),
                lexicon=_or_empty(lexicon),
                data_dir=_or_empty(espeak),
            ),
            num_threads=num_threads,
            provider="cpu",
            debug=False,
        )
    else:
        raise TTSError(f"{info.key}: unknown TTS engine {info.engine!r}")

    config = sherpa_onnx.OfflineTtsConfig(
        model=model_config,
        rule_fsts=_or_empty(text_normalisation),
    )
    if not config.validate():
        raise TTSError(f"{info.key}: sherpa-onnx rejected the TTS configuration")
    try:
        return sherpa_onnx.OfflineTts(config)
    except Exception as exc:
        raise TTSError(f"cannot load the TTS model {info.key}: {exc}") from exc


class SherpaTTS:
    """Implements the TTS protocol.

    ``speak`` synthesizes on a worker thread and plays each chunk as it arrives, so playback
    starts before the whole sentence is generated and ``stop`` cuts it within milliseconds.
    """

    def __init__(
        self,
        tts: object,
        *,
        player: AudioPlayer,
        sid: int = 0,
        speed: float = 1.0,
        major: int | None = None,
    ) -> None:
        major = sherpa_major() if major is None else major
        self._tts = tts
        self._player = player
        self.sid = sid
        self.speed = speed
        self._stop_value = stop_value(major)
        self._continue_value = _continue_value(major)
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._error: BaseException | None = None

    @property
    def sample_rate(self) -> int:
        return int(self._tts.sample_rate)  # type: ignore[attr-defined]

    def speak(self, text: str) -> None:
        """Block until the sentence has played or stop() was called."""
        text = (text or "").strip()
        if not text:
            return
        self._join_previous()
        self._stop.clear()
        self._error = None
        self._player.begin()
        done = threading.Event()

        def on_chunk(samples: np.ndarray, progress: float) -> int:
            if self._stop.is_set():
                return self._stop_value
            self._player.enqueue(samples, self.sample_rate)
            return self._continue_value

        def synthesize() -> None:
            try:
                self._tts.generate(text, sid=self.sid, speed=self.speed, callback=on_chunk)  # type: ignore[attr-defined]
            except Exception as exc:
                # Raised on the worker thread; speak() re-raises it on the caller's thread.
                self._error = exc
            finally:
                self._player.end()
                done.set()

        self._worker = threading.Thread(target=synthesize, name="localdive-tts", daemon=True)
        self._worker.start()
        self._player.drain(self._stop.is_set)
        done.wait(_JOIN_TIMEOUT)
        if self._error is not None:
            raise TTSError(f"speech synthesis failed: {self._error}") from self._error

    def stop(self) -> None:
        """Stop the sentence that is playing. Safe from any thread."""
        self._stop.set()
        self._player.stop()

    def close(self) -> None:
        self.stop()
        self._join_previous()

    def _join_previous(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None and worker is not threading.current_thread():
            worker.join(_JOIN_TIMEOUT)


def load_tts(
    key: str = DEFAULT_TTS,
    *,
    voice: str | None = None,
    sid: int = 0,
    speed: float = 1.0,
    cache: Path | None = None,
    player: AudioPlayer | None = None,
    num_threads: int = 1,
    progress: Progress | None = None,
    client: httpx.Client | None = None,
) -> SherpaTTS:
    """Download (when needed), load and return a synthesizer from the registry."""
    info = get(key)
    if info.kind != "tts":
        raise TTSError(f"{key} is a {info.kind} model, expected tts")
    paths = ensure_models([key], cache=cache, progress=progress, client=client)
    model_dir = paths[key]
    tn_dir = paths.get("tn-en")
    tts = build_tts(
        info,
        model_dir,
        lexicon=paths.get("lexicon-en-us"),
        text_normalisation=tn_dir / "english_tn.fst" if tn_dir is not None else None,
        num_threads=num_threads,
    )
    return SherpaTTS(
        tts,
        player=player if player is not None else AudioPlayer(),
        sid=voice_sid(model_dir, info.engine, voice, sid),
        speed=speed,
    )


def make_tts(
    settings: dict[str, object],
    *,
    key: str = DEFAULT_TTS,
    voice: str | None = None,
    player: AudioPlayer | None = None,
    num_threads: int = 1,
) -> object:
    """Select the configured TTS engine, keeping sherpa-onnx as the default."""
    if settings.get("engine") == "voxcpm":
        from localdive.voice.voxcpm import VoxCPMTTS

        return VoxCPMTTS.from_settings(settings, player=player)
    return load_tts(key, voice=voice, player=player, num_threads=num_threads)
