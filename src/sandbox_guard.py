"""Policy guard for model-written analysis code (used by Toolbox.run_python).

  python sandbox_guard.py <script.py>

Installs a Python audit hook (PEP 578) in the child process, then runs the script as __main__. The hook:
  * blocks network access (anything but loopback): the competition forbids web search / external retrieval;
  * blocks starting other programs (subprocess, os.system, ...), so the limits below cannot be side-stepped;
  * blocks reading, writing or listing files inside the user's home directory, except the scratch copy of
    the paper folder and the Python installation / site-packages. Keys and tokens live in the home dir.

This is a policy guard, not an OS-level sandbox (native code via ctypes could bypass it). On Kaggle the
whole review runs inside a disposable container; locally it keeps the user's files and keys out of reach.
"""
import contextlib
import os
import runpy
import site
import sys

_LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}
_SPAWN_EVENTS = {"subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile",
                 "_winapi.CreateProcess", "pty.spawn"}
_NET_EVENTS = {"socket.connect", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo", "socket.gethostbyname",
               "socket.gethostbyname_ex", "socket.gethostbyaddr"}
_PATH_EVENTS = {"open", "os.listdir", "os.scandir", "os.remove", "os.rmdir", "os.rename", "os.mkdir",
                "os.truncate", "shutil.rmtree", "os.chmod", "os.utime"}


def _real(p) -> str:
    return os.path.normcase(os.path.realpath(p))


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("\\/") + os.sep)


def install(script: str) -> None:
    home = _real(os.path.expanduser("~"))
    roots = {_real(os.getcwd()), _real(os.path.dirname(os.path.abspath(script))),
             _real(sys.prefix), _real(sys.base_prefix), _real(sys.exec_prefix)}
    extra = list(sys.path) + list(getattr(site, "getsitepackages", list)())
    with contextlib.suppress(Exception):  # some embedded interpreters have no user site
        extra.append(site.getusersitepackages())
    for p in extra:
        if p and os.path.isdir(p) and _real(p) != home:
            roots.add(_real(p))
    for var in ("TEMP", "TMP", "TMPDIR", "MPLCONFIGDIR"):
        if os.environ.get(var):
            roots.add(_real(os.environ[var]))
    roots = tuple(sorted(roots))

    def allowed(path) -> bool:
        if isinstance(path, int) or path is None:  # already-open file descriptor
            return True
        p = _real(os.fsdecode(path) if isinstance(path, bytes) else os.fspath(path))
        return not _under(p, home) or any(_under(p, r) for r in roots)

    def host_ok(host) -> bool:
        if isinstance(host, bytes):
            host = host.decode("ascii", "replace")
        return host is None or str(host) in _LOOPBACK or str(host).startswith("127.")

    def hook(event, args):
        if event in _SPAWN_EVENTS:
            raise PermissionError("review sandbox: starting other programs is disabled")
        if event in _NET_EVENTS:
            target = args[1] if event in {"socket.connect", "socket.sendto", "socket.sendmsg"} else args[0]
            host = target[0] if isinstance(target, tuple) and target else target
            if not host_ok(host):
                raise PermissionError("review sandbox: network access is disabled (use only the paper folder)")
        elif event in _PATH_EVENTS and args:
            paths = args[:2] if event == "os.rename" else args[:1]
            try:
                ok = all(allowed(p) for p in paths)
            except Exception:  # fail closed: a path that cannot be resolved is denied  # noqa: BLE001
                ok = False
            if not ok:
                raise PermissionError(f"review sandbox: {args[0]!r} is outside the paper folder")

    sys.addaudithook(hook)


def main() -> None:
    script = os.path.abspath(sys.argv[1])
    sys.argv = [script]
    sys.path[0] = os.path.dirname(script)  # same as running `python script.py`
    install(script)
    runpy.run_path(script, run_name="__main__")


if __name__ == "__main__":
    main()
