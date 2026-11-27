# Design: RegicideOSArch README branding and writing style

Date: 2026-11-27

Authority: owner request on 2026-11-27 to apply the regicideos.com branding guidelines and writing style to the RegicideOSArch README, making it sparser of edge cases and architecture detail, explaining benefits instead, and including the regicideDB and RegicideOS build system and security-focused approach.

Scope: `README.md` in the `awdemos/RegicideOSArch` repository only. No source code, build scripts, tests, site files, DNS, provider, or deployment changes.

## Goals

1. Rewrite the README in the established regicideos.com voice: concise, plain, benefit-first, built in the open, and careful about what is verified.
2. Remove the architecture table, directory-layout block, and non-safety edge-case notes that dominate the current document.
3. Keep every command block and every table that remains outside the removed architecture section. Tighten their headings and surrounding prose, not the commands themselves.
4. Add clear, truthful sections on the shared Dagger build system across RegicideOS and RegicideOSArch, the role of regicideDB, and the security-focused approach with explicit status gates.
5. Preserve the existing technical badge row and all release/status links.

## Non-goals

- Rewriting build scripts, pipelines, installer code, or tests.
- Making claims about hosted services, billing, a public API endpoint, bare-metal certification, final security review, or end-to-end build certification.
- Making RegicideOSArch the primary distribution. Gentoo-based RegicideOS remains primary.
- Removing safety-critical notes needed to use commands correctly or avoid unverified images.
- Touching `STATUS.md`, `AGENTS.md`, or any other repository file.

## Source style

The regicideos.com visual and editorial identity is the authority:

- Near-black, square-cornered, hairline-grid, restrained red signal.
- Monospace micro-labels and short uppercase eyebrow lines.
- Plain, declarative sentences. Benefits before mechanisms.
- "Built in the open" and "Keep the receipts" are used sparingly, at most once each.
- No emoji in headings. No em dashes in new prose. No decorative `---` separators in new prose.
- Claims are bounded by what can be built, booted, read, or tested. Plans are labelled as plans.

## Target structure

1. **Header** — Plain centered title, one-line tagline, `Converge and conquer, on Arch.`, compact development status, latest release link, existing badges. No emoji and no decorative separators.
2. **Why this exists** — Replaces `What is RegicideOSArch?` and `Architecture`. Benefits: official COSMIC packages from `extra`, smaller binary package set, faster nested-container builds, same immutable Btrfs and snapshot discipline, WSL and ARM64 paths. State once that this is a side project and Gentoo RegicideOS is primary.
3. **One family, one build system** — RegicideOS is the primary Gentoo base; RegicideOSArch is the faster Arch variant; regicideDB is the Turso-backed per-agent database and audit substrate. Dagger is the shared, repeatable build discipline. Artifacts are checksummed and published through existing release channels.
4. **Security is a practice** — Name real mechanisms: immutable Btrfs root, overlay snapshots and rollback, SHA256-verified images, hardened archive extraction tests, rootless containers and Distrobox. State plainly that final security review, end-to-end build certification, and bare-metal certification are not claimed. Link `STATUS.md`.
5. **Build** — Keep all existing build commands, flags table, image-sizing table, extreme-mode commands and metrics description, WSL commands, and prebuilt ISO commands. Tighten notes into short lines beside the command they affect.
6. **Operate** — Keep all maintenance commands and rollback guidance. Tighten prose only.
7. **Agents** — Keep the deterministic AI-agent procedure and its commands. Tighten prose only.
8. **Roadmap, Contributing, License** — Keep content, remove emoji and decorative separators, keep links.

Removed from the README: the architecture component table, the directory-layout code block, the target/ISO package tuning note, the detailed verification-blocker narrative, and other non-safety edge-case exposition. Safety-critical notes (rootless Podman bridge limitation, `regicide-arch.img` is not a bootable USB image, default credentials, checksum requirement) are retained in compact form.

## Language rules

- Short sentences, active voice, no filler.
- Uppercase micro-labels instead of emoji headings.
- No em dashes in new or rewritten prose.
- "Turso" not "SQLite" when naming regicideDB storage.
- No "unlimited", no PostgreSQL wire protocol, no `psql`, no simulated persistence, no public-endpoint or live-billing claims.
- Every absolute claim must be supported by the current README, `STATUS.md`, or existing release links.

## Verification

1. `git diff --check` passes.
2. A markdown check confirms:
   - no emoji characters in headings;
   - no architecture component table and no directory-layout block remain;
   - no em dash appears in the rewritten README;
   - every command fence from the original README is still present, counted by fenced code blocks whose contents contain a shell or PowerShell command;
   - every table from the original README outside the removed architecture section is still present.
3. Manual read-through against `STATUS.md` confirms no unsupported security or certification claim.
4. No commit or push beyond the local repository unless the owner explicitly authorizes it.

## Success criteria

- The README reads as a sparse, benefit-first public project page in the site voice.
- All non-architecture commands and tables survive the rewrite.
- regicideDB, the shared Dagger build system, and the security-focused approach are each explained in the README.
- The source repositories and deployment state remain unchanged.
