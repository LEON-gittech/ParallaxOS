"""Speech synthesis through OpenBMB VoxCPM."""

from __future__ import annotations

import importlib
import threading
from pathlib import Path
from typing import Any

import numpy as np

from localdive.voice.audio import AudioPlayer
from localdive.voice.tts import TTSError

DEFAULT_MODEL = "openbmb/VoxCPM2"
_INSTALL = 'uv tool install "localdive[voxcpm]"'

# API: VoxCPM.from_pretrained(model, load_denoiser=...), then generate(text,
# prompt_wav_path=..., prompt_text=..., cfg_value=..., inference_timesteps=...).
# It returns float32 audio at model.tts_model.sample_rate.
# https://voxcpm.readthedocs.io/en/latest/quickstart.html


class VoxCPMTTS:
    """Implements the TTS protocol with a lazily loaded VoxCPM model."""

    def __init__(
        self,
        *,
        player: AudioPlayer | None = None,
        model: str = DEFAULT_MODEL,
        prompt_wav: str | Path | None = None,
        prompt_text: str | None = None,
        reference_wav: str | Path | None = None,
        cfg_value: float = 2.0,
        inference_timesteps: int = 10,
        min_len: int = 2,
        max_len: int = 4096,
        normalize: bool = False,
        denoise: bool = False,
        retry_badcase: bool = True,
        retry_badcase_max_times: int = 3,
        retry_badcase_ratio_threshold: float = 6.0,
        device: str | None = None,
        optimize: bool = True,
    ) -> None:
        self._player = player if player is not None else AudioPlayer()
        self.model = model
        self.prompt_wav = prompt_wav
        self.prompt_text = prompt_text
        self.reference_wav = reference_wav
        self.cfg_value = cfg_value
        self.inference_timesteps = inference_timesteps
        self.min_len = min_len
        self.max_len = max_len
        self.normalize = normalize
        self.denoise = denoise
        self.retry_badcase = retry_badcase
        self.retry_badcase_max_times = retry_badcase_max_times
        self.retry_badcase_ratio_threshold = retry_badcase_ratio_threshold
        self.device = device
        self.optimize = optimize
        self._model: Any = None
        self._stop = threading.Event()

    @classmethod
    def from_settings(
        cls, settings: dict[str, object], *, player: AudioPlayer | None = None
    ) -> VoxCPMTTS:
        """Build from the ``tts`` configuration table."""
        return cls(
            player=player,
            model=str(settings.get("model") or DEFAULT_MODEL),
            prompt_wav=_optional_string(settings.get("prompt_wav")),
            prompt_text=_optional_string(settings.get("prompt_text")),
            reference_wav=_optional_string(settings.get("reference_wav")),
            cfg_value=float(settings.get("cfg_value", 2.0)),
            inference_timesteps=int(settings.get("inference_timesteps", 10)),
            min_len=int(settings.get("min_len", 2)),
            max_len=int(settings.get("max_len", 4096)),
            normalize=bool(settings.get("normalize", False)),
            denoise=bool(settings.get("denoise", False)),
            retry_badcase=bool(settings.get("retry_badcase", True)),
            retry_badcase_max_times=int(settings.get("retry_badcase_max_times", 3)),
            retry_badcase_ratio_threshold=float(settings.get("retry_badcase_ratio_threshold", 6.0)),
            device=_optional_string(settings.get("device")),
            optimize=bool(settings.get("optimize", True)),
        )

    def speak(self, text: str) -> None:
        """Generate one sentence and block until it plays or stop() is called."""
        text = (text or "").strip()
        if not text:
            return
        model = self._load_model()
        self._stop.clear()
        self._player.begin()
        try:
            waveform = model.generate(
                text=text,
                prompt_wav_path=_path_string(self.prompt_wav),
                prompt_text=self.prompt_text,
                reference_wav_path=_path_string(self.reference_wav),
                cfg_value=self.cfg_value,
                inference_timesteps=self.inference_timesteps,
                min_len=self.min_len,
                max_len=self.max_len,
                normalize=self.normalize,
                denoise=self.denoise,
                retry_badcase=self.retry_badcase,
                retry_badcase_max_times=self.retry_badcase_max_times,
                retry_badcase_ratio_threshold=self.retry_badcase_ratio_threshold,
            )
            if not self._stop.is_set():
                sample_rate = int(model.tts_model.sample_rate)
                self._player.enqueue(np.asarray(waveform, dtype=np.float32), sample_rate)
        except Exception as exc:
            raise TTSError(f"VoxCPM speech synthesis failed: {exc}") from exc
        finally:
            self._player.end()
        self._player.drain(self._stop.is_set)

    def stop(self) -> None:
        """Interrupt playback. Safe from any thread."""
        self._stop.set()
        self._player.stop()

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            module = importlib.import_module("voxcpm")
        except ImportError as exc:
            raise TTSError(f"VoxCPM is not installed. Run: {_INSTALL}") from exc
        try:
            self._model = module.VoxCPM.from_pretrained(
                self.model,
                load_denoiser=self.denoise,
                optimize=self.optimize,
                device=self.device,
            )
        except Exception as exc:
            raise TTSError(f"cannot load the VoxCPM model {self.model}: {exc}") from exc
        return self._model


def _optional_string(value: object) -> str | None:
    return str(value) if value is not None else None


def _path_string(path: str | Path | None) -> str | None:
    return str(path) if path is not None else None
