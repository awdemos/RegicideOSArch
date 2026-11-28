import argparse
import json
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


METRICS_FILENAMES = {
    "x86_64": "regicide-build-metrics.json",
    "arm64": "regicide-build-metrics-arm64.json",
    "arm64-ext4": "regicide-build-metrics-arm64-ext4.json",
    "wsl": "regicide-build-metrics-wsl.json",
}


def _positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class PerformanceProfile:
    extreme: bool
    build_jobs: int
    export_jobs: int
    build_jobs_explicit: bool = False

    @classmethod
    def from_environment(cls, extreme: bool = False) -> "PerformanceProfile":
        build_jobs_explicit = "REGICIDE_BUILD_JOBS" in os.environ
        build_jobs = _positive_int_env("REGICIDE_BUILD_JOBS", os.cpu_count() or 4)
        export_default = min(4, build_jobs) if extreme else 1
        export_jobs = _positive_int_env("REGICIDE_EXPORT_JOBS", export_default)
        if export_jobs > 4:
            raise ValueError("REGICIDE_EXPORT_JOBS must be between 1 and 4")
        return cls(
            extreme=extreme,
            build_jobs=build_jobs,
            export_jobs=export_jobs,
            build_jobs_explicit=build_jobs_explicit,
        )


def add_performance_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--extreme",
        action="store_true",
        help="Prioritize build speed with faster compression and parallel exports",
    )


def tar_compression_environment(profile: PerformanceProfile, compression: str) -> dict[str, str]:
    if compression == "xz":
        if profile.extreme or profile.build_jobs_explicit:
            level = 1 if profile.extreme else 6
            return {"XZ_OPT": f"-T{profile.build_jobs} -{level}"}
        return {}
    if compression == "gzip":
        return {"GZIP": "-1"} if profile.extreme else {}
    raise ValueError(f"Unsupported compression: {compression}")


def squashfs_arguments(
    profile: PerformanceProfile,
    default_level: int,
    default_processors: int | None,
) -> list[str]:
    level = 1 if profile.extreme else default_level
    if profile.extreme or profile.build_jobs_explicit:
        processors = profile.build_jobs
    else:
        processors = default_processors
    args = ["-comp", "zstd", "-Xcompression-level", str(level)]
    if processors is not None:
        args.extend(["-processors", str(processors)])
    return args


class BuildMetrics:
    def __init__(self, profile: PerformanceProfile, output_path: Path):
        self.profile = profile
        self.output_path = output_path
        self.started = time.monotonic()
        self.stages: dict[str, float] = {}
        self.artifacts: dict[str, int] = {}

    @contextmanager
    def stage(self, name: str):
        started = time.monotonic()
        try:
            yield
        finally:
            self.stages[name] = round(time.monotonic() - started, 3)

    def record_artifact(self, name: str, path: Path) -> None:
        self.artifacts[name] = path.stat().st_size

    def write(self) -> None:
        payload = {
            "profile": "extreme" if self.profile.extreme else "default",
            "build_jobs": self.profile.build_jobs,
            "export_jobs": self.profile.export_jobs,
            "stages_seconds": self.stages,
            "total_seconds": round(time.monotonic() - self.started, 3),
            "artifacts_bytes": self.artifacts,
        }
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.output_path.parent,
                prefix=f".{self.output_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary = Path(stream.name)
                json.dump(payload, stream, indent=2, sort_keys=True)
                stream.write("\n")
            temporary.replace(self.output_path)
        except BaseException:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            raise
