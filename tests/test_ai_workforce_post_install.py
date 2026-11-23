import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "build-system/arch/post-install.d/56-ai-workforce.sh"


def test_missing_optional_assets_skip_without_system_operations(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    operations_log = tmp_path / "operations.log"

    for command in ("pacman", "install", "cp", "python3", "ln"):
        executable = fake_bin / command
        executable.write_text(
            "#!/bin/bash\n"
            'printf \'%s\\n\' "$0 $*" >> "$OPERATIONS_LOG"\n'
            "exit 99\n"
        )
        executable.chmod(0o755)

    environment = os.environ.copy()
    environment.update(
        {
            "SRC_DIR": str(src_dir),
            "PATH": f"{fake_bin}{os.pathsep}{environment['PATH']}",
            "OPERATIONS_LOG": str(operations_log),
        }
    )
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT)],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "optional ai workforce assets are unavailable" in output.lower()
    assert "skipping" in output.lower()
    assert not operations_log.exists(), operations_log.read_text()


def test_optional_assets_guard_precedes_pacman():
    source = SCRIPT.read_text()
    guard = (
        'if [[ ! -d "${REPO_ROOT}/ai-workforce/src" || '
        '! -f "${REPO_ROOT}/ai-workforce/pyproject.toml" ]]; then'
    )

    assert guard in source
    assert source.index(guard) < source.index("pacman -S")
