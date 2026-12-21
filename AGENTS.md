# RegicideOSArch

## Deployment

No Dagger module or recognized deployment configuration was found.

General redeploy process:

1. Commit and push changes to the default branch.
2. Trigger the relevant CI/CD pipeline or run the documented deploy command.
3. If the project is served via GitHub Pages, the site redeploys automatically after the push.


## Setup commands
- Install deps: `pnpm install`
- Start dev server: `pnpm dev`
- Run tests: `pnpm test`

## Code style
- TypeScript strict mode
- Single quotes, no semicolons
- Use functional patterns where possible

## CI policy

Never use GitHub Actions in this project. Do not create or commit `.github/workflows/` files, ever. If automation is needed, run it locally.

## INIT VARIANTS

OpenRC is a first-class init axis alongside systemd, selected by `REGICIDE_INIT`
(env) or `--init` (dagger_pipeline.py). `build-system/arch/init-common.sh` is
the single source of truth; source it from any script that branches on init.

Arch ships systemd through the `base` meta-package, so the OpenRC variant is an
explicit swap, not a rename:

| | systemd (default) | openrc |
|--|-------------------|--------|
| packages | `base` provides systemd | + `openrc` (`packages/init-openrc.txt`), then `pacman -Rns systemd` |
| mkinitcpio hook | `HOOKS=(base systemd ...)` | `HOOKS=(base openrc ...)` |
| service enabling | `systemctl enable` | `/etc/init.d` scripts + runlevel symlinks |
| time sync | `systemd-timesyncd` | `chronyd` |
| /etc /var /usr mounts | systemd `.mount` units | initramfs + OpenRC mount ordering |
| stage8 checks | `systemctl` / `journalctl` | `rc-service` / `rc-status` / `findmnt` |

- A wrong mkinitcpio hook panics the kernel with "Attempted to kill init"; the
  hook is interpolated, never hardcoded.
- `remove_packages` fails the build rather than shipping two init systems.
- `tests/test_openrc_variant.py` locks this plumbing; five mutations, all caught.
