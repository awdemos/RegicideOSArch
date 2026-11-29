# Asterinas + RegicideOSArch Worktree Integration Design

Date: 2026-11-28
Status: Design approved by user, pending written-spec review

## Goal

Give the Asterinas kernel an isolated workspace inside RegicideOSArch where it can be checked out, built, and smoke-tested using Regicide's existing container-first build discipline.

## Scope

This work does **not** replace the RegicideOSArch Linux kernel or package Asterinas for Arch. It creates a developer-friendly, reproducible bridge so Asterinas can be built and run alongside this version of RegicideOSArch.

## Architecture

```
RegicideOSArch (main)
└── .worktrees/asterinas-integration/      # isolated git worktree
    ├── vendor/asterinas/                  # git submodule, pinned to v0.19.0
    ├── build-system/asterinas/
    │   ├── build.sh                       # kernel build entrypoint
    │   ├── run.sh                         # boot Asterinas in QEMU
    │   ├── test.sh                        # quick smoke test
    │   ├── output/                        # build artifacts + logs
    │   └── README.md                      # dev loop instructions
    └── docs/superpowers/specs/...         # this design doc
```

## Components

### 1. Git worktree

Create a linked worktree from the current `main` commit on a new branch `feature/asterinas-integration`. All integration files live in this worktree so the main branch stays untouched.

### 2. Asterinas submodule

Add Asterinas as a git submodule at `vendor/asterinas` pointing to `https://github.com/asterinas/asterinas`, checked out at tag `v0.19.0`. Pinning the tag keeps builds reproducible and reviewable.

### 3. Build harness

`build-system/asterinas/build.sh` runs the Asterinas standard build inside its official Docker dev container:

```bash
docker run --rm -it --privileged --network=host \
  -v /dev:/dev \
  -v "$(pwd)/vendor/asterinas:/root/asterinas" \
  asterinas/dev:0.19.0-20261012 \
  bash -c "cd /root/asterinas && make kernel"
```

The script:
- fails fast if Docker is unavailable,
- fails fast if the submodule is not initialized,
- propagates `make` exit codes,
- copies final artifacts from `vendor/asterinas/build/` to `build-system/asterinas/output/`,
- writes a timestamped build log.

### 4. Run / test harness

- `run.sh` boots the built kernel in QEMU via `make run_kernel` inside the same container.
- `test.sh` runs a quick smoke test (e.g., `make test` or a minimal `make run_kernel` timeout) and reports pass/fail.

## Data flow

1. Create worktree and branch.
2. Register submodule and checkout `v0.19.0`.
3. Developer runs `build-system/asterinas/build.sh`.
4. Container mounts the submodule, builds the kernel, and exits.
5. Artifacts and logs land in `build-system/asterinas/output/`.
6. Developer optionally runs `run.sh` or `test.sh` to validate.

## Error handling

- Missing Docker: print install hint and exit 1.
- Uninitialized submodule: print `git submodule update --init` hint and exit 1.
- Build failure: print the failing `make` target and tail of the log.
- QEMU boot failure: print the QEMU command and log path.

## Testing

Success criteria for this integration:

1. `build-system/asterinas/build.sh` completes without error.
2. `build-system/asterinas/output/` contains a built Asterinas kernel artifact.
3. `build-system/asterinas/test.sh` reports pass or reaches a healthy VM prompt within a timeout.

## Dependencies

- Docker (or a Docker-compatible runtime) on the host.
- Internet access to pull `asterinas/dev:0.19.0-20261012`.
- Git submodule support.

## Out of scope

- Replacing the RegicideOSArch Linux kernel with Asterinas.
- Packaging Asterinas as an Arch pacman package.
- Running Asterinas on bare metal.
- Continuous integration wiring.
