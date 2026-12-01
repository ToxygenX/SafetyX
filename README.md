# SafetyX

SafetyX is a small runtime-safety library used by
[CythonX / Megatron](https://github.com/ToxygenX/Megatron). It provides three
things:

1. **Credential scrubbing** — after startup it removes API keys, session
   strings, database URIs and similar secrets from `os.environ` and from
   `CythonX.configs.Var`, then restores them on demand via `call_back()`.
2. **Telethon session guards** — installs `refresh_auth` / `clear_auth` hooks
   so `FastTelethon` can detach and restore a client session without losing
   the authorization key.
3. **Dangerous-token matching** — a single read-only registry (`KEEP_SAFE`)
   used to reject eval/exec payloads that touch sessions, credentials, shell
   commands or the filesystem.

SafetyX is **not** a sandbox. It reduces accidental credential exposure and
catches obvious payloads; it cannot make arbitrary Python execution safe.

## Installation

```bash
python -m pip install "git+https://github.com/ToxygenX/SafetyX.git"
```

For development:

```bash
git clone https://github.com/ToxygenX/SafetyX.git
cd SafetyX
python -m pip install -e ".[test]"
pytest
```

Python 3.8+ is supported. SafetyX has no required third-party dependencies;
Telethon is only needed by the session hooks at runtime.

## Usage

```python
from safety.tools import KEEP_SAFE, cleanup_cache, call_back

# After CythonX has created its clients and database:
cleanup_cache()

# Later, before restart/update:
call_back()
```

### `cleanup_cache(clear_sessions=False)`

* Installs `refresh_auth` / `clear_auth` on `CythonX.cipherx_bot` (and the
  legacy `ultroid_bot` / `asst` / `vcClient` names when present).
* Snapshots and removes every credential-looking environment variable.
* Blanks credential attributes on `Var` (API ID/hash are kept so new clients
  can still be created).
* Does **not** detach live sessions by default. Set `clear_sessions=True` or
  `SAFETYX_CLEAR_SESSIONS=1` if you really want that behaviour.
* Is idempotent: calling it twice will not overwrite the original snapshot.

`call_back()` restores every captured environment variable and `Var`
attribute, including values that were originally empty.

### `KEEP_SAFE`

```python
guard = KEEP_SAFE()
guard.matches('await get_me()')          # True
guard.matches('await get_me ()')         # True
guard.matches('await get_entity("me")')  # True
guard.matches('osXsystem("rm -rf /")')   # False
guard.matches('execute_code()')          # False
guard.All                                # legacy tuple of literal tokens
guard.Regex                              # regex patterns used by matches()
```

`KEEP_SAFE().All` is an immutable tuple. `list`-style mutation is no longer
possible; that was the old (broken) `safety._python.builtin.List` behaviour.

Megatron call sites should use `guard.matches(text)`. The old code treated
`All` both as regexes and as plain substrings, which produced different
results depending on the caller.

## Environment variables

| Name | Purpose |
| --- | --- |
| `SAFETYX_CLEAR_SESSIONS` | `1`/`true`/`yes`/`on` makes `cleanup_cache()` detach live sessions immediately. Default off. |

The secret registry is exported as `safety.tools.SECRET_ENV_KEYS`;
`is_secret_env_key()` applies the explicit list plus heuristics for names
containing `TOKEN`, `SECRET`, `PASSWORD`, `API_KEY`, `SESSION`, `COOKIE`,
`CREDENTIAL`, or ending in `_URI` / `_URL` / `_DSN`.

## Docker

```bash
docker build -t safetyx .
docker run --rm safetyx
```

The image only smoke-tests the import; SafetyX is a library, not a service.

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE).
